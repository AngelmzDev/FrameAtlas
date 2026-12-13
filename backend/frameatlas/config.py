from __future__ import annotations

import os
import secrets
from pathlib import Path


def home() -> Path:
    configured = os.environ.get("FRAMEATLAS_HOME")
    directory = (Path(configured).expanduser() if configured else Path.home() / "FrameAtlas").resolve()
    for name in ("frames", "thumbs", "exports", "cache", "videos"):
        (directory / name).mkdir(parents=True, exist_ok=True)
    return directory


def token() -> str:
    directory = home()
    target = directory / "token.txt"
    try:
        return target.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        pass

    value = secrets.token_urlsafe(32)
    staged = directory / f".token-{secrets.token_hex(16)}"
    try:
        descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as output:
            output.write(value + "\n")
        try:
            os.link(staged, target)
        except FileExistsError:
            return target.read_text(encoding="ascii").strip()
        return value
    finally:
        staged.unlink(missing_ok=True)

