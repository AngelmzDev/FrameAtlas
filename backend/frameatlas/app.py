from __future__ import annotations

import json
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Any, Literal, TypedDict, cast

import cv2
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from . import db, dedup, scenes
from .config import home, token
from .export import ContactRequest, ExportRequest, contact_sheet, export_frames
from .extraction import ImageFormat, Method, extract_frames
from .ffprobe import ProbeError, validate_path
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
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class VideoDetail(db.Video):
    kept: int
    discarded: int
    favorites: int
    discard_reasons: dict[str, int]
    thumbnail_id: int | None
    scene_thumbnails: dict[int, int]


class FramePage(TypedDict):
    items: list[db.Frame]
    total: int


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
    path = request.url.path
    if request.method == "GET" and (
        path == "/api/health"
        or (not path.startswith("/api") and path not in {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"})
    ):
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
    paths = [item.strip().strip('"\'').strip() for item in paths]  # tolerate quotes from Explorer's Copy as path
    if not all(path for path in paths):
        raise HTTPException(422, "Import paths cannot be empty")
    if any(item.lower().startswith(("http://", "https://")) for item in paths):
        raise HTTPException(400, "Links are not supported: FrameAtlas imports video files already on your disk. Paste the file or folder path (for example C:\\Videos\\clip.mp4).")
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


@app.get("/api/videos/{video_id}")
def video_detail(video_id: int) -> VideoDetail:
    with db.connect() as connection:
        video = db.get_video(connection, video_id)
        if video is None:
            raise HTTPException(404, "Video not found")
        counts = connection.execute(
            """SELECT COUNT(*) FILTER (WHERE status = 'kept') AS kept,
                      COUNT(*) FILTER (WHERE status = 'discarded') AS discarded,
                      COUNT(*) FILTER (WHERE favorite = 1) AS favorites
               FROM frames WHERE video_id = ?""", (video_id,),
        ).fetchone()
        reasons = dict(connection.execute(
            "SELECT reason, COUNT(*) FROM frames WHERE video_id = ? AND status = 'discarded' GROUP BY reason",
            (video_id,),
        ).fetchall())
        thumbnail = connection.execute(
            "SELECT id FROM frames WHERE video_id = ? ORDER BY status = 'kept' DESC, ts, id LIMIT 1",
            (video_id,),
        ).fetchone()
        scene_thumbnails = dict(connection.execute(
            """SELECT scene_id, id FROM (
                   SELECT f.scene_id, f.id, ROW_NUMBER() OVER (
                       PARTITION BY f.scene_id ORDER BY f.status = 'kept' DESC,
                       ABS(f.ts - COALESCE(s.representative_ts, (s.start + s.end) / 2)), f.id
                   ) AS rank FROM frames f JOIN scenes s ON s.id = f.scene_id WHERE f.video_id = ?
               ) WHERE rank = 1""", (video_id,),
        ).fetchall())
    return {
        **video, "kept": counts["kept"], "discarded": counts["discarded"], "favorites": counts["favorites"],
        "discard_reasons": reasons, "thumbnail_id": thumbnail[0] if thumbnail else None,
        "scene_thumbnails": scene_thumbnails,
    }


def _extract(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int | float]:
    started = perf_counter()
    body = ExtractRequest.model_validate(payload["options"])
    count = extract_frames(
        _video(payload["video_id"]), body.method, interval=body.interval, start=body.start,
        end=body.end, timestamp=body.timestamp, fmt=body.format, per_scene=body.per_scene,
        on_progress=lambda done, total: checkpoint(done / max(total, 1)),
    )
    # Keep the existing public extraction result intact.
    return {"count": count, "seconds": perf_counter() - started}


def _detect(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int | float]:
    started = perf_counter()
    body = SceneDetectRequest.model_validate(payload["options"])
    result = scenes.detect(_video(payload["video_id"]), body.mode, body.threshold, body.min_duration, checkpoint)
    return {"count": len(result), "seconds": perf_counter() - started}


def _dedup(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, list[dedup.Group] | float]:
    started = perf_counter()
    body = DedupRequest.model_validate(payload["options"])
    groups = dedup.deduplicate(
        payload["video_id"], body.method, body.threshold, body.keep, checkpoint, manual_ids=body.manual_ids,
    )
    return {"groups": groups, "seconds": perf_counter() - started}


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


def _preview(video: db.Video, timestamp: float) -> Response:
    try:
        source = validate_path(video["path"])
        capture = cv2.VideoCapture(str(source))
        try:
            if timestamp:
                capture.set(cv2.CAP_PROP_POS_FRAMES, int(timestamp * video["fps"]))
            success, image = capture.read()
            if not success:
                raise HTTPException(404, "Video preview unavailable")
        finally:
            capture.release()
        height, width = image.shape[:2]
        scale = min(1.0, 320 / max(height, width))
        if scale < 1:
            size = max(1, round(width * scale)), max(1, round(height * scale))
            image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        success, encoded = cv2.imencode(".jpg", image)
        if not success:
            raise HTTPException(404, "Video preview unavailable")
        return Response(encoded.tobytes(), media_type="image/jpeg")
    except (ProbeError, OSError, cv2.error) as exc:
        raise HTTPException(404, "Video preview unavailable") from exc


@app.get("/api/videos/{video_id}/thumb")
def video_thumb(video_id: int) -> Response:
    return _preview(_video(video_id), 0)


@app.get("/api/scenes/{scene_id}/thumb")
def scene_thumb(scene_id: int) -> Response:
    with db.connect() as connection:
        try:
            scene = scenes.get(connection, scene_id)
        except KeyError as exc:
            raise HTTPException(404, "Scene not found") from exc
    timestamp = scene["representative_ts"]
    if timestamp is None:
        timestamp = (scene["start"] + scene["end"]) / 2
    return _preview(_video(scene["video_id"]), timestamp)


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
def jobs_endpoint(request: Request, video_id: int | None = None) -> list[dict[str, Any]]:
    if video_id is None:
        return [_public_job(job) for job in _queue(request).list()]
    with db.connect() as connection:
        rows = connection.execute(
            "SELECT * FROM jobs WHERE json_extract(payload, '$.video_id') = ? ORDER BY id DESC", (video_id,),
        )
        return [
            {**_public_job(_queue(request)._public(row)), "options": json.loads(row["payload"])["options"]}
            for row in rows
        ]


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    if isinstance(job["result"], dict) and "seconds" in job["result"]:
        result = dict(job["result"])
        return {**job, "seconds": result.pop("seconds"), "result": result}
    return job


@app.get("/api/jobs/{job_id}")
def job_endpoint(job_id: int, request: Request) -> dict[str, Any]:
    try:
        return _public_job(_queue(request).get(job_id))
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
def frames_endpoint(
    video_id: int, status: db.Status | None = None, scene_id: int | None = Query(None, gt=0),
    favorite: bool | None = None, limit: int | None = Query(None, ge=1, le=500),
    offset: int | None = Query(None, ge=0),
) -> list[db.Frame] | FramePage:
    with db.connect() as connection:
        if db.get_video(connection, video_id) is None:
            raise HTTPException(404, "Video not found")
        if scene_id is favorite is limit is offset is None:
            return db.list_frames(connection, video_id, status)
        where = " WHERE video_id = ?"
        values: list[int | str] = [video_id]
        for column, value in (("status", status), ("scene_id", scene_id), ("favorite", favorite)):
            if value is not None:
                where += f" AND {column} = ?"
                values.append(value)
        connection.execute("BEGIN")
        total = connection.execute("SELECT COUNT(*) FROM frames" + where, values).fetchone()[0]
        rows = connection.execute(
            "SELECT * FROM frames" + where + " ORDER BY ts, id LIMIT ? OFFSET ?",
            (*values, limit or 100, offset or 0),
        )
        return {"items": [db._frame(row) for row in rows], "total": total}


@app.get("/api/frames/{frame_id}")
def frame_detail(frame_id: int) -> db.Frame:
    with db.connect() as connection:
        frame = db.get_frame(connection, frame_id)
    if frame is None:
        raise HTTPException(404, "Frame not found")
    return frame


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
        if frame is not None and body.status == "discarded" and not frame["reason"]:
            connection.execute("UPDATE frames SET reason = 'manual' WHERE id = ?", (frame_id,))
            frame["reason"] = "manual"
        elif frame is not None and body.status == "kept" and frame["reason"] == "manual":
            connection.execute("UPDATE frames SET reason = '' WHERE id = ?", (frame_id,))
            frame["reason"] = ""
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


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str) -> FileResponse:
    if path.startswith("api"):
        raise HTTPException(404, "API route not found")
    root = FRONTEND_DIST.resolve()
    index = (root / "index.html").resolve()
    if not index.is_relative_to(root) or not index.is_file():
        raise HTTPException(404, "Interfaz sin compilar. Ejecuta npm run build en frontend/.")
    try:
        asset = (root / path).resolve()
        if not asset.is_relative_to(root):
            raise HTTPException(404, "Asset not found")
        if asset.is_file():
            return FileResponse(asset, headers={"Referrer-Policy": "no-referrer"})
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(404, "Asset not found") from exc
    if path.startswith("assets/"):
        raise HTTPException(404, "Asset not found")
    return FileResponse(index, headers={"Referrer-Policy": "no-referrer"})
