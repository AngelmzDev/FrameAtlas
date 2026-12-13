from __future__ import annotations

from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any

from frameatlas import db
from frameatlas.config import home
from frameatlas.jobs import Checkpoint, JobQueue


def wait_state(queue: JobQueue, job_id: int, state: str) -> dict[str, Any]:
    deadline = monotonic() + 5
    while monotonic() < deadline:
        job = queue.get(job_id)
        if job["status"] == state:
            return job
        sleep(0.01)
    raise AssertionError(queue.get(job_id))


def test_progress_pause_resume_and_cancel() -> None:
    ready, proceed, checking, advanced, finish = (Event() for _ in range(5))

    def work(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int]:
        checkpoint(0.25)
        ready.set()
        assert proceed.wait(5)
        checking.set()
        checkpoint(0.5)
        advanced.set()
        assert finish.wait(5)
        checkpoint(0.75)
        return {"count": 1}

    queue = JobQueue(home(), {"work": work}, workers=1)
    try:
        job_id = queue.submit("work", {})
        assert ready.wait(5)
        assert queue.get(job_id)["progress"] == 0.25
        queued = queue.submit("work", {})
        assert queue.get(queued)["status"] == "queued"
        assert queue.change(job_id, "pause")["status"] == "paused"
        proceed.set()
        assert checking.wait(5)
        assert not advanced.wait(0.1)
        assert queue.change(job_id, "resume")["status"] == "running"
        assert advanced.wait(5)
        assert queue.get(job_id)["progress"] == 0.5
        assert queue.change(job_id, "cancel")["status"] == "cancelled"
        assert queue.change(queued, "cancel")["status"] == "cancelled"
    finally:
        finish.set()
        proceed.set()
        queue.close()
    assert queue.get(job_id)["status"] == "cancelled"
    assert queue.get(job_id)["progress"] == 0.5


def test_retry_and_recover_running(data_home: Path) -> None:
    attempts = 0

    def work(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int]:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ValueError("synthetic error")
        checkpoint(0.5)
        return {"count": 2}

    directory = home()
    queue = JobQueue(directory, {"work": work})
    try:
        job_id = queue.submit("work", {})
        assert "synthetic error" in wait_state(queue, job_id, "failed")["error"]
        queue.change(job_id, "retry")
        result = wait_state(queue, job_id, "done")
        assert result["progress"] == 1 and result["result"] == {"count": 2}
    finally:
        queue.close()
    with db.connect(data_home) as connection:
        connection.execute("UPDATE jobs SET status = 'running', progress = 0.4 WHERE id = ?", (job_id,))
    restarted = JobQueue(directory, {"work": work})
    try:
        recovered = restarted.get(job_id)
        assert recovered["status"] == "failed" and recovered["error"] == "interrupted"
        assert recovered["progress"] == 0.4
        restarted.change(job_id, "retry")
        assert wait_state(restarted, job_id, "done")["result"] == {"count": 2}
    finally:
        restarted.close()

def test_worker_limit() -> None:
    finish = Event()
    started = [Event(), Event(), Event()]

    def work(payload: dict[str, Any], checkpoint: Checkpoint) -> dict[str, int]:
        started[payload["index"]].set()
        checkpoint(0.5)
        assert finish.wait(5)
        return {}

    queue = JobQueue(home(), {"work": work}, workers=2)
    try:
        job_ids = [queue.submit("work", {"index": index}) for index in range(3)]
        assert started[0].wait(5) and started[1].wait(5)
        assert queue.get(job_ids[2])["status"] == "queued"
        finish.set()
        for job_id in job_ids:
            assert wait_state(queue, job_id, "done")["progress"] == 1
    finally:
        finish.set()
        queue.close()

