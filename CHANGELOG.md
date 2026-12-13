# Changelog
Format: Keep a Changelog, SemVer.
## [Unreleased]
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
