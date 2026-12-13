from __future__ import annotations

from pathlib import Path

from frameatlas import db
from frameatlas.importer import import_video


def test_schema_and_scenes(video_file: Path) -> None:
    video = import_video(video_file)
    expected = {
        "videos": "id path name duration width height fps codec size bitrate audio_tracks mtime imported_at managed",
        "scenes": "id video_id idx start end",
        "frames": "id video_id scene_id ts path thumb_path width height format sharpness brightness phash quality status reason duplicate_of favorite notes",
    }
    with db.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        for table, columns in expected.items():
            assert [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")] == columns.split()
        scene = db.insert_scene(connection, video["id"], 0, 0.0, 6.0)
    with db.connect() as connection:
        assert db.list_scenes(connection, video["id"]) == [scene]

