# Changelog
Format: Keep a Changelog, SemVer.
## [Unreleased]
- Accelerated smart extraction by reading candidates and their neighbors in frame
  order, reusing signatures, and retrieving only the selected frames in a second
  pass for export. On “Cuando llueve” (64 scenes), extraction went from 676.2 s to
  37.2 s (18.2×), with all 64 timestamps and scores identical.
- Added the Spanish web interface for import, scene and job controls, virtualized
  frame review, side-by-side comparison, export, and evaluation reports.
- FastAPI serves the built interface and prints a local URL with the session token.
- Added video and frame detail, paginated gallery filters, protected previews, and
  recorded processing times for completed jobs.
- Project scaffold.
- Added the local SQLite library, FFprobe metadata, and recursive reference or copy import.
- Added interval, range, keyframe, and manual extraction with full-resolution images,
  JPEG thumbnails, perceptual hashes, and edge-aware quality scoring.
- Added the token-protected FastAPI endpoints for import, extraction, and frame management,
  plus the local Uvicorn launcher and synthetic-media backend tests.
- Added content, adaptive, and fade scene detection, representative timestamps, and scene
  splitting, merging, deletion, and boundary edits.
- Added scene and smart frame extraction with saved selection scores and reasons.
- Added reversible exact, perceptual, and structural duplicate detection with keeper selection.
- Added frame exports and configurable contact sheets under the FrameAtlas data directory.
- Changed detection, extraction, and deduplication to return asynchronous job IDs. Jobs support
  pause, resume, cancellation, retry, and interrupted-run reporting. SQLite schema version 2
  preserves version 1 records.
