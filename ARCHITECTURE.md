# Architecture (MVP)

Local web app: **FastAPI** backend (`backend/frameatlas`) + **React/TypeScript/Vite/Tailwind** frontend (`frontend`). Server binds to `127.0.0.1` only.

## Data home
`FRAMEATLAS_HOME` (env) or `~/FrameAtlas`. Never inside the repository.
```
<home>/library.sqlite   metadata (SQLite, WAL)
<home>/frames/<video_id>/<ts_ms>.<fmt>   extracted frames
<home>/thumbs/<video_id>/<ts_ms>.jpg     thumbnails (max side 320)
<home>/exports/  <home>/cache/  <home>/videos/ (only managed copies)
```
Originals are read-only: opened for reading, never written. Import mode: `reference` (default) or `copy`.

## Tables (migrations in `backend/frameatlas/db.py`, `PRAGMA user_version`)
- `videos(id, path, name, duration, width, height, fps, codec, size, bitrate, audio_tracks, mtime, imported_at, managed)`
- `scenes(id, video_id, idx, start, end)`
- `frames(id, video_id, scene_id, ts, path, thumb_path, width, height, format, sharpness, brightness, phash, quality, status, reason, duplicate_of, favorite, notes)`; `status` in `kept|discarded`. Discards are soft and reversible.

## Modules
`ffprobe` (metadata) · `extraction` (interval|scene|keyframes|range|smart|manual) · `scenes` (PySceneDetect) · `quality` (blur, black/white, exposure; minimalist drawings are not discarded for low detail) · `dedup` (exact hash + pHash, configurable threshold, keep sharpest/first/last) · `export` (images, contact sheet) · `jobs` (in-process queue with progress, cancel).

## API (JSON, header `X-Token`, token in `<home>/token.txt`)
`POST /api/videos/import` · `GET /api/videos` · `POST /api/videos/{id}/scenes` · `POST /api/videos/{id}/extract` · `GET /api/jobs/{id}` · `GET /api/videos/{id}/frames` · `PATCH /api/frames/{id}` · `GET /api/frames/{id}/image|thumb` · `POST /api/contact-sheet` · `POST /api/export`.
Paths are validated (must exist, be files, supported extension); no shell is ever invoked with user strings (argv lists only).

## Out of the MVP
AI models, vector search, transcription, desktop packaging (Tauri). They plug in behind the same `frames` table later.

---
# Workflow engine (design draft, phase C1)

## Principles
1. **Nodes are thin wrappers over existing services** (`importer`, `extraction`, `scenes`, `dedup`, `quality`, `export`, …). No logic is duplicated. A test per node asserts the node's output equals calling the service directly.
2. **Data between nodes are small typed descriptors**, not pixels: lists of ids that point to rows already in SQLite (`videos`, `scenes`, `frames`, collections) plus small values (palettes, reports). Heavy files stay on disk.
3. **One job system.** Each node execution is a job in the existing queue (`jobs.py`); a *run* is a parent record. No second scheduler.

## Node contract
`NodeSpec`: `id`, `name`, `category`, `description`, `version`, typed `inputs`/`outputs` (port types: `Videos`, `Scenes`, `Frames`, `Collection`, `Palettes`, `Report`, `Files`, `Json`), a pydantic `Params` model (validated, with defaults), and `run(ctx, inputs, params) -> outputs`. `ctx` gives progress reporting, cancellation, and the services; nodes never receive raw paths from a workflow file (see security).
Per-node execution state: `pending · ready · running · done · paused · cancelled · failed · awaiting_review · cached`, with progress, results and an error log.

## Graph and execution
Directed acyclic graph. Validation before any run: unknown node/port, incompatible port types, missing required inputs, cycles, invalid params. Execution: topological order, independent branches in parallel (bounded concurrency), branch/merge, conditions, batch (map over a list), partial run ("run up to node N"), cancel, retry, pause/resume (resume re-uses cached nodes). `Human Review` is a node that parks the run in `awaiting_review` until the user approves/edits/discards.

## Cache
Key = `sha256(node id, node version, canonical params, input content hashes, model id (AI nodes), schema version)`. Input hashes derive from the upstream cache keys and the frames' file/pHash hashes, so changing a parameter invalidates only that node and its descendants; unchanged upstream results are reused. Tables `workflow_runs`, `node_runs`, `node_cache`; UI and API for invalidate/clear; size-bounded and configurable.

## Traceability, history, estimates, reproducibility
- `workflow_runs` stores the full workflow snapshot (JSON), parameters, status, timings and an **environment record** (app version, Python, FFmpeg/FFprobe, library versions, node versions, AI model id + file hash, device used). `node_runs` stores per-node inputs (cache keys), outputs, logs and errors. Every produced frame/file keeps a **provenance link** (run → node → source video → timestamp).
- Runs are immutable history: browse, compare configurations, re-run with the same snapshot. Reproducibility is best-effort (GPU, drivers and codecs may differ) and the record says what could differ.
- **Estimation before running:** each `NodeSpec` exposes `estimate(ctx, inputs, params) -> {seconds, disk, ram, vram, items}` (cheap, no processing, based on metadata such as duration/fps/resolution). The engine aggregates it for the planned subgraph, shows it as an *estimate*, and can enforce user limits.
- **Partial execution:** plan = target nodes + their required ancestors; cached ancestors are skipped; unrelated branches are not touched.
- **Human review:** `awaiting_review` is persisted, survives restarts, and the decision (approve/edit/discard, who/when) is part of the run record.

## Workflow exchange format (JSON, versioned)
```json
{ "format": "frameatlas.workflow", "version": 1,
  "meta": {"name": "...", "description": "...", "created": "..."},
  "nodes": [{"id": "n1", "type": "extract.interval", "type_version": 1, "params": {}, "position": {"x": 0, "y": 0}}],
  "edges": [{"from": {"node": "n1", "port": "frames"}, "to": {"node": "n2", "port": "frames"}}],
  "requires": {"ai": false, "gpu": false} }
```
Declarative only: importing a workflow **never executes code**. Path-like parameters are stripped to placeholders on export; credentials and private paths are never written. Unknown node types or newer versions are reported, not guessed.

## Extensions
Built-in nodes register through a registry. Future third-party nodes (Python) are **trusted code the user installs explicitly**, never loaded from a workflow file. Documented contract: inputs/outputs, params validation, results, versioning, errors, compat, tests.

## Security and performance
Inherits the local-first rules: 127.0.0.1 + token, path validation, originals read-only, memory limits and bounded concurrency, safe writes, no telemetry, AI optional, CPU first with optional GPU.
