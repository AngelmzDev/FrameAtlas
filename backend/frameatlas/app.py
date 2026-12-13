from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from . import db
from .config import home, token
from .extraction import ExtractionError, ImageFormat, Method, extract_frames
from .ffprobe import ProbeError
from .importer import ImportMode, import_videos

app = FastAPI(title="FrameAtlas")


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str | None = Field(default=None, min_length=1)
    paths: list[str] | None = Field(default=None, min_length=1)
    mode: ImportMode = "reference"


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    method: Method
    interval: float = Field(default=1.0, ge=0.001)
    start: float | None = None
    end: float | None = None
    timestamp: float | None = None
    format: ImageFormat = "png"


class PatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    favorite: bool | None = None
    notes: str | None = None
    status: db.Status | None = None


@app.middleware("http")
async def authenticate(request: Request, call_next: RequestResponseEndpoint) -> Response:
    if request.method == "GET" and request.url.path == "/api/health":
        return await call_next(request)
    supplied = request.headers.get("X-Token", "")
    if not supplied or not secrets.compare_digest(supplied.encode(), token().encode()):
        return JSONResponse({"detail": "Invalid or missing X-Token"}, status_code=401)
    return await call_next(request)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/videos/import")
def import_endpoint(body: ImportRequest) -> list[db.Video]:
    if (body.path is None) == (body.paths is None):
        raise HTTPException(422, "Provide exactly one of path or paths")
    paths = [body.path] if body.path is not None else (body.paths or [])
    if not all(path for path in paths):
        raise HTTPException(422, "Import paths cannot be empty")
    try:
        return import_videos(paths, body.mode)
    except (ProbeError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/videos")
def videos_endpoint() -> list[db.Video]:
    with db.connect() as connection:
        return db.list_videos(connection)


@app.post("/api/videos/{video_id}/extract")
def extract_endpoint(video_id: int, body: ExtractRequest) -> dict[str, int]:
    with db.connect() as connection:
        video = db.get_video(connection, video_id)
    if video is None:
        raise HTTPException(404, "Video not found")
    try:
        count = extract_frames(
            video, body.method, interval=body.interval, start=body.start,
            end=body.end, timestamp=body.timestamp, fmt=body.format,
        )
    except (ExtractionError, ProbeError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"count": count}


@app.get("/api/videos/{video_id}/frames")
def frames_endpoint(video_id: int, status: db.Status | None = None) -> list[db.Frame]:
    with db.connect() as connection:
        if db.get_video(connection, video_id) is None:
            raise HTTPException(404, "Video not found")
        return db.list_frames(connection, video_id, status)


@app.patch("/api/frames/{frame_id}")
def patch_endpoint(frame_id: int, body: PatchRequest) -> db.Frame:
    patch: db.FramePatch = {}
    if body.favorite is not None:
        patch["favorite"] = body.favorite
    if body.notes is not None:
        patch["notes"] = body.notes
    if body.status is not None:
        patch["status"] = body.status
    if any(getattr(body, name) is None for name in body.model_fields_set):
        raise HTTPException(422, "Patched fields cannot be null")
    with db.connect() as connection:
        frame = db.update_frame(connection, frame_id, patch)
    if frame is None:
        raise HTTPException(404, "Frame not found")
    return frame


def _frame_file(frame_id: int, thumbnail: bool) -> FileResponse:
    directory = home()
    with db.connect(directory) as connection:
        frame = db.get_frame(connection, frame_id)
    if frame is None:
        raise HTTPException(404, "Frame not found")
    category = "thumbs" if thumbnail else "frames"
    allowed = directory / category / str(frame["video_id"])
    path = Path(frame["thumb_path"] if thumbnail else frame["path"])
    try:
        resolved = path.resolve(strict=True)
        if resolved.parent != allowed or not resolved.is_file():
            raise FileNotFoundError(path)
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(404, "Frame file not found") from exc
    return FileResponse(resolved)


@app.get("/api/frames/{frame_id}/image")
def image_endpoint(frame_id: int) -> FileResponse:
    return _frame_file(frame_id, thumbnail=False)


@app.get("/api/frames/{frame_id}/thumb")
def thumb_endpoint(frame_id: int) -> FileResponse:
    return _frame_file(frame_id, thumbnail=True)

