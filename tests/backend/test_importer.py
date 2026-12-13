from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest

from frameatlas.importer import ImportMode, import_folder, import_video, import_videos


@pytest.mark.parametrize("mode", ["reference", "copy"])
def test_import_preserves_original(video_file: Path, data_home: Path, mode: ImportMode) -> None:
    before = hashlib.sha256(video_file.read_bytes()).digest(), video_file.stat().st_mtime_ns
    video = import_video(video_file, mode)
    assert import_video(video_file.parent / "." / video_file.name, mode) == video
    assert video["managed"] == (mode == "copy")
    result = Path(video["path"])
    if mode == "copy":
        assert result.parent == data_home / "videos"
        assert hashlib.sha256(result.read_bytes()).digest() == before[0]
        assert import_video(result, "copy") == video
    else:
        assert result == video_file
    assert (hashlib.sha256(video_file.read_bytes()).digest(), video_file.stat().st_mtime_ns) == before


def test_recursive_and_multiple_import(tmp_path: Path, make_video: Callable[[str], Path]) -> None:
    first = make_video("media/a.mp4")
    second = make_video("media/deep/a.mp4")
    (second.parent / "notes.txt").touch()
    folder = tmp_path / "media"
    results = import_folder(folder, "copy")
    assert len(results) == 2
    assert len({video["path"] for video in results}) == 2
    assert import_videos([first, folder, second], "copy") == results

