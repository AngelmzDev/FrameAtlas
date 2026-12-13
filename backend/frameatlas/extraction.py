from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import cv2
import imagehash
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from . import db, scenes
from .config import home
from .ffprobe import ProbeError, run_probe, validate_path, video_stream
from .quality import QualityResult, assess_quality

Method = Literal["interval", "range", "keyframes", "manual", "scene", "smart"]
ImageFormat = Literal["png", "jpeg", "webp"]
Progress = Callable[[int, int], None]
Cancelled = Callable[[], bool]
_FORMATS = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP"}


class ExtractionError(ValueError):
    """The requested frames could not be extracted."""


def keyframe_times(path: Path) -> list[float]:
    data = run_probe(
        path, "-skip_frame", "nokey", "-select_streams", "V:0", "-show_frames", "-show_streams",
        "-show_entries", "stream=index,codec_type,start_time:frame=pts_time,best_effort_timestamp_time,key_frame",
    )
    try:
        stream = video_stream(data.get("streams", []))
        raw_start = stream.get("start_time")
        start = float(raw_start) if raw_start not in (None, "N/A") else 0.0
        times = []
        for frame in data.get("frames", []):
            timestamp = frame.get("pts_time", frame.get("best_effort_timestamp_time"))
            if frame.get("key_frame") == 1 and timestamp not in (None, "N/A"):
                times.append(max(0.0, float(timestamp) - start))
        return sorted(set(times))
    except (StopIteration, TypeError, ValueError) as exc:
        raise ProbeError(f"Invalid keyframe metadata for {path.name}") from exc


def _interval_times(start: float, end: float, step: float) -> tuple[Iterator[float], int]:
    if not math.isfinite(step) or step < 0.001:
        raise ExtractionError("Interval must be at least one millisecond")
    span = (end - start) / step
    if not math.isfinite(span):
        raise ExtractionError("Invalid interval span")
    count = math.ceil(span)
    if count > 1 and start + (count - 1) * step >= end:
        count -= 1
    return (start + index * step for index in range(count)), count


def _schedule(
    source: Path, duration: float, method: Method, interval: float,
    start: float | None, end: float | None, timestamp: float | None,
) -> tuple[Iterator[float], int]:
    if method == "manual":
        if timestamp is None or not math.isfinite(timestamp) or not 0 <= timestamp < duration:
            raise ExtractionError("Manual timestamp must be inside the video")
        return iter((timestamp,)), 1
    if method == "keyframes":
        times = [ts for ts in keyframe_times(source) if 0 <= ts < duration]
        return iter(times), len(times)
    if method == "interval":
        return _interval_times(0, duration, interval)
    if method == "range":
        if start is None or end is None or not (0 <= start < end <= duration):
            raise ExtractionError("Range must satisfy 0 <= start < end <= duration")
        return _interval_times(start, end, interval)
    raise ExtractionError(f"Unsupported extraction method: {method}")


def _save_frame(
    directory: Path, video_id: int, ts: float, fmt: ImageFormat, bgr: NDArray[np.uint8],
    *, score: float | None = None, selection_reason: str = "",
) -> bool:
    video_dir = str(video_id)
    stem = str(math.floor(ts * 1000 + 0.5))
    path = directory / "frames" / video_dir / f"{stem}.{fmt}"
    thumb_path = directory / "thumbs" / video_dir / f"{stem}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    thumb_path.parent.mkdir(parents=True, exist_ok=True)

    image = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    result = assess_quality(bgr)
    phash = str(imagehash.phash(image))
    width, height = image.size
    created: list[Path] = []
    try:
        with db.connect(directory) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id FROM scenes WHERE video_id = ? AND start <= ? AND end > ?", (video_id, ts, ts),
            ).fetchone()
            scene_id = int(row[0]) if row is not None else None
            if db.get_frame_by_path(connection, path) is not None:
                if score is not None:
                    connection.execute(
                        "UPDATE frames SET scene_id = ?, score = ?, selection_reason = ? WHERE path = ?",
                        (scene_id, score, selection_reason, str(path)),
                    )
                return False
            with path.open("xb") as output:
                created.append(path)
                image.save(output, format=_FORMATS[fmt])
            if not thumb_path.exists():
                image.thumbnail((320, 320), Image.Resampling.LANCZOS)
                with thumb_path.open("xb") as output:
                    created.append(thumb_path)
                    image.save(output, format="JPEG")
            db.insert_frame(connection, {
                "video_id": video_id, "ts": ts, "path": str(path), "thumb_path": str(thumb_path),
                "width": width, "height": height, "format": fmt, "sharpness": result.sharpness,
                "brightness": result.brightness, "phash": phash, "quality": result.quality,
                "reason": ",".join(result.reasons), "scene_id": scene_id,
                "score": score, "selection_reason": selection_reason,
            })
    except BaseException:
        for output_path in reversed(created):
            output_path.unlink(missing_ok=True)
        raise
    return True


def _read_frame(
    capture: cv2.VideoCapture, source: Path, ts: float, *, index: int | None = None,
    clamp_eof: bool = True,
) -> NDArray[np.uint8]:
    property_id, value = (cv2.CAP_PROP_POS_MSEC, ts * 1000) if index is None else (cv2.CAP_PROP_POS_FRAMES, index)
    if not capture.set(property_id, value):
        raise ExtractionError(f"Could not seek to {ts:.3f}s in {source.name}")
    success, bgr = capture.read()
    if not success and clamp_eof:
        # OpenCV can round a timestamp in the last frame up to EOF.
        count = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if count > 0 and capture.get(cv2.CAP_PROP_POS_FRAMES) >= count:
            if capture.set(cv2.CAP_PROP_POS_FRAMES, count - 1):
                success, bgr = capture.read()
    if not success:
        raise ExtractionError(f"Could not decode frame at {ts:.3f}s in {source.name}")
    return bgr


def extract_frames(
    video: db.Video, method: Method, *, interval: float = 1.0, start: float | None = None,
    end: float | None = None, timestamp: float | None = None, fmt: ImageFormat = "png",
    on_progress: Progress | None = None, is_cancelled: Cancelled | None = None,
    per_scene: int = 1,
) -> int:
    if fmt not in _FORMATS:
        raise ExtractionError(f"Unsupported image format: {fmt}")
    if is_cancelled is not None and is_cancelled():
        return 0
    source = validate_path(video["path"])
    if method in ("scene", "smart"):
        if not 1 <= per_scene <= 100:
            raise ExtractionError("per_scene must be between 1 and 100")
        try:
            return _extract_scenes(video, source, method, per_scene, fmt, on_progress, is_cancelled)
        except _Stopped:
            return 0
    timestamps, total = _schedule(source, video["duration"], method, interval, start, end, timestamp)
    if on_progress is not None:
        on_progress(0, total)
    if not total:
        return 0

    directory = home()
    capture = cv2.VideoCapture(str(source))
    inserted = 0
    try:
        if not capture.isOpened():
            raise ExtractionError(f"Could not open video: {source.name}")
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        for index, ts in enumerate(timestamps, start=1):
            if is_cancelled is not None and is_cancelled():
                break
            bgr = _read_frame(capture, source, ts)
            inserted += _save_frame(directory, video["id"], ts, fmt, bgr)
            if on_progress is not None:
                on_progress(index, total)
    finally:
        capture.release()
    return inserted

class _Stopped(Exception):
    pass


@dataclass(frozen=True)
class Candidate:
    ts: float
    quality: QualityResult
    signature: NDArray[np.uint8]
    change: float
    transition: bool


def _signature(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    return cv2.resize(image, (32, 24), interpolation=cv2.INTER_AREA)


def _distance(left: NDArray[np.uint8], right: NDArray[np.uint8]) -> float:
    return float(cv2.absdiff(left, right).mean()) / 255


class _SequentialFrames:
    """Decode in frame order and only convert requested frames to BGR."""

    def __init__(self, capture: cv2.VideoCapture, checkpoint: Callable[[], None]) -> None:
        self.capture = capture
        self.checkpoint = checkpoint
        self.next_index = 0

    def read(self, index: int) -> NDArray[np.uint8] | None:
        if index < self.next_index:
            return None
        while self.next_index <= index:
            if self.next_index % 32 == 0:
                self.checkpoint()
            if not self.capture.grab():
                return None
            self.next_index += 1
        success, image = self.capture.retrieve()
        return image if success else None

    def seek(
        self, index: int, fps: float, source: Path, *, clamp_eof: bool = True,
    ) -> NDArray[np.uint8]:
        try:
            return _read_frame(self.capture, source, index / fps, index=index, clamp_eof=clamp_eof)
        finally:
            self.next_index = int(self.capture.get(cv2.CAP_PROP_POS_FRAMES))


def _smart_candidates(
    frames: _SequentialFrames, scene: db.Scene, fps: float, count: int, source: Path,
) -> Iterator[Candidate]:
    start, end = scene["start"], scene["end"]
    first = math.ceil(start * fps - 1e-8)
    last = math.ceil(end * fps - 1e-8) - 1
    if first > last:
        return
    left = first + math.floor((last - first) * 0.1)
    right = first + math.ceil((last - first) * 0.9)
    samples = min(max(24, count * 4), right - left + 1)
    indices = {round(index) for index in np.linspace(left, right, samples)}
    window = max(2, round(fps * 0.12))
    neighbors = {
        index: (max(first, index - 1), min(last, index + 1),
                max(first, index - window), min(last, index + window))
        for index in indices
    }
    requested = indices.copy()
    for nearby in neighbors.values():
        requested.update(nearby)
    signatures: dict[int, NDArray[np.uint8]] = {}
    qualities: dict[int, QualityResult] = {}
    for index in sorted(requested):
        frames.checkpoint()
        image = frames.read(index)
        if image is None:
            if index not in indices:
                continue
            # A seek can recover after a decoder error. Unreadable candidates are skipped.
            try:
                image = frames.seek(index, fps, source, clamp_eof=False)
            except ExtractionError:
                continue
        signatures[index] = _signature(image)
        if index in indices:
            qualities[index] = assess_quality(image)

    for index, quality in qualities.items():
        signature = signatures[index]
        distances = []
        for neighbor in neighbors[index]:
            if neighbor not in signatures:
                signatures[neighbor] = _signature(frames.seek(neighbor, fps, source))
            distances.append(_distance(signature, signatures[neighbor]))
        before, after, earlier, later = distances
        change = max(before, after)
        # A fade can have a small per-frame delta but a clear change over a few frames.
        trend = max(earlier, later)
        transition = change >= 0.16 or (change >= 0.02 and trend >= 0.055 and quality.blurry)
        yield Candidate(index / fps, quality, signature, change, transition)


def _smart_score(candidate: Candidate, chosen: list[NDArray[np.uint8]]) -> tuple[float, str]:
    diversity = min((_distance(candidate.signature, other) for other in chosen), default=1.0)
    sharpness = candidate.quality.sharpness / (candidate.quality.sharpness + 100)
    change = min(1.0, candidate.change * 8)
    score = 0.35 * candidate.quality.quality + 0.25 * sharpness + 0.15 * change + 0.25 * diversity
    return score, f"sharpness={sharpness:.3f},visual_change={change:.3f},diversity={diversity:.3f},stable"


def _extract_scenes(
    video: db.Video, source: Path, method: Literal["scene", "smart"], count: int, fmt: ImageFormat,
    on_progress: Progress | None, is_cancelled: Cancelled | None,
) -> int:
    def report(progress: float) -> None:
        if is_cancelled is not None and is_cancelled():
            raise _Stopped
        if on_progress is not None:
            on_progress(round(progress * 1000), 1000)

    directory = home()
    with db.connect(directory) as connection:
        ranges = db.list_scenes(connection, video["id"])
    initial = 0.0
    if not ranges:
        ranges = scenes.detect(
            video, "content", None, 0.6, lambda progress: report(progress * 0.5), only_if_missing=True,
        )
        initial = 0.5
    capture = cv2.VideoCapture(str(source))
    output_capture: cv2.VideoCapture | None = None
    inserted = 0
    chosen: list[NDArray[np.uint8]] = []
    progress = initial

    def checkpoint() -> None:
        report(progress)

    try:
        if not capture.isOpened():
            raise ExtractionError(f"Could not open video: {source.name}")
        capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
        if method == "smart":
            report(initial)
            # Revisit only the winners at full resolution, without retaining candidate images.
            output_capture = cv2.VideoCapture(str(source))
            if not output_capture.isOpened():
                raise ExtractionError(f"Could not open video: {source.name}")
            output_capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
            frames = _SequentialFrames(capture, checkpoint)
            output_frames = _SequentialFrames(output_capture, checkpoint)
        for index, scene in enumerate(ranges):
            progress = initial + (1 - initial) * index / len(ranges)
            report(progress)
            if method == "smart":
                fps = video["fps"]
                pool = [
                    item for item in _smart_candidates(frames, scene, fps, count, source)
                    if not item.transition and not (item.quality.black or item.quality.white)
                ]
                selected: list[tuple[float, float, str]] = []
                for _ in range(min(count, len(pool))):
                    report(progress)
                    best_index = max(range(len(pool)), key=lambda index: _smart_score(pool[index], chosen)[0])
                    candidate = pool.pop(best_index)
                    score, reason = _smart_score(candidate, chosen)
                    chosen.append(candidate.signature)
                    selected.append((candidate.ts, score, reason))
                for ts, score, reason in sorted(selected):
                    report(progress)
                    frame_index = round(ts * fps)
                    image = output_frames.read(frame_index)
                    if image is None:
                        image = output_frames.seek(frame_index, fps, source)
                    inserted += _save_frame(directory, video["id"], ts, fmt, image,
                                            score=score, selection_reason=reason)
            else:
                fps = video["fps"]
                representative = scene["representative_ts"]
                if count == 1 and representative is not None:
                    image = _read_frame(capture, source, representative, index=round(representative * fps))
                    inserted += _save_frame(directory, video["id"], representative, fmt, image,
                                            score=assess_quality(image).quality, selection_reason="quality_near_center")
                    continue
                first = math.ceil(scene["start"] * fps - 1e-8)
                stop = math.ceil(scene["end"] * fps - 1e-8)
                bins = min(count, stop - first)
                for part in range(bins):
                    report(progress)
                    start = (first + (stop - first) * part // bins) / fps
                    end = (first + (stop - first) * (part + 1) // bins) / fps
                    best = max(
                        scenes.candidates(capture, start, end, fps, 9),
                        key=lambda item: scenes.representative_rank(item[0], item[2], (start + end) / 2),
                        default=None,
                    )
                    if best is not None:
                        ts, image, quality = best
                        inserted += _save_frame(directory, video["id"], ts, fmt, image,
                                                score=quality.quality, selection_reason="quality_near_center")
    finally:
        capture.release()
        if output_capture is not None:
            output_capture.release()
    report(1)
    return inserted
