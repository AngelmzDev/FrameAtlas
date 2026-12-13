from __future__ import annotations

from pathlib import Path

import pytest

from frameatlas.ffprobe import ProbeError, probe


def test_probe_metadata(video_file: Path) -> None:
    info = probe(video_file)
    stat = video_file.stat()
    assert info.duration == pytest.approx(6)
    assert (info.width, info.height, info.fps, info.codec) == (320, 240, 25.0, "mpeg4")
    assert info.audio_tracks == 0
    assert info.bitrate > 0
    assert (info.size, info.mtime) == (stat.st_size, stat.st_mtime)


def test_invalid_video_paths(tmp_path: Path) -> None:
    other = tmp_path / "file.txt"
    other.write_text("invalid", encoding="utf-8")
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"invalid")
    for path, error in [
        (tmp_path / "missing.mp4", "Invalid video path"),
        (tmp_path, "Not a file"),
        (other, "Unsupported video extension"),
        (corrupt, "ffprobe failed"),
    ]:
        with pytest.raises(ProbeError, match=error):
            probe(path)

