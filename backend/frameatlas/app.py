from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal, cast

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from . import db, dedup, scenes
from .config import home, token
from .export import ContactRequest, ExportRequest, contact_sheet, export_frames
from .extraction import ImageFormat, Method, extract_frames
from .ffprobe import ProbeError
from .importer import ImportMode, import_videos
from .jobs import Checkpoint, JobQueue

@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    workers = int(os.environ.get("FRAMEATLAS_JOB_WORKERS", "2"))
    if not 1 <= workers <= 32:
        raise ValueError("FRAMEATLAS_JOB_WORKERS must be between 1 and 32")
    queue = JobQueue(home(), {"extract": _extract, "scenes": _detect, "dedup": _dedup}, workers)
    application.state.jobs = queue
    try:
        yield
    finally:
        queue.close()


app = FastAPI(title="FrameAtlas", lifespan=lifespan)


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
    per_scene: int = Field(default=1, ge=1, le=100)


class SceneDetectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    mode: scenes.Mode = "content"
    threshold: float | None = Field(default=None, gt=0, le=255)
    min_duration: float = Field(default=0.6, ge=0)


class ScenePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, gt=0)


class SplitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    timestamp: float = Field(gt=0)


class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_ids: tuple[int, int]


class DedupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    method: dedup.Method = "exact"
    threshold: float | None = Field(default=None, ge=0)
    keep: dedup.Keep = "sharpest"
    manual_ids: tuple[int, ...] = ()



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


def _video(video_id: int) -> db.Video:
    with db.connect() as connection:
        video = db.get_video(connection, video_id)
    if video is None:
        raise HTTPException(404, "Video not found")
    return video


def _extract(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int]:
    body = ExtractRequest.model_validate(payload["options"])
    count = extract_frames(
        _video(payload["video_id"]), body.method, interval=body.interval, start=body.start,
        end=body.end, timestamp=body.timestamp, fmt=body.format, per_scene=body.per_scene,
        on_progress=lambda done, total: checkpoint(done / max(total, 1)),
    )
    return {"count": count}


def _detect(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int]:
    body = SceneDetectRequest.model_validate(payload["options"])
    result = scenes.detect(_video(payload["video_id"]), body.mode, body.threshold, body.min_duration, checkpoint)
    return {"count": len(result)}


def _dedup(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, list[dedup.Group]]:
    body = DedupRequest.model_validate(payload["options"])
    groups = dedup.deduplicate(
        payload["video_id"], body.method, body.threshold, body.keep, checkpoint, manual_ids=body.manual_ids,
    )
    return {"groups": groups}


def _queue(request: Request) -> JobQueue:
    return cast(JobQueue, request.app.state.jobs)


def _submit(request: Request, video_id: int, kind: str, body: BaseModel) -> dict[str, int]:
    _video(video_id)
    return {"job_id": _queue(request).submit(kind, {"video_id": video_id, "options": body.model_dump(mode="json")})}


@app.post("/api/videos/{video_id}/extract", status_code=202)
def extract_endpoint(video_id: int, body: ExtractRequest, request: Request) -> dict[str, int]:
    return _submit(request, video_id, "extract", body)


@app.post("/api/videos/{video_id}/scenes", status_code=202)
def detect_endpoint(video_id: int, body: SceneDetectRequest, request: Request) -> dict[str, int]:
    return _submit(request, video_id, "scenes", body)


@app.get("/api/videos/{video_id}/scenes")
def scenes_endpoint(video_id: int) -> list[db.Scene]:
    _video(video_id)
    with db.connect() as connection:
        return db.list_scenes(connection, video_id)


def _edit_scene(
    scene_id: int, action: str, *, start: float | None = None, end: float | None = None,
    other_id: int | None = None,
) -> list[db.Scene]:
    try:
        return scenes.edit(scene_id, action, start=start, end=end, other_id=other_id)
    except KeyError as exc:
        raise HTTPException(404, "Scene not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.patch("/api/scenes/{scene_id}")
def patch_scene_endpoint(scene_id: int, body: ScenePatchRequest) -> list[db.Scene]:
    if any(getattr(body, name) is None for name in body.model_fields_set):
        raise HTTPException(422, "Patched fields cannot be null")
    return _edit_scene(scene_id, "patch", start=body.start, end=body.end)


@app.delete("/api/scenes/{scene_id}")
def delete_scene_endpoint(scene_id: int) -> list[db.Scene]:
    return _edit_scene(scene_id, "delete")


@app.post("/api/scenes/{scene_id}/split")
def split_scene_endpoint(scene_id: int, body: SplitRequest) -> list[db.Scene]:
    return _edit_scene(scene_id, "split", start=body.timestamp)


@app.post("/api/scenes/merge")
def merge_scenes_endpoint(body: MergeRequest) -> list[db.Scene]:
    left, right = body.scene_ids
    return _edit_scene(left, "merge", other_id=right)


@app.post("/api/videos/{video_id}/dedup", status_code=202)
def dedup_endpoint(video_id: int, body: DedupRequest, request: Request) -> dict[str, int]:
    if body.threshold is not None and body.threshold > (1 if body.method == "similarity" else 64):
        raise HTTPException(422, "Threshold is outside the supported range")
    if body.manual_ids and body.keep != "manual":
        raise HTTPException(422, "manual_ids requires keep=manual")
    return _submit(request, video_id, "dedup", body)


@app.get("/api/jobs")
def jobs_endpoint(request: Request) -> list[dict[str, Any]]:
    return _queue(request).list()


@app.get("/api/jobs/{job_id}")
def job_endpoint(job_id: int, request: Request) -> dict[str, Any]:
    try:
        return _queue(request).get(job_id)
    except KeyError as exc:
        raise HTTPException(404, "Job not found") from exc


@app.post("/api/jobs/{job_id}/{action}")
def job_action_endpoint(
    job_id: int, action: Literal["cancel", "pause", "resume", "retry"], request: Request,
) -> dict[str, Any]:
    try:
        return _queue(request).change(job_id, action)
    except KeyError as exc:
        raise HTTPException(404, "Job not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/export")
def export_endpoint(body: ExportRequest) -> dict[str, str | list[str]]:
    try:
        return export_frames(body)
    except KeyError as exc:
        raise HTTPException(404, "Selection not found") from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/contact-sheet")
def contact_endpoint(body: ContactRequest) -> dict[str, str]:
    try:
        return contact_sheet(body)
    except KeyError as exc:
        raise HTTPException(404, "Selection not found") from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(400, str(exc)) from exc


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
