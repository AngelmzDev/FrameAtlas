from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Literal

import cv2
import imagehash
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from . import db
from .config import home
from .ffprobe import ProbeError, run_probe, validate_path, video_stream
from .quality import assess_quality

Method = Literal["interval", "range", "keyframes", "manual"]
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
            if db.get_frame_by_path(connection, path) is not None:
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
                "reason": ",".join(result.reasons),
            })
    except BaseException:
        for output_path in reversed(created):
            output_path.unlink(missing_ok=True)
        raise
    return True


def _read_frame(capture: cv2.VideoCapture, source: Path, ts: float) -> NDArray[np.uint8]:
    if not capture.set(cv2.CAP_PROP_POS_MSEC, ts * 1000):
        raise ExtractionError(f"Could not seek to {ts:.3f}s in {source.name}")
    success, bgr = capture.read()
    if not success:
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
) -> int:
    if fmt not in _FORMATS:
        raise ExtractionError(f"Unsupported image format: {fmt}")
    if is_cancelled is not None and is_cancelled():
        return 0
    source = validate_path(video["path"])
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

