from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from frameatlas.app import app
from frameatlas.config import token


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
        assert client.post(f"/api/videos/{video_id}/extract", json={"method": "manual", "timestamp": 2}).json() == {"count": 1}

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

