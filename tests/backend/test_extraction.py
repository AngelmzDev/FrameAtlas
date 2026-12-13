from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from frameatlas import db
from frameatlas.extraction import ExtractionError, extract_frames
from frameatlas.importer import import_video


def _timestamps(video_id: int) -> list[float]:
    with db.connect() as connection:
        return [frame["ts"] for frame in db.list_frames(connection, video_id)]


def test_interval_and_files(video_file: Path, data_home: Path) -> None:
    video = import_video(video_file)
    assert extract_frames(video, "interval", interval=1.5) == 4
    assert _timestamps(video["id"]) == [0.0, 1.5, 3.0, 4.5]
    assert extract_frames(video, "interval", interval=1.5) == 0
    with db.connect() as connection:
        frames = db.list_frames(connection, video["id"], "kept")
    assert len(frames) == 4
    frame = frames[1]
    assert frame["phash"] and 0 <= frame["quality"] <= 1
    assert Path(frame["path"]) == data_home / "frames" / str(video["id"]) / "1500.png"
    assert Path(frame["thumb_path"]) == data_home / "thumbs" / str(video["id"]) / "1500.jpg"
    with Image.open(frame["path"]) as image, Image.open(frame["thumb_path"]) as thumb:
        assert (image.format, image.size) == ("PNG", (320, 240))
        assert thumb.format == "JPEG" and max(thumb.size) <= 320


def test_range_manual_and_formats(video_file: Path) -> None:
    video = import_video(video_file)
    assert extract_frames(video, "range", start=1.0, end=2.5, interval=0.5, fmt="jpeg") == 3
    assert extract_frames(video, "manual", timestamp=4.2, fmt="webp") == 1
    assert _timestamps(video["id"]) == [1.0, 1.5, 2.0, 4.2]
    with db.connect() as connection:
        frames = db.list_frames(connection, video["id"])
    for frame, expected in zip(frames, ("JPEG", "JPEG", "JPEG", "WEBP"), strict=True):
        with Image.open(frame["path"]) as image:
            assert image.format == expected
            assert image.size == (320, 240)
    with pytest.raises(ExtractionError, match="inside"):
        extract_frames(video, "manual", timestamp=6.0)
    with pytest.raises(ExtractionError, match="Range"):
        extract_frames(video, "range", start=2.0, end=1.0)
    with pytest.raises(ExtractionError, match="Interval"):
        extract_frames(video, "interval", interval=0.0)
    assert extract_frames(video, "manual", timestamp=5.999) == 1


def test_keyframes(video_file: Path) -> None:
    video = import_video(video_file)
    assert extract_frames(video, "keyframes") == 6
    assert _timestamps(video["id"]) == [0, 1, 2, 3, 4, 5]


def test_progress_cancellation_and_retry(video_file: Path) -> None:
    video = import_video(video_file)
    progress: list[tuple[int, int]] = []

    def report(done: int, total: int) -> None:
        progress.append((done, total))

    def cancelled() -> bool:
        return progress[-1:] == [(2, 6)]

    assert extract_frames(video, "interval", on_progress=report, is_cancelled=cancelled) == 2
    assert progress == [(0, 6), (1, 6), (2, 6)]
    assert extract_frames(video, "interval") == 4
    assert _timestamps(video["id"]) == [0, 1, 2, 3, 4, 5]


def test_smart_is_deterministic_within_each_scene(
    video_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundaries = (0.0, 1.03, 1.14, 4.25, 6.0)
    results: list[list[tuple[float, float | None, str]]] = []
    for run in range(2):
        monkeypatch.setenv("FRAMEATLAS_HOME", str(tmp_path / f"smart-{run}"))
        video = import_video(video_file)
        with db.connect() as connection:
            ranges = [
                db.insert_scene(connection, video["id"], index, start, end)
                for index, (start, end) in enumerate(zip(boundaries, boundaries[1:]))
            ]
        assert extract_frames(video, "smart", per_scene=2) == 2 * len(ranges)
        with db.connect() as connection:
            frames = db.list_frames(connection, video["id"])
        for scene in ranges:
            selected = [frame for frame in frames if frame["scene_id"] == scene["id"]]
            assert len(selected) == 2
            assert all(scene["start"] <= frame["ts"] < scene["end"] for frame in selected)
        results.append([(frame["ts"], frame["score"], frame["selection_reason"]) for frame in frames])
    assert results[0] == results[1]

