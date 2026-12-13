from __future__ import annotations

import subprocess
from collections import Counter
from pathlib import Path

import pytest

from frameatlas import db, scenes
from frameatlas.extraction import extract_frames
from frameatlas.importer import import_video


def ignore_progress(progress: float) -> None:
    assert 0 <= progress <= 1


@pytest.fixture
def scene_video(tmp_path: Path) -> Path:
    source = tmp_path / "cuts.mp4"
    command = ["ffmpeg", "-nostdin", "-v", "error"]
    for color in ("red", "lime", "blue"):
        command.extend(["-f", "lavfi", "-i", f"color={color}:s=160x120:r=25:d=1"])
    command.extend([
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0", "-c:v", "mpeg4", str(source),
    ])
    subprocess.run(command, check=True, capture_output=True, timeout=30)
    return source


@pytest.mark.parametrize(("mode", "threshold"), [("content", None), ("adaptive", 2)])
def test_known_cuts_and_edits(scene_video: Path, mode: scenes.Mode, threshold: float | None) -> None:
    video = import_video(scene_video)
    rows = scenes.detect(video, mode, threshold, 0.4, ignore_progress)
    assert len(rows) == 3
    assert [row["start"] for row in rows] == pytest.approx([0, 1, 2], abs=1 / 25)
    assert [row["end"] for row in rows] == pytest.approx([1, 2, 3], abs=1 / 25)
    assert all(row["representative_ts"] is not None for row in rows)
    first, second, third = (row["id"] for row in rows)
    assert extract_frames(video, "manual", timestamp=0.75) == 1
    with pytest.raises(ValueError):
        scenes.edit(first, "merge", other_id=third)
    split = scenes.edit(first, "split", start=0.5)
    assert len(split) == 4 and split[0]["end"] == split[1]["start"] == 0.5
    with db.connect() as connection:
        assert db.list_frames(connection, video["id"])[0]["scene_id"] == split[1]["id"]
    merged = scenes.edit(first, "merge", other_id=split[1]["id"])
    assert merged == rows
    patched = scenes.edit(second, "patch", start=0.8, end=2.2)
    assert [(row["start"], row["end"]) for row in patched] == [(0, 0.8), (0.8, 2.2), (2.2, 3)]
    with pytest.raises(ValueError):
        scenes.edit(second, "patch", end=3.1)
    deleted = scenes.edit(second, "delete")
    assert [(row["idx"], row["start"], row["end"]) for row in deleted] == [(0, 0, 2.2), (1, 2.2, 3)]


def test_threshold_and_smart_skip_fade(tmp_path: Path) -> None:
    source = tmp_path / "fade.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x120:r=25:d=2",
        "-f", "lavfi", "-i", "color=blue:s=160x120:r=25:d=2", "-filter_complex",
        "[0:v]fade=t=out:st=1.5:d=0.35[a];[1:v]fade=t=in:st=0.15:d=0.35[b];[a][b]concat=n=2:v=1:a=0",
        "-c:v", "mpeg4", str(source),
    ], check=True, capture_output=True, timeout=30)
    video = import_video(source)
    rows = scenes.detect(video, "threshold", 12, 0.5, ignore_progress)
    assert len(rows) == 2
    assert abs(round(rows[0]["end"] * 25) - 50) <= 1
    assert extract_frames(video, "smart", per_scene=2) == 4
    with db.connect() as connection:
        frames = db.list_frames(connection, video["id"])
    assert Counter(frame.get("scene_id") for frame in frames) == {row["id"]: 2 for row in rows}
    assert all(frame["ts"] <= 1.5 or frame["ts"] >= 2.5 for frame in frames)
    for frame in frames:
        score = frame.get("score")
        assert score is not None and 0 <= score <= 1
        assert "visual_change=" in frame["selection_reason"]
        assert "diversity=" in frame["selection_reason"]


def test_scene_extraction_uses_representatives(scene_video: Path) -> None:
    video = import_video(scene_video)
    rows = scenes.detect(video, "content", 15, 0.4, ignore_progress)
    assert extract_frames(video, "scene") == 3
    assert extract_frames(video, "scene", per_scene=2, fmt="jpeg") == 6
    with db.connect() as connection:
        frames = db.list_frames(connection, video["id"])
    assert [frame["ts"] for frame in frames if frame["format"] == "png"] == [
        row["representative_ts"] for row in rows
    ]
    assert Counter(frame.get("scene_id") for frame in frames) == {row["id"]: 3 for row in rows}
    assert all(frame["score"] is not None and frame["selection_reason"] for frame in frames)
