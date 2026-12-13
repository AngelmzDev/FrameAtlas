from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Literal, cast

import cv2
import numpy as np
from numpy.typing import NDArray
from scenedetect import FrameTimecode
from scenedetect.detector import SceneDetector
from scenedetect.detectors import AdaptiveDetector, ContentDetector, ThresholdDetector

from . import db
from .config import home
from .ffprobe import validate_path
from .jobs import Checkpoint
from .quality import QualityResult, assess_quality

Mode = Literal["content", "adaptive", "threshold"]
DETECT_WIDTH = 320


def _detector(mode: Mode, threshold: float | None, minimum: float) -> SceneDetector:
    if mode == "content":
        return ContentDetector(threshold=18.0 if threshold is None else threshold, min_scene_len=minimum)
    if mode == "adaptive":
        return AdaptiveDetector(adaptive_threshold=3.0 if threshold is None else threshold, min_scene_len=minimum)
    return ThresholdDetector(threshold=12.0 if threshold is None else threshold, min_scene_len=minimum)


def cuts(
    source: Path, fps: float, duration: float, mode: Mode, threshold: float | None,
    minimum: float, checkpoint: Checkpoint,
) -> list[float]:
    detector = _detector(mode, threshold, minimum)
    capture = cv2.VideoCapture(str(source))
    events: list[FrameTimecode] = []
    position = FrameTimecode(0, fps)
    index = 0
    try:
        if not capture.isOpened():
            raise ValueError(f"Could not open video: {source.name}")
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        while True:
            if index % 8 == 0:
                checkpoint(0.8 * min(1.0, index / (duration * fps)))
            success, image = capture.read()
            if not success:
                break
            position = FrameTimecode(index, fps)
            if image.shape[1] > DETECT_WIDTH:  # detectors work on small frames; full 1080p is ~10x slower
                image = cv2.resize(image, (DETECT_WIDTH, max(1, round(image.shape[0] * DETECT_WIDTH / image.shape[1]))), interpolation=cv2.INTER_AREA)
            events.extend(detector.process_frame(position, image))
            index += 1
        if not index:
            raise ValueError("Video contains no decodable frames")
        events.extend(detector.post_process(position))
    finally:
        capture.release()
    boundaries = [0.0]
    for event in sorted(set(item.seconds for item in events)):
        if event > 0 and event - boundaries[-1] >= minimum - 1e-8 and duration - event >= minimum - 1e-8:
            if event < duration:
                boundaries.append(event)
    return [*boundaries, duration]


def candidates(
    capture: cv2.VideoCapture, start: float, end: float, fps: float, limit: int,
    *, low: float = 0.25, high: float = 0.75,
) -> Iterator[tuple[float, NDArray[np.uint8], QualityResult]]:
    first = math.ceil(start * fps - 1e-8)
    last = max(first, math.ceil(end * fps - 1e-8) - 1)
    left = first + math.floor((last - first) * low)
    right = first + math.ceil((last - first) * high)
    indices = sorted({round(index) for index in np.linspace(left, right, min(limit, right - left + 1))})
    for index in indices:
        if not capture.set(cv2.CAP_PROP_POS_FRAMES, index):
            continue
        success, image = capture.read()
        if success:
            yield index / fps, image, assess_quality(image)


def representative_rank(
    timestamp: float, quality: QualityResult, center: float,
) -> tuple[float, float, float]:
    return quality.quality, quality.sharpness, -abs(timestamp - center)


def _representative(capture: cv2.VideoCapture, start: float, end: float, fps: float) -> float | None:
    center = (start + end) / 2
    best = max(
        candidates(capture, start, end, fps, 9),
        key=lambda item: representative_rank(item[0], item[2], center),
        default=None,
    )
    return best[0] if best is not None else None


def _assign_frames(connection: sqlite3.Connection, video_id: int) -> None:
    connection.execute(
        """UPDATE frames SET scene_id = (SELECT id FROM scenes WHERE scenes.video_id = frames.video_id
           AND frames.ts >= start AND frames.ts < end) WHERE video_id = ?""",
        (video_id,),
    )


def detect(
    video: db.Video, mode: Mode, threshold: float | None, minimum: float, checkpoint: Checkpoint,
    *, only_if_missing: bool = False,
) -> list[db.Scene]:
    source = validate_path(video["path"])
    boundaries = cuts(source, video["fps"], video["duration"], mode, threshold, minimum, checkpoint)
    ranges = list(zip(boundaries, boundaries[1:]))
    representatives: list[float | None] = []
    capture = cv2.VideoCapture(str(source))
    try:
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        for index, (start, end) in enumerate(ranges):
            checkpoint(0.8 + 0.19 * index / len(ranges))
            representatives.append(_representative(capture, start, end, video["fps"]))
    finally:
        capture.release()
    checkpoint(0.99)
    with db.connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = db.list_scenes(connection, video["id"])
        if only_if_missing and existing:
            return existing
        connection.execute("UPDATE scenes SET idx = -idx - 1 WHERE video_id = ?", (video["id"],))
        connection.executemany(
            "INSERT INTO scenes (video_id, idx, start, end, representative_ts) VALUES (?, ?, ?, ?, ?)",
            [(video["id"], index, start, end, representatives[index]) for index, (start, end) in enumerate(ranges)],
        )
        connection.execute("DELETE FROM scenes WHERE video_id = ? AND idx < 0", (video["id"],))
        _assign_frames(connection, video["id"])
        return db.list_scenes(connection, video["id"])


def get(connection: sqlite3.Connection, scene_id: int) -> db.Scene:
    row = connection.execute("SELECT * FROM scenes WHERE id = ?", (scene_id,)).fetchone()
    if row is None:
        raise KeyError(scene_id)
    return cast(db.Scene, dict(row))


def _edit(
    connection: sqlite3.Connection, scene_id: int, action: str,
    start: float | None, end: float | None, other_id: int | None,
) -> int:
    scene = get(connection, scene_id)
    rows = db.list_scenes(connection, scene["video_id"])
    index = next(i for i, row in enumerate(rows) if row["id"] == scene_id)
    previous = rows[index - 1] if index else None
    following = rows[index + 1] if index + 1 < len(rows) else None

    def bounds(row: db.Scene, left: float, right: float) -> None:
        if not left < right:
            raise ValueError("Scene must have positive duration")
        if (row["start"], row["end"]) != (left, right):
            connection.execute(
                "UPDATE scenes SET start = ?, end = ?, representative_ts = NULL WHERE id = ?",
                (left, right, row["id"]),
            )

    if action == "split":
        if start is None or not scene["start"] < start < scene["end"]:
            raise ValueError("Split must be inside the scene")
        bounds(scene, scene["start"], start)
        db.insert_scene(connection, scene["video_id"], len(rows), start, scene["end"])
    elif action == "merge":
        neighbor = next((row for row in (previous, following) if row and row["id"] == other_id), None)
        if neighbor is None:
            raise ValueError("Scenes must be adjacent in the same video")
        bounds(scene, min(scene["start"], neighbor["start"]), max(scene["end"], neighbor["end"]))
        connection.execute("DELETE FROM scenes WHERE id = ?", (neighbor["id"],))
    elif action == "delete":
        if previous is not None:
            bounds(previous, previous["start"], scene["end"])
        elif following is not None:
            bounds(following, scene["start"], following["end"])
        connection.execute("DELETE FROM scenes WHERE id = ?", (scene_id,))
    else:
        left = scene["start"] if start is None else start
        right = scene["end"] if end is None else end
        if (previous is None and left != scene["start"]) or (following is None and right != scene["end"]):
            raise ValueError("Outer boundaries must cover the entire video")
        bounds(scene, left, right)
        if previous is not None:
            bounds(previous, previous["start"], left)
        if following is not None:
            bounds(following, right, following["end"])
    return scene["video_id"]


def edit(
    scene_id: int, action: str, *, start: float | None = None, end: float | None = None,
    other_id: int | None = None,
) -> list[db.Scene]:
    with db.connect(home()) as connection:
        connection.execute("BEGIN IMMEDIATE")
        video_id = _edit(connection, scene_id, action, start, end, other_id)
        rows = list(connection.execute(
            "SELECT id, start, end, representative_ts FROM scenes WHERE video_id = ? ORDER BY start", (video_id,),
        ))
        connection.execute("UPDATE scenes SET idx = -idx - 1 WHERE video_id = ?", (video_id,))
        connection.executemany("UPDATE scenes SET idx = ? WHERE id = ?", [(i, row["id"]) for i, row in enumerate(rows)])
        video = db.get_video(connection, video_id)
        if video and any(row["representative_ts"] is None for row in rows):
            capture = cv2.VideoCapture(video["path"])
            try:
                capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
                for row in rows:
                    if row["representative_ts"] is None:
                        ts = _representative(capture, row["start"], row["end"], video["fps"])
                        connection.execute("UPDATE scenes SET representative_ts = ? WHERE id = ?", (ts, row["id"]))
            finally:
                capture.release()
        _assign_frames(connection, video_id)
        return db.list_scenes(connection, video_id)
