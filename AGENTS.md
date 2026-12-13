# AGENTS.md — guide for any coding agent
Project: FrameAtlas (see README, ARCHITECTURE). Independent of any other project: never touch files outside this repo.
- Python 3.13 in `backend/.venv`; run tests: `cd backend && .venv/Scripts/python.exe -m pytest ../tests/backend`.
- Strict typing (type hints everywhere, `from __future__ import annotations`), pytest for every module, small functions.
- Never modify original videos. Never commit videos, frames, databases, tokens or personal paths. Test media must be synthetic (generate with FFmpeg `testsrc`/`lavfi`).
- No shell with user strings; argv lists only. Validate paths. Bind to 127.0.0.1.
- Keep docs updated: PROJECT_STATUS.md, CHANGELOG.md, DECISIONS.md. Do not run `git commit`; the supervisor commits.
- No network in the sandbox: do not try to install packages.
