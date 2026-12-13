from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from frameatlas import db
from frameatlas.app import app
from frameatlas.config import token
from frameatlas.dedup import Method, deduplicate
from frameatlas.extraction import extract_frames
from frameatlas.importer import import_video


@pytest.fixture
def static_video(tmp_path: Path) -> db.Video:
    source = tmp_path / "static.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "color=cyan:s=160x120:r=25:d=2", "-c:v", "mpeg4", str(source),
    ], check=True, capture_output=True, timeout=30)
    return import_video(source)


@pytest.mark.parametrize("method", ["exact", "perceptual", "phash", "dhash", "similarity"])
def test_group_and_restore(static_video: db.Video, method: Method) -> None:
    video_id = static_video["id"]
    assert extract_frames(static_video, "interval", interval=0.5) == 4
    threshold = 1.0 if method == "similarity" else 0
    groups = deduplicate(video_id, method, threshold, "last", lambda _: None)
    assert len(groups) == 1
    group = groups[0]
    assert group["kept"] == group["ids"][-1]
    assert group["discarded"] == group["ids"][:-1]
    with db.connect() as connection:
        frames = db.list_frames(connection, video_id, "discarded")
        assert len(frames) == 3
        for frame in frames:
            assert frame["duplicate_of"] == group["kept"]
            assert frame["reason"] == f"duplicate:{method}"
            assert Path(frame["path"]).is_file() and Path(frame["thumb_path"]).is_file()
            restored = db.update_frame(connection, frame["id"], {"status": "kept"})
            assert restored is not None and restored["status"] == "kept"
            assert restored["duplicate_of"] is None and restored["reason"] == ""


def test_manual_keeper(static_video: db.Video) -> None:
    video_id = static_video["id"]
    extract_frames(static_video, "interval", interval=0.5)
    groups = deduplicate(video_id, "exact", None, "manual", lambda _: None)
    group = groups[0]
    assert group["kept"] is None and not group["discarded"]
    selected = group["ids"][1]
    groups = deduplicate(video_id, "exact", None, "manual", lambda _: None, manual_ids=(selected,))
    assert groups[0]["kept"] == selected
    assert len(groups[0]["discarded"]) == 3

def test_restore_duplicate_via_api(static_video: db.Video) -> None:
    extract_frames(static_video, "interval", interval=0.5)
    group, = deduplicate(static_video["id"], "exact", None, "sharpest", lambda _: None)
    discarded_id = group["discarded"][0]
    with TestClient(app, headers={"X-Token": token()}) as client:
        response = client.patch(f"/api/frames/{discarded_id}", json={"status": "kept"})
        assert response.status_code == 200
        assert response.json()["duplicate_of"] is None
        assert response.json()["status"] == "kept"
        assert client.get(f"/api/frames/{discarded_id}/image").status_code == 200

