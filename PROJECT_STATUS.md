# Project status
Updated 2026-12-13.

Phase 0 is complete. Phase 1 (MVP) is in progress. Backend tasks A and B and the Spanish web interface for milestone 1 are implemented.
Build the interface with `npm --prefix frontend run build`, then run
`backend/.venv/Scripts/python.exe backend/serve.py` from the repository root.
Open the URL printed at startup. API clients use the token in `<home>/token.txt`
as the `X-Token` header. `GET /api/health` is public.

- The interface covers library import, scene editing, queued processing, frame review
  and comparison, image export, and evaluation reports with contact sheets.
- Video detail includes frame counts and discard reasons. Frame list requests with
  pagination or the scene or favorite filters return `{items, total}`. Requests
  using only the optional `status` filter continue to return an array.
- Evaluation reports use completed extraction jobs for counts by method and report
  processing times when recorded. Interrupted or cancelled extraction can leave frames
  outside those per-method counts. Current frame counts come directly from the library.
- The HTTP flow was verified with four synthetic shots, from import through two
  contact sheets. Browser appearance and evaluation on a real collection remain unverified.

- Import accepts `path` or `paths`, with optional `mode` (`reference` by default).
  Directories are scanned recursively. The first import of a path determines its mode.
- Scene detection accepts `mode` (`content`, `adaptive`, or `threshold`), a detector-specific
  `threshold`, and `min_duration` in seconds. Detected scenes cover the video end to end.
  Editing a boundary moves its neighbor's boundary, and deleting a scene extends a neighbor
  when one exists. Split takes `timestamp`, and merge takes two adjacent `scene_ids`.
- Extraction accepts `method`, `format` (defaults to `png`), and method-specific settings
  `interval`, `start`, `end`, `timestamp`, or `per_scene`. Times are in seconds, the minimum
  interval is 0.001 seconds, and range end is exclusive. Scene-based methods detect scenes
  on demand and save the scene ID, selection score, and selection reason.
- Smart extraction uses sequential decoding, caches neighbor signatures per scene,
  and evaluates quality at full resolution. A second sequential reader retrieves
  the winners for export. On “Cuando llueve” (147.6 s, 64 existing scenes), the PNG
  extraction benchmark went from 676.2 s to 37.2 s (18.2×), with 64 of 64 timestamps
  and scores identical. Both runs imported the source by reference into temporary
  libraries and timed extraction with scene detection excluded. The baseline
  briefly overlapped other verification runs. The final optimized run ran separately.
- Detection, extraction, and deduplication return HTTP 202 and a `job_id`.
  Poll `GET /api/jobs/{id}` for status, progress, result, and error. The extraction result
  contains `count`, the number of newly saved frames. Set `FRAMEATLAS_JOB_WORKERS` to configure
  the worker count (default 2). Pause and cancellation take effect at checkpoints, and a retry
  starts the job again. Files saved before cancellation remain available.
- Deduplication supports exact comparison, pHash, dHash, and histogram plus structural
  similarity. Hash thresholds measure Hamming distance in bits. Similarity thresholds span
  0 through 1, with 1 requiring identical signatures. Manual mode returns groups for review
  and accepts one keeper per group in `manual_ids`. PATCH a discarded frame to `status: kept` to restore it.
- Export and contact sheets accept exactly one of `video_id`, `scene_id`, or
  `frame_ids` and return a path under `<home>/exports/`. Video and scene exports select kept
  frames. Explicit IDs can include discarded frames. Contact sheets support PNG, JPEG, and PDF.
- Schema version 2 preserves existing videos, scenes, and frames. Jobs found running
  at startup become failed with the error `interrupted`.
