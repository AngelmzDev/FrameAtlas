from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypedDict, cast

from .config import home
from .ffprobe import VideoInfo

Status = Literal["kept", "discarded"]


class Video(TypedDict):
    id: int
    path: str
    name: str
    duration: float
    width: int
    height: int
    fps: float
    codec: str
    size: int
    bitrate: int
    audio_tracks: int
    mtime: float
    imported_at: str
    managed: bool


class Scene(TypedDict):
    id: int
    video_id: int
    idx: int
    start: float
    end: float
    representative_ts: float | None


class FrameMetadata(TypedDict):
    video_id: int
    ts: float
    path: str
    thumb_path: str
    width: int
    height: int
    format: str
    sharpness: float
    brightness: float
    phash: str
    quality: float
    reason: str



class FrameData(FrameMetadata, total=False):
    scene_id: int | None
    score: float | None
    selection_reason: str


class Frame(FrameMetadata):
    id: int
    scene_id: int | None
    score: float | None
    selection_reason: str
    status: Status
    duplicate_of: int | None
    favorite: bool
    notes: str


class FramePatch(TypedDict, total=False):
    favorite: bool
    notes: str
    status: Status


MIGRATIONS: tuple[tuple[str, ...], ...] = ((
    """CREATE TABLE videos (
        id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        duration REAL NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, fps REAL NOT NULL,
        codec TEXT NOT NULL, size INTEGER NOT NULL, bitrate INTEGER NOT NULL, audio_tracks INTEGER NOT NULL,
        mtime REAL NOT NULL, imported_at TEXT NOT NULL, managed INTEGER NOT NULL CHECK (managed IN (0, 1))
    )""",
    """CREATE TABLE scenes (
        id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
        idx INTEGER NOT NULL, start REAL NOT NULL, end REAL NOT NULL, UNIQUE (video_id, idx)
    )""",
    """CREATE TABLE frames (
        id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
        scene_id INTEGER REFERENCES scenes(id) ON DELETE SET NULL, ts REAL NOT NULL,
        path TEXT NOT NULL UNIQUE, thumb_path TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
        format TEXT NOT NULL, sharpness REAL NOT NULL, brightness REAL NOT NULL, phash TEXT NOT NULL,
        quality REAL NOT NULL CHECK (quality BETWEEN 0 AND 1),
        status TEXT NOT NULL DEFAULT 'kept' CHECK (status IN ('kept', 'discarded')),
        reason TEXT NOT NULL DEFAULT '', duplicate_of INTEGER REFERENCES frames(id) ON DELETE SET NULL,
        favorite INTEGER NOT NULL DEFAULT 0 CHECK (favorite IN (0, 1)), notes TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX frames_video_ts ON frames (video_id, ts, id)",
), (
    "ALTER TABLE scenes ADD COLUMN representative_ts REAL",
    "ALTER TABLE frames ADD COLUMN score REAL",
    "ALTER TABLE frames ADD COLUMN selection_reason TEXT NOT NULL DEFAULT ''",
    """CREATE TABLE jobs (
        id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL, progress REAL NOT NULL DEFAULT 0,
        error TEXT, result TEXT
    )""",
))


@contextmanager
def connect(directory: Path | None = None) -> Iterator[sqlite3.Connection]:
    database = sqlite3.connect((directory if directory is not None else home()) / "library.sqlite", timeout=30)
    database.row_factory = sqlite3.Row
    try:
        database.execute("PRAGMA foreign_keys = ON")
        database.execute("PRAGMA journal_mode = WAL")
        if int(database.execute("PRAGMA user_version").fetchone()[0]) != len(MIGRATIONS):
            with database:
                database.execute("BEGIN IMMEDIATE")
                version = int(database.execute("PRAGMA user_version").fetchone()[0])
                if version > len(MIGRATIONS):
                    raise RuntimeError(f"Unsupported database version: {version}")
                for index in range(version, len(MIGRATIONS)):
                    for statement in MIGRATIONS[index]:
                        database.execute(statement)
                    database.execute(f"PRAGMA user_version = {index + 1}")
        with database:
            yield database
    finally:
        database.close()


def _video(row: sqlite3.Row) -> Video:
    result = cast(Video, dict(row))
    result["managed"] = bool(row["managed"])
    return result


def _frame(row: sqlite3.Row) -> Frame:
    result = cast(Frame, dict(row))
    result["favorite"] = bool(row["favorite"])
    return result


def get_video(db: sqlite3.Connection, video_id: int) -> Video | None:
    row = db.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
    return _video(row) if row is not None else None


def list_videos(db: sqlite3.Connection) -> list[Video]:
    return [_video(row) for row in db.execute("SELECT * FROM videos ORDER BY id")]


def insert_video(db: sqlite3.Connection, path: Path, name: str, info: VideoInfo, managed: bool) -> Video:
    row = db.execute(
        """INSERT INTO videos (path, name, duration, width, height, fps, codec, size, bitrate,
           audio_tracks, mtime, imported_at, managed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           RETURNING *""",
        (str(path), name, info.duration, info.width, info.height, info.fps, info.codec, info.size,
         info.bitrate, info.audio_tracks, info.mtime, datetime.now(timezone.utc).isoformat(), managed),
    ).fetchone()
    return _video(row)


def insert_scene(db: sqlite3.Connection, video_id: int, idx: int, start: float, end: float) -> Scene:
    row = db.execute(
        "INSERT INTO scenes (video_id, idx, start, end) VALUES (?, ?, ?, ?) RETURNING *",
        (video_id, idx, start, end),
    ).fetchone()
    return cast(Scene, dict(row))


def list_scenes(db: sqlite3.Connection, video_id: int) -> list[Scene]:
    return [
        cast(Scene, dict(row))
        for row in db.execute("SELECT * FROM scenes WHERE video_id = ? ORDER BY idx", (video_id,))
    ]


def insert_frame(db: sqlite3.Connection, frame: FrameData) -> Frame:
    row = db.execute(
        """INSERT INTO frames (video_id, ts, path, thumb_path, width, height, format, sharpness,
           brightness, phash, quality, reason, scene_id, score, selection_reason)
           VALUES (:video_id, :ts, :path, :thumb_path, :width, :height, :format, :sharpness,
           :brightness, :phash, :quality, :reason, :scene_id, :score, :selection_reason) RETURNING *""",
        {"scene_id": None, "score": None, "selection_reason": "", **frame},
    ).fetchone()
    return _frame(row)


def get_frame(db: sqlite3.Connection, frame_id: int) -> Frame | None:
    row = db.execute("SELECT * FROM frames WHERE id = ?", (frame_id,)).fetchone()
    return _frame(row) if row is not None else None


def get_frame_by_path(db: sqlite3.Connection, path: Path) -> Frame | None:
    row = db.execute("SELECT * FROM frames WHERE path = ?", (str(path),)).fetchone()
    return _frame(row) if row is not None else None


def list_frames(db: sqlite3.Connection, video_id: int, status: Status | None = None) -> list[Frame]:
    query = "SELECT * FROM frames WHERE video_id = ?"
    if status is None:
        return [_frame(row) for row in db.execute(query + " ORDER BY ts, id", (video_id,))]
    return [_frame(row) for row in db.execute(query + " AND status = ? ORDER BY ts, id", (video_id, status))]


def update_frame(db: sqlite3.Connection, frame_id: int, patch: FramePatch) -> Frame | None:
    row = db.execute(
        """UPDATE frames SET favorite = COALESCE(:favorite, favorite), notes = COALESCE(:notes, notes),
           status = COALESCE(:status, status),
           reason = CASE WHEN :status = 'kept' AND duplicate_of IS NOT NULL THEN '' ELSE reason END,
           duplicate_of = CASE WHEN :status = 'kept' THEN NULL ELSE duplicate_of END
           WHERE id = :id RETURNING *""",
        {"favorite": None, "notes": None, "status": None, **patch, "id": frame_id},
    ).fetchone()
    return _frame(row) if row is not None else None
