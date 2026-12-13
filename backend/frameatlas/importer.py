from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from . import db
from .config import home
from .ffprobe import EXTENSIONS, ProbeError, probe, validate_path

ImportMode = Literal["reference", "copy"]


def _find_existing(connection: sqlite3.Connection, source: Path, destination: Path) -> db.Video | None:
    candidates = (os.path.normcase(str(source)), os.path.normcase(str(destination)))
    return next(
        (video for video in db.list_videos(connection) if os.path.normcase(video["path"]) in candidates),
        None,
    )


def import_video(path: str | Path, mode: ImportMode = "reference") -> db.Video:
    if mode not in ("reference", "copy"):
        raise ValueError(f"Unknown import mode: {mode}")
    source = validate_path(path)
    directory = home()
    path_digest = hashlib.sha256(os.fsencode(os.path.normcase(str(source)))).hexdigest()
    destination = directory / "videos" / (path_digest + source.suffix.lower())
    copied = False
    try:
        with db.connect(directory) as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = _find_existing(connection, source, destination)
            if existing is not None:
                return existing
            info = probe(source)
            if mode == "copy":
                with source.open("rb") as original, destination.open("xb") as managed:
                    copied = True
                    shutil.copyfileobj(original, managed)
                shutil.copystat(source, destination)
            return db.insert_video(connection, destination if copied else source, source.name, info, copied)
    except BaseException:
        if copied:
            destination.unlink(missing_ok=True)
        raise


def import_folder(path: str | Path, mode: ImportMode = "reference") -> list[db.Video]:
    try:
        folder = Path(path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ProbeError(f"Invalid folder path: {path}") from exc
    if not folder.is_dir():
        raise ProbeError(f"Not a folder: {folder}")

    managed = (home() / "videos").resolve()
    sources = sorted(
        entry for entry in folder.rglob("*")
        if entry.suffix.lower() in EXTENSIONS and entry.is_file()
        and not entry.resolve().is_relative_to(managed)
    )
    return import_videos(sources, mode)


def import_videos(paths: Iterable[str | Path], mode: ImportMode = "reference") -> list[db.Video]:
    if mode not in ("reference", "copy"):
        raise ValueError(f"Unknown import mode: {mode}")
    imported: dict[int, db.Video] = {}
    for path in paths:
        try:
            is_folder = Path(path).expanduser().is_dir()
        except (OSError, RuntimeError, ValueError) as exc:
            raise ProbeError(f"Invalid import path: {path}") from exc
        videos = import_folder(path, mode) if is_folder else [import_video(path, mode)]
        imported.update((video["id"], video) for video in videos)
    return list(imported.values())

