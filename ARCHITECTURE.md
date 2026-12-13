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
