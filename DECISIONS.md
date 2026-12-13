# Decisions
- 2026-12-13: MIT license (FastAPI MIT, OpenCV Apache-2.0, PySceneDetect BSD-3, ImageHash BSD-2, Pillow HPND: compatible).
- Web app first (no Tauri yet); SQLite via stdlib sqlite3 (no ORM); in-process job queue; no AI/FAISS in the MVP.
- Python 3.13 venv (3.14 lacks reliable wheels for the CV stack).

## 2026-12-13 — Local web interface
- Serve the Vite build from FastAPI. The browser exchanges the launcher query
  parameter for an `X-Token` header on API and image requests.
- Preserve the original frame-list response for existing callers. The gallery
  requests a paginated response with a total.
- Count new frames by extraction method from completed job results. Store elapsed
  processing time in the job result and expose it separately in the API.

## 2026-12-13 — Workflow engine
- Nodes wrap existing services; node data are id descriptors, not pixels; node runs reuse the existing job queue; content-addressed cache; declarative, versioned workflow JSON that never executes code. Implementation starts after core phase B is reviewed.

- 2026-12-13: Approved by the user: workflow engine requirements (traceability, run history, resource estimates, partial branches, human review, version/dependency records). Priority: extensible, stable, efficient architecture over feature count.
