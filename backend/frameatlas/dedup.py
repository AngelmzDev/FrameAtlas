from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal, TypedDict

import cv2
import imagehash
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from . import db
from .config import home
from .jobs import Checkpoint

Method = Literal["exact", "perceptual", "phash", "dhash", "similarity"]
Keep = Literal["sharpest", "representative", "first", "last", "manual"]
Signature = str | imagehash.ImageHash | tuple[NDArray[np.float32], NDArray[np.uint8]]


class Group(TypedDict):
    ids: list[int]
    kept: int | None
    discarded: list[int]


def frame_path(directory: Path, frame: db.Frame) -> Path:
    path = Path(frame["path"]).resolve(strict=True)
    if path.parent != directory / "frames" / str(frame["video_id"]) or not path.is_file():
        raise ValueError("Frame file is outside its data directory")
    return path


def _signature(path: Path, method: Method) -> Signature:
    if method == "exact":
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    with Image.open(path) as image:
        if method in ("perceptual", "phash"):
            return imagehash.phash(image)
        if method == "dhash":
            return imagehash.dhash(image)
        rgb = np.asarray(image.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR))
    hist = cv2.calcHist([rgb], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3)
    return cv2.normalize(hist, hist, alpha=1, norm_type=cv2.NORM_L1), rgb


def _structure(left: NDArray[np.uint8], right: NDArray[np.uint8]) -> float:
    x, y = left.astype(np.float32) / 255, right.astype(np.float32) / 255
    mean_x = cv2.GaussianBlur(x, (7, 7), 1.5)
    mean_y = cv2.GaussianBlur(y, (7, 7), 1.5)
    variance_x = cv2.GaussianBlur(x * x, (7, 7), 1.5) - mean_x * mean_x
    variance_y = cv2.GaussianBlur(y * y, (7, 7), 1.5) - mean_y * mean_y
    covariance = cv2.GaussianBlur(x * y, (7, 7), 1.5) - mean_x * mean_y
    luminance = (2 * mean_x * mean_y + 0.0001) / (mean_x ** 2 + mean_y ** 2 + 0.0001)
    contrast_structure = (2 * covariance + 0.0009) / (variance_x + variance_y + 0.0009)
    return float(np.clip(np.mean(luminance * contrast_structure), 0, 1))


def _matches(left: Signature, right: Signature, threshold: float | None) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    if isinstance(left, imagehash.ImageHash) and isinstance(right, imagehash.ImageHash):
        return left - right <= (6 if threshold is None else threshold)
    if isinstance(left, tuple) and isinstance(right, tuple):
        histogram = 1 - cv2.compareHist(left[0], right[0], cv2.HISTCMP_BHATTACHARYYA)
        structure = _structure(left[1], right[1])
        return (histogram + structure) / 2 >= (0.95 if threshold is None else threshold)
    raise ValueError("Incompatible signatures")


def _groups(signatures: list[Signature], threshold: float | None, checkpoint: Checkpoint) -> list[list[int]]:
    if all(isinstance(item, str) for item in signatures):
        by_hash: dict[str, list[int]] = {}
        for index, value in enumerate(signatures):
            if isinstance(value, str):
                by_hash.setdefault(value, []).append(index)
        return [group for group in by_hash.values() if len(group) > 1]

    parents = list(range(len(signatures)))

    def root(index: int) -> int:
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    total = max(1, len(signatures) * (len(signatures) - 1) // 2)
    comparisons = 0
    for index, value in enumerate(signatures):
        for other in range(index):
            if comparisons % 256 == 0:
                checkpoint(0.45 + 0.53 * comparisons / total)
            if _matches(value, signatures[other], threshold):
                parents[root(index)] = root(other)
            comparisons += 1
    groups: dict[int, list[int]] = {}
    for index in range(len(signatures)):
        groups.setdefault(root(index), []).append(index)
    return [group for group in groups.values() if len(group) > 1]


def _keeper(
    frames: list[db.Frame], keep: Keep, representatives: dict[int, float], manual_ids: set[int],
) -> db.Frame | None:
    if keep == "first":
        return frames[0]
    if keep == "last":
        return frames[-1]
    if keep == "manual":
        selected = [frame for frame in frames if frame["id"] in manual_ids]
        if len(selected) > 1:
            raise ValueError("Choose at most one manual keeper per group")
        return selected[0] if selected else None
    if keep == "sharpest":
        return max(frames, key=lambda frame: (frame["sharpness"], frame["quality"]))
    midpoint = (frames[0]["ts"] + frames[-1]["ts"]) / 2

    def rank(frame: db.Frame) -> tuple[bool, float, float]:
        scene_id = frame.get("scene_id")
        reference = representatives.get(scene_id) if scene_id is not None else None
        return reference is not None, -abs(frame["ts"] - (midpoint if reference is None else reference)), frame["quality"]

    return max(frames, key=rank)


def deduplicate(
    video_id: int, method: Method, threshold: float | None, keep: Keep, checkpoint: Checkpoint,
    *, manual_ids: tuple[int, ...] = (),
) -> list[Group]:
    limit = 1 if method == "similarity" else 64
    if threshold is not None and not 0 <= threshold <= limit:
        raise ValueError(f"Threshold must be between 0 and {limit}")
    directory = home()
    with db.connect(directory) as connection:
        frames = db.list_frames(connection, video_id, "kept")
        representatives = {
            scene["id"]: scene["representative_ts"] for scene in db.list_scenes(connection, video_id)
            if scene["representative_ts"] is not None
        }
    signatures: list[Signature] = []
    for index, frame in enumerate(frames):
        checkpoint(0.45 * index / len(frames))
        signatures.append(_signature(frame_path(directory, frame), method))
    groups = _groups(signatures, threshold, checkpoint)
    checkpoint(0.99)
    result: list[Group] = []
    with db.connect(directory) as connection:
        connection.execute("BEGIN IMMEDIATE")
        eligible = {frame["id"] for frame in db.list_frames(connection, video_id, "kept")}
        for indices in groups:
            members = [frames[index] for index in indices if frames[index]["id"] in eligible]
            if len(members) < 2:
                continue
            winner = _keeper(members, keep, representatives, set(manual_ids))
            kept = winner["id"] if winner is not None else None
            ids = [frame["id"] for frame in members]
            discarded = [frame_id for frame_id in ids if kept is not None and frame_id != kept]
            if kept is not None:
                for frame_id in discarded:
                    connection.execute(
                        "UPDATE frames SET duplicate_of = ? WHERE duplicate_of = ?", (kept, frame_id),
                    )
                    connection.execute(
                        "UPDATE frames SET status = 'discarded', reason = ?, duplicate_of = ? WHERE id = ?",
                        (f"duplicate:{method}", kept, frame_id),
                    )
            result.append({"ids": ids, "kept": kept, "discarded": discarded})
    return result
