# Project status
Updated 2026-12-13.

Phase 0 is complete. Phase 1 (MVP) is in progress. Backend task A is complete.
Run `backend/.venv/Scripts/python.exe backend/serve.py` from the repository root
to start the API at `127.0.0.1:8090`. Use the token in `<home>/token.txt` as
the `X-Token` header. `GET /api/health` is public.

- Import accepts `path` or `paths`, with optional `mode` (`reference` by default).
  Directories are scanned recursively. The first import of a path determines its mode.
- Extraction accepts `method`, `format` (defaults to `png`), and method-specific settings
  `interval`, `start`, `end`, or `timestamp`. Times are in seconds. The minimum
  interval is 0.001 seconds, and range end is exclusive. The synchronous result
  contains `count`, the number of newly saved frames.
- The backend suite passed 19 tests with synthetic FFmpeg video, including media
  preservation, all four extraction methods, cancellation, quality, and API authorization.

Task B still includes scene detection, frame deduplication, and the job queue.
