from __future__ import annotations

from pathlib import Path
from time import monotonic, sleep
from typing import Any

from fastapi.testclient import TestClient

from frameatlas.app import app
from frameatlas.config import token


def wait_job(client: TestClient, job_id: int) -> dict[str, Any]:
    deadline = monotonic() + 15
    while monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        sleep(0.02)
    raise AssertionError(f"Job {job_id} did not finish")


def test_api_token() -> None:
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.post("/api/health").status_code == 401
        assert client.get("/api/videos").status_code == 401
        assert client.get("/api/videos", headers={"X-Token": "invalid"}).status_code == 401
        response = client.get("/api/videos", headers={"X-Token": token()})
        assert response.status_code == 200
        assert response.json() == []


def test_api_import_extract_patch_and_download(video_file: Path) -> None:
    with TestClient(app, headers={"X-Token": token()}) as client:
        response = client.post("/api/videos/import", json={"paths": [str(video_file)]})
        assert response.status_code == 200
        video_id = response.json()[0]["id"]
        assert client.get("/api/videos").json() == response.json()
        assert client.post("/api/videos/import", json={"path": str(video_file.with_suffix(".txt"))}).status_code == 400
        response = client.post(f"/api/videos/{video_id}/extract", json={"method": "manual", "timestamp": 2})
        assert response.status_code == 202
        job = wait_job(client, response.json()["job_id"])
        assert job["status"] == "done", job
        assert job["result"] == {"count": 1}

        frames_url = f"/api/videos/{video_id}/frames"
        frame = client.get(frames_url, params={"status": "kept"}).json()[0]
        frame_url = f"/api/frames/{frame['id']}"
        patch = {"favorite": True, "notes": "Synthetic frame", "status": "discarded"}
        patched = client.patch(frame_url, json=patch)
        assert patched.status_code == 200
        assert all(patched.json()[key] == value for key, value in patch.items())
        assert client.get(frames_url, params={"status": "kept"}).json() == []
        assert client.get(frames_url, params={"status": "discarded"}).json() == [patched.json()]
        assert client.get(f"{frame_url}/image").headers["content-type"] == "image/png"
        assert client.get(f"{frame_url}/thumb").headers["content-type"] == "image/jpeg"
        assert client.patch(frame_url, json={"status": "kept"}).json()["status"] == "kept"
        assert client.get("/api/frames/999/image").status_code == 404
        assert client.get("/api/videos/999/frames").status_code == 404

def test_task_b_api(video_file: Path) -> None:
    with TestClient(app) as client:
        for path in ("/api/jobs", "/api/videos/1/scenes"):
            assert client.get(path).status_code == 401
        for path in ("/api/export", "/api/contact-sheet", "/api/videos/1/dedup", "/api/jobs/1/retry"):
            assert client.post(path, json={}).status_code == 401
        client.headers["X-Token"] = token()
        video_id = client.post("/api/videos/import", json={"path": str(video_file)}).json()[0]["id"]
        base = f"/api/videos/{video_id}"
        response = client.post(base + "/scenes", json={"mode": "content"})
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        job = wait_job(client, job_id)
        assert job["status"] == "done", job
        assert job in client.get("/api/jobs").json()
        rows = client.get(base + "/scenes").json()
        scene = rows[0]
        scene_url = f"/api/scenes/{scene['id']}"
        midpoint = (scene["start"] + scene["end"]) / 2
        split = client.post(scene_url + "/split", json={"timestamp": midpoint})
        assert split.status_code == 200 and len(split.json()) == len(rows) + 1
        merge = client.post("/api/scenes/merge", json={"scene_ids": [scene["id"], split.json()[1]["id"]]})
        assert merge.status_code == 200 and len(merge.json()) == len(rows)
        assert client.patch(scene_url, json={"end": scene["end"]}).status_code == 200
        response = client.post(base + "/extract", json={"method": "scene"})
        assert wait_job(client, response.json()["job_id"])["status"] == "done"
        for path in ("/api/export", "/api/contact-sheet"):
            assert client.post(path, json={"video_id": video_id, "name": "../escape"}).status_code == 422
            assert client.post(path, json={"video_id": video_id}).status_code == 200
        response = client.post(base + "/dedup", json={"method": "similarity", "threshold": 0, "keep": "manual"})
        assert wait_job(client, response.json()["job_id"])["status"] == "done"
        assert client.post(f"/api/jobs/{job_id}/retry").status_code == 409
        invalid = client.post(base + "/extract", json={"method": "manual", "timestamp": 1000}).json()["job_id"]
        failed = wait_job(client, invalid)
        assert failed["status"] == "failed" and "timestamp" in failed["error"]
        assert client.post(f"/api/jobs/{invalid}/retry").status_code == 200
        assert wait_job(client, invalid)["status"] == "failed"
        assert client.delete(scene_url).status_code == 200

