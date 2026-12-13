from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from frameatlas.app import app
from frameatlas.config import token
from test_app import wait_job


def test_frontend_static_fallback_and_api_boundary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist = tmp_path / "dist"
    monkeypatch.setattr("frameatlas.app.FRONTEND_DIST", dist)
    with TestClient(app) as client:
        unavailable = client.get("/")
        assert unavailable.status_code == 404
        assert "npm run build" in unavailable.json()["detail"]
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>FrameAtlas</html>", encoding="utf-8")
        (dist / "assets" / "bundle.js").write_text("export {};", encoding="utf-8")
        for path in ("/", "/video/1", "/nested/review"):
            page = client.get(path)
            assert page.status_code == 200 and page.text == "<html>FrameAtlas</html>"
            assert page.headers["referrer-policy"] == "no-referrer"
        assert client.get("/assets/bundle.js").text == "export {};"
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/api/unknown").status_code == 401
        assert client.get("/api/unknown", headers={"X-Token": token()}).status_code == 404
        assert client.get("/docs").status_code == 401


def test_review_details_filters_and_previews(video_file: Path) -> None:
    with TestClient(app) as client:
        client.headers["X-Token"] = token()
        video_id = client.post("/api/videos/import", json={"path": str(video_file)}).json()[0]["id"]
        base = f"/api/videos/{video_id}"
        assert client.get(base + "/thumb").headers["content-type"] == "image/jpeg"
        assert client.get(base).json()["kept"] == 0
        assert client.get("/api/videos/999").status_code == 404
        assert client.get("/api/frames/999").status_code == 404
        assert client.get("/api/scenes/999/thumb").status_code == 404
        detected = client.post(base + "/scenes", json={"mode": "content"}).json()["job_id"]
        assert wait_job(client, detected)["status"] == "done"
        scene_id = client.get(base + "/scenes").json()[0]["id"]
        assert client.get(f"/api/scenes/{scene_id}/thumb").headers["content-type"] == "image/jpeg"
        extracted = client.post(base + "/extract", json={"method": "interval", "interval": 2}).json()["job_id"]
        assert wait_job(client, extracted)["status"] == "done"
        jobs = client.get("/api/jobs", params={"video_id": video_id}).json()
        assert [job["kind"] for job in jobs] == ["extract", "scenes"]
        assert jobs[0]["options"]["method"] == "interval" and jobs[0]["seconds"] >= 0
        first = client.get(base + "/frames", params={"limit": 1, "offset": 1, "scene_id": scene_id}).json()
        assert first["total"] == 3 and len(first["items"]) == 1
        frame_url = f"/api/frames/{first['items'][0]['id']}"
        changed = client.patch(frame_url, json={"status": "discarded", "favorite": True}).json()
        assert client.get(frame_url).json() == changed
        assert changed["reason"]
        counts = client.get(base).json()
        assert (counts["kept"], counts["discarded"], counts["favorites"]) == (2, 1, 1)
        assert counts["discard_reasons"] == {changed["reason"]: 1}
        assert counts["thumbnail_id"] and counts["scene_thumbnails"][str(scene_id)]
        query = {"scene_id": scene_id, "status": "discarded", "favorite": True, "limit": 1}
        assert client.get(base + "/frames", params=query).json() == {"items": [changed], "total": 1}
        assert client.get(base + "/frames", params={**query, "offset": 1}).json() == {"items": [], "total": 1}
        assert client.get(base + "/frames", params={**query, "favorite": False}).json()["total"] == 0
        assert client.get(base + "/frames", params={"limit": 0}).status_code == 422
        assert client.get(base + "/frames", params={"offset": -1}).status_code == 422
        client.headers.clear()
        for path in (base, base + "/thumb", frame_url, f"/api/scenes/{scene_id}/thumb"):
            assert client.get(path).status_code == 401
