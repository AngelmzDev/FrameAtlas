from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Condition
from typing import Any

from .db import connect


class Cancelled(Exception):
    pass


Checkpoint = Callable[[float], None]
Handler = Callable[[dict[str, Any], Checkpoint], dict[str, Any]]


class JobQueue:
    def __init__(self, directory: Path, handlers: dict[str, Handler], workers: int = 2) -> None:
        self.directory = directory
        self.handlers = handlers
        self.condition = Condition()
        self.closed = False
        self.active: set[int] = set()
        self.pool = ThreadPoolExecutor(max_workers=workers)
        with connect(directory) as db:
            db.execute("UPDATE jobs SET status = 'failed', error = 'interrupted', result = NULL WHERE status = 'running'")
            pending = [row[0] for row in db.execute("SELECT id FROM jobs WHERE status = 'queued'")]
        for job_id in pending:
            self.pool.submit(self._run, job_id)

    def close(self) -> None:
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.pool.shutdown(wait=True, cancel_futures=True)

    @staticmethod
    def _public(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"], "kind": row["kind"], "status": row["status"],
            "progress": row["progress"], "error": row["error"],
            "result": json.loads(row["result"]) if row["result"] else None,
        }

    def get(self, job_id: int) -> dict[str, Any]:
        with connect(self.directory) as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            return self._public(row)

    def list(self) -> list[dict[str, Any]]:
        with connect(self.directory) as db:
            return [self._public(row) for row in db.execute("SELECT * FROM jobs ORDER BY id DESC")]

    def submit(self, kind: str, payload: dict[str, Any]) -> int:
        with connect(self.directory) as db:
            job_id = int(db.execute(
                "INSERT INTO jobs (kind, payload, status) VALUES (?, ?, 'queued') RETURNING id",
                (kind, json.dumps(payload)),
            ).fetchone()[0])
        self.pool.submit(self._run, job_id)
        return job_id

    def change(self, job_id: int, action: str) -> dict[str, Any]:
        allowed = {
            "cancel": ("queued", "running", "paused"),
            "pause": ("queued", "running"),
            "resume": ("paused",),
            "retry": ("failed", "cancelled"),
        }
        with self.condition:
            status = self.get(job_id)["status"]
            if status not in allowed[action] or (action == "retry" and job_id in self.active):
                raise ValueError(f"Cannot {action} a {status} job")
            target = {
                "cancel": "cancelled", "pause": "paused", "retry": "queued",
                "resume": "running" if job_id in self.active else "queued",
            }[action]
            with connect(self.directory) as db:
                db.execute(
                    "UPDATE jobs SET status = ?, progress = CASE WHEN ? THEN 0 ELSE progress END,"
                    " error = NULL, result = NULL WHERE id = ?", (target, target == "queued", job_id),
                )
            if target == "queued":
                self.pool.submit(self._run, job_id)
            self.condition.notify_all()
            return self.get(job_id)

    def _checkpoint(self, job_id: int, progress: float) -> None:
        with self.condition:
            while not self.closed and self.get(job_id)["status"] == "paused":
                self.condition.wait()
            if self.closed or self.get(job_id)["status"] == "cancelled":
                raise Cancelled
            with connect(self.directory) as db:
                db.execute("UPDATE jobs SET progress = max(progress, ?) WHERE id = ?",
                           (min(1.0, max(0.0, progress)), job_id))

    def _run(self, job_id: int) -> None:
        with self.condition:
            if self.closed:
                return
            with connect(self.directory) as db:
                row = db.execute(
                    "UPDATE jobs SET status = 'running' WHERE id = ? AND status = 'queued' RETURNING *",
                    (job_id,),
                ).fetchone()
            if row is None:
                return
            self.active.add(job_id)

        def checkpoint(progress: float) -> None:
            self._checkpoint(job_id, progress)

        try:
            result = self.handlers[row["kind"]](json.loads(row["payload"]), checkpoint)
            checkpoint(1)
        except Cancelled:
            self._finish(job_id, "failed", error="interrupted")
        except Exception as exc:
            self._finish(job_id, "failed", error=f"{type(exc).__name__}: {exc}")
        else:
            self._finish(job_id, "done", result=result)

    def _finish(
        self, job_id: int, status: str, *, error: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> None:
        with self.condition:
            while not self.closed and status == "done" and self.get(job_id)["status"] == "paused":
                self.condition.wait()
            if self.closed and status == "done":
                status, error, result = "failed", "interrupted", None
            with connect(self.directory) as db:
                db.execute(
                    "UPDATE jobs SET status = ?, error = ?, result = ? WHERE id = ?"
                    " AND status != 'cancelled' AND NOT (status = 'paused' AND ?)",
                    (status, error, json.dumps(result) if result is not None else None, job_id, self.closed),
                )
            self.active.discard(job_id)
