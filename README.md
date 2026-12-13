# FrameAtlas

**FrameAtlas — Open-source visual intelligence and workflow automation for video analysis.**

Transform videos into searchable visual reference libraries. Extract, analyze, organize and explore frames with local AI. Reusable workflows are planned (see the roadmap).

Open-source, local-first visual reference studio for extracting, analyzing, organizing and searching video frames.

> **Status: early development (v0.1, MVP in progress).** Only the features listed under *Available now* exist. Everything else is on the [roadmap](ROADMAP.md).

## Available now
_Nothing released yet. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the current state._

## Planned (MVP)
Import local videos · read metadata (FFprobe) · extract frames (interval, scene, keyframes, manual, range, smart) · scene detection · duplicate detection · thumbnails and gallery · favorites · contact sheets · export · persistent library (SQLite).

Later: palettes, storyboards, moodboards, optional local AI (semantic search), transcription, AI context packs. AI is always optional: the core works without any model.

## Principles
Local-first (no uploads, no telemetry) · original videos are never modified · AI optional · works without a GPU · you decide what leaves your machine.

## Requirements
Python 3.13, Node 24, FFmpeg + FFprobe on `PATH`. Windows first; Linux and macOS later.

## Quick start (development)
```bash
cd backend
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
.venv/Scripts/python.exe -m pytest ../tests/backend
```
See [ARCHITECTURE.md](ARCHITECTURE.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Privacy and rights
FrameAtlas stores provenance (source video, timestamp) for each frame. You are responsible for only processing material you have the right to use; it does not bypass DRM or platform restrictions.

## License
MIT. See [LICENSE](LICENSE).
