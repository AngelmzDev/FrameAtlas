from __future__ import annotations

import sqlite3
from pathlib import Path

from frameatlas import db
from frameatlas.config import home
from frameatlas.importer import import_video


def test_schema_and_scenes(video_file: Path) -> None:
    video = import_video(video_file)
    expected = {
        "videos": "id path name duration width height fps codec size bitrate audio_tracks mtime imported_at managed",
        "scenes": "id video_id idx start end representative_ts",
        "frames": "id video_id scene_id ts path thumb_path width height format sharpness brightness phash quality status reason duplicate_of favorite notes score selection_reason",
    }
    with db.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        for table, columns in expected.items():
            assert [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")] == columns.split()
        scene = db.insert_scene(connection, video["id"], 0, 0.0, 6.0)
    with db.connect() as connection:
        assert db.list_scenes(connection, video["id"]) == [scene]

def test_migrate_version_one_preserves_frames_and_scene_links() -> None:
    directory = home()
    connection = sqlite3.connect(directory / "library.sqlite")
    try:
        with connection:
            for statement in db.MIGRATIONS[0]:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.execute(
                "INSERT INTO videos VALUES (1, 'source.mp4', 'source.mp4', 2, 20, 10, 25,"
                " 'mpeg4', 44, 100, 0, 0, 'synthetic', 0)"
            )
            connection.execute("INSERT INTO scenes VALUES (1, 1, 0, 0, 2)")
            connection.execute(
                """INSERT INTO frames (id, video_id, scene_id, ts, path, thumb_path, width, height,
                   format, sharpness, brightness, phash, quality, status, reason, favorite, notes)
                   VALUES (1, 1, 1, 0.5, 'frame.png', 'thumb.jpg', 20, 10, 'png',
                   20, 100, '1234', 1, 'discarded', 'old', 1, 'preserve')"""
            )
    finally:
        connection.close()
    with db.connect(directory) as migrated:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == 2
        assert migrated.execute("PRAGMA foreign_key_check").fetchall() == []
        frame = db.get_frame(migrated, 1)
        assert frame is not None
        assert frame["status"] == "discarded" and frame["favorite"]
        assert frame["notes"] == "preserve" and frame["reason"] == "old"
        assert frame.get("scene_id") == 1 and frame.get("score") is None
        assert frame.get("selection_reason") == ""
        assert db.list_scenes(migrated, 1)[0]["representative_ts"] is None

