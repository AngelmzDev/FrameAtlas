from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from frameatlas import db, scenes
from frameatlas.export import ContactRequest, ExportRequest, contact_sheet, export_frames
from frameatlas.extraction import extract_frames
from frameatlas.importer import import_video


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp"])
def test_export_images_preserves_sources(video_file: Path, data_home: Path, fmt: str) -> None:
    video = import_video(video_file)
    scene = scenes.detect(video, "content", None, 0.6, lambda _: None)[0]
    assert extract_frames(video, "manual", timestamp=scene["start"] + 0.1) == 1
    with db.connect() as connection:
        frame = db.list_frames(connection, video["id"])[0]
    original = video_file.read_bytes()
    frame_path = Path(frame["path"])
    frame_bytes = frame_path.read_bytes()
    result = export_frames(ExportRequest.model_validate({"scene_id": scene["id"], "name": "sample", "format": fmt}))
    folder = Path(str(result["path"]))
    assert folder.parent == data_home / "exports"
    path, = list(folder.iterdir())
    assert path.name == f"original_{frame['ts']:.3f}.{fmt}"
    with Image.open(path) as output:
        assert output.size == (frame["width"], frame["height"])
        assert output.format == fmt.upper()
    result = export_frames(ExportRequest(frame_ids=[frame["id"]], width=80))
    files = result["files"]
    assert isinstance(files, list)
    with Image.open(files[0]) as output:
        assert output.size == (80, 60)
    assert video_file.read_bytes() == original and frame_path.read_bytes() == frame_bytes


@pytest.mark.parametrize("fmt", ["png", "jpeg", "pdf"])
def test_contact_sheet_layout(video_file: Path, data_home: Path, fmt: str) -> None:
    video = import_video(video_file)
    extract_frames(video, "interval", interval=2)
    result = contact_sheet(ContactRequest.model_validate({
        "video_id": video["id"], "format": fmt, "columns": 2, "rows": 2, "thumbnail_width": 90,
        "thumbnail_height": 70, "margin": 10, "spacing": 5, "titles": True, "numbers": True,
    }))
    path = Path(result["path"])
    assert path.parent.parent == data_home / "exports"
    if fmt == "pdf":
        assert path.read_bytes().startswith(b"%PDF-")
    else:
        with Image.open(path) as output:
            assert output.size == (2 * 90 + 2 * 10 + 5, 2 * 70 + 2 * 10 + 5)
    with pytest.raises(ValueError, match="fewer cells"):
        contact_sheet(ContactRequest(video_id=video["id"], rows=1, columns=1))

