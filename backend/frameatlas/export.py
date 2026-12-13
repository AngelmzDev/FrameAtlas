from __future__ import annotations

import ntpath
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import db, scenes
from .config import home
from .dedup import frame_path

MAX_PIXELS = 40_000_000


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    video_id: int | None = Field(default=None, gt=0)
    scene_id: int | None = Field(default=None, gt=0)
    frame_ids: list[int] | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,59}$")

    @model_validator(mode="after")
    def check_selection(self) -> Selection:
        if sum(value is not None for value in (self.video_id, self.scene_id, self.frame_ids)) != 1:
            raise ValueError("Select exactly one video_id, scene_id or frame_ids")
        if self.name is not None and ntpath.isreserved(self.name):
            raise ValueError("Reserved export name")
        return self


class ExportRequest(Selection):
    format: Literal["png", "jpeg", "webp"] = "png"
    width: int | None = Field(default=None, ge=1, le=8192)
    height: int | None = Field(default=None, ge=1, le=8192)


class ContactRequest(Selection):
    format: Literal["png", "jpeg", "pdf"] = "png"
    columns: int = Field(default=4, ge=1, le=100)
    rows: int | None = Field(default=None, ge=1, le=1000)
    thumbnail_width: int = Field(default=240, ge=1, le=2048)
    thumbnail_height: int = Field(default=160, ge=1, le=2048)
    margin: int = Field(default=12, ge=0, le=1024)
    spacing: int = Field(default=8, ge=0, le=1024)
    background: str = Field(default="#202020", max_length=50)
    titles: bool = False
    timestamps: bool = True
    numbers: bool = False


def _selection(directory: Path, request: Selection) -> list[tuple[db.Frame, db.Video]]:
    with db.connect(directory) as connection:
        if request.frame_ids is not None:
            frames = []
            for frame_id in dict.fromkeys(request.frame_ids):
                frame = db.get_frame(connection, frame_id)
                if frame is None:
                    raise KeyError(frame_id)
                frames.append(frame)
        else:
            video_id = request.video_id
            if request.scene_id is not None:
                video_id = scenes.get(connection, request.scene_id)["video_id"]
            if video_id is None or db.get_video(connection, video_id) is None:
                raise KeyError(video_id)
            frames = [
                frame for frame in db.list_frames(connection, video_id, "kept")
                if request.scene_id is None or frame.get("scene_id") == request.scene_id
            ]
        videos = {video["id"]: video for video in db.list_videos(connection)}
    if not frames:
        raise ValueError("No frames in the selection")
    return [(frame, videos[frame["video_id"]]) for frame in frames]


@contextmanager
def _destination(directory: Path, name: str) -> Iterator[Path]:
    root = directory / "exports"
    if root.resolve(strict=True) != root:
        raise ValueError("Invalid exports directory")
    folder = root / f"{name}-{secrets.token_hex(8)}"
    folder.mkdir()
    try:
        yield folder
    except BaseException:
        for path in folder.iterdir():
            path.unlink()
        folder.rmdir()
        raise


def _size(width: int, height: int) -> tuple[int, int]:
    if width * height > MAX_PIXELS or max(width, height) > 65500:
        raise ValueError("Output dimensions are too large")
    return width, height


def _export_name(video: db.Video, frame: db.Frame, extension: str, occupied: set[str]) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(video["name"]).stem).strip("_")[:100] or "video"
    ts = f"{frame['ts']:.3f}"
    filename = f"{stem}_{ts}.{extension}"
    if filename.lower() in occupied:
        filename = f"{stem}_{ts}_{frame['id']}.{extension}"
    occupied.add(filename.lower())
    return filename


def export_frames(request: ExportRequest) -> dict[str, str | list[str]]:
    directory = home()
    selection = _selection(directory, request)
    files: list[str] = []
    occupied: set[str] = set()
    with _destination(directory, request.name or "frames") as folder:
        for frame, video in selection:
            path = folder / _export_name(video, frame, request.format, occupied)
            with Image.open(frame_path(directory, frame)) as source:
                image = source.convert("RGB")
                if request.width or request.height:
                    width = request.width or max(1, round(image.width * (request.height or 1) / image.height))
                    height = request.height or max(1, round(image.height * (request.width or 1) / image.width))
                    image = image.resize(_size(width, height), Image.Resampling.LANCZOS)
                with path.open("xb") as output:
                    image.save(output, format=request.format.upper())
            files.append(str(path))
    return {"path": str(folder), "files": files}


def _label(request: ContactRequest, index: int, video: db.Video, frame: db.Frame) -> str:
    parts: list[str] = []
    if request.numbers:
        parts.append(f"#{index + 1}")
    if request.titles:
        parts.append(video["name"])
    if request.timestamps:
        parts.append(f"{frame['ts']:.3f}s")
    return " ".join(parts)


def contact_sheet(request: ContactRequest) -> dict[str, str]:
    directory = home()
    selection = _selection(directory, request)
    rows = request.rows or ((len(selection) + request.columns - 1) // request.columns)
    if len(selection) > rows * request.columns:
        raise ValueError("The grid has fewer cells than selected frames")
    width = request.columns * request.thumbnail_width + (request.columns - 1) * request.spacing + 2 * request.margin
    height = rows * request.thumbnail_height + (rows - 1) * request.spacing + 2 * request.margin
    background = ImageColor.getcolor(request.background, "RGB")
    sheet = Image.new("RGB", _size(width, height), background)
    font = ImageFont.load_default()
    for index, (frame, video) in enumerate(selection):
        row, column = divmod(index, request.columns)
        x = request.margin + column * (request.thumbnail_width + request.spacing)
        y = request.margin + row * (request.thumbnail_height + request.spacing)
        cell = Image.new("RGB", (request.thumbnail_width, request.thumbnail_height), background)
        caption = _label(request, index, video, frame)
        label_height = min(16, cell.height - 1) if caption else 0
        with Image.open(frame_path(directory, frame)) as source:
            image = ImageOps.contain(source.convert("RGB"), (cell.width, cell.height - label_height))
        cell.paste(image, ((cell.width - image.width) // 2, (cell.height - label_height - image.height) // 2))
        if label_height:
            color = "black" if sum(background) > 384 else "white"
            ImageDraw.Draw(cell).text((2, cell.height - label_height), caption, fill=color, font=font)
        sheet.paste(cell, (x, y))
    with _destination(directory, request.name or "sheet") as folder:
        path = folder / f"{request.name or 'contact-sheet'}.{request.format}"
        with path.open("xb") as output:
            sheet.save(output, format=request.format.upper())
    return {"path": str(path)}
