from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"})


class ProbeError(ValueError):
    """The input could not be probed as a supported video."""


@dataclass(frozen=True)
class VideoInfo:
    duration: float
    width: int
    height: int
    fps: float
    codec: str
    size: int
    bitrate: int
    audio_tracks: int
    mtime: float


def validate_path(path: str | Path) -> Path:
    try:
        resolved = Path(path).expanduser().resolve(strict=True)
        if not resolved.is_file():
            raise ProbeError(f"Not a file: {resolved}")
    except (OSError, RuntimeError, ValueError) as exc:
        if isinstance(exc, ProbeError):
            raise
        raise ProbeError(f"Invalid video path: {path}") from exc
    if resolved.suffix.lower() not in EXTENSIONS:
        raise ProbeError(f"Unsupported video extension: {resolved.suffix}")
    return resolved


def run_probe(path: Path, *options: str) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json", *options, str(path)],
            capture_output=True, check=True, encoding="utf-8", errors="replace", timeout=120,
        )
        result = json.loads(completed.stdout)
        if not isinstance(result, dict):
            raise ValueError("Expected a JSON object")
        return result
    except FileNotFoundError as exc:
        raise ProbeError("ffprobe executable was not found on PATH") from exc
    except subprocess.CalledProcessError as exc:
        raise ProbeError(f"ffprobe failed for {path.name}: {exc.stderr.strip()}") from exc
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ProbeError(f"Could not read ffprobe output for {path.name}: {exc}") from exc


def video_stream(streams: list[dict[str, Any]]) -> dict[str, Any]:
    return next(
        stream for stream in streams
        if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
    )


def probe(path: str | Path) -> VideoInfo:
    source = validate_path(path)
    data = run_probe(source, "-show_format", "-show_streams")
    try:
        streams = data["streams"]
        video = video_stream(streams)
        container = data.get("format", {})
        stat = source.stat()
        duration = float(container.get("duration") or video["duration"])
        rate = video.get("avg_frame_rate")
        if rate in (None, "0/0", "0/1"):
            rate = video.get("r_frame_rate", "0")
        fps = float(Fraction(rate))
        width, height = int(video["width"]), int(video["height"])
        if not math.isfinite(duration) or duration <= 0 or fps <= 0 or min(width, height) <= 0:
            raise ValueError("Invalid duration, frame rate or dimensions")
        bitrate = container.get("bit_rate")
        return VideoInfo(
            duration, width, height, fps, str(video.get("codec_name", "unknown")),
            stat.st_size, int(bitrate) if bitrate not in (None, "N/A") else round(stat.st_size * 8 / duration),
            sum(stream.get("codec_type") == "audio" for stream in streams), stat.st_mtime,
        )
    except (KeyError, StopIteration, OSError, ArithmeticError, ValueError, TypeError) as exc:
        raise ProbeError(f"Missing or invalid video metadata for {source.name}: {exc}") from exc

