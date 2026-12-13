<p align="center"><a href="README.es.md"><b>🇪🇸 Leer en español → README.es.md</b></a> &nbsp;·&nbsp; 🇬🇧 English (you are here)</p>

<p align="center"><img src="assets/banner_en.png" alt="FrameAtlas — analyze videos, extract and organize visual references" width="100%"></p>

# FrameAtlas

**Open-source visual intelligence and workflow automation for video analysis.**

> [!TIP]
> **🤖 Let AI install it for you**
> Copy this prompt into **Claude Code**, **Codex CLI** or any coding agent that can run terminal commands. It clones the repository, installs everything, runs the tests and starts FrameAtlas.
>
> ````text
> Install FrameAtlas for me on this computer and check that it works.
>
> Repository: https://github.com/AngelmzDev/FrameAtlas
>
> Rules:
> - Work only inside a new folder named FrameAtlas (in my projects or home folder).
> - Do not modify, move or delete any video of mine. Do not upload anything anywhere.
> - Do not use administrator rights. Ask me before installing system software (Git, uv, Python, FFmpeg).
>
> Steps (Windows, PowerShell):
> 1. Check that git, ffmpeg and ffprobe work (ffmpeg -version, ffprobe -version). If FFmpeg is missing, tell me how to install it (for example with winget, or from https://ffmpeg.org/download.html) and ask before doing it.
> 2. git clone https://github.com/AngelmzDev/FrameAtlas.git, then cd FrameAtlas.
> 3. Install uv if it is missing (ask first). Then run:
>    uv venv --python 3.13 backend\.venv
>    uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt
> 4. Run the tests: backend\.venv\Scripts\python -m pytest
>    All tests should pass. If any fail, show me the error and stop.
> 5. With the frontend dependencies available, run `npm run build` in `frontend/`, then return to the repository root. Start the server: backend\.venv\Scripts\python backend\serve.py
>    Check that http://127.0.0.1:8090/api/health answers {"status":"ok"}.
> 6. Read the "Use it" section of README.md. Ask me for the path of one of my videos, import it with mode "reference" (so the original is not copied or changed), detect its scenes and show me the frames it extracted.
>
> At the end, tell me what you did, what worked, what failed, and how to start FrameAtlas again next time.
> ````
>
> It asks before installing system software, never touches your videos and never uploads anything.

Import videos, detect their scenes, extract the best frames, remove duplicates and keep a searchable library of visual references — all locally, with your files never leaving your machine. Built for illustrators, designers, animators, editors and researchers who study how visual stories are made.

> **Status: early development (v0.1).** The processing engine, local API and Spanish web interface are available.

## Contents
[What it does](#what-it-does-today) · [Roadmap](#what-is-coming) · [Download & install](#download--install-windows) · [Use it](#use-it) · [How it works](#how-it-works) · [Privacy & rights](#privacy-and-rights) · [Documentation](#documentation) · [Contributing](#contributing)

## What it does today
| Feature | State |
|---|---|
| Import videos by reference or by copy (MP4, MKV, MOV, AVI, WEBM, M4V), FFprobe metadata | ✅ |
| Frame extraction: every *N* seconds, time range, single instant, keyframes | ✅ |
| **Scene detection** (content, adaptive, fades) with manual split / merge / edit | ✅ |
| **Smart extraction**: sharp, varied frames, away from transitions; one frame per scene | ✅ |
| **Duplicate removal**: exact and perceptual; reversible, every discard keeps its reason | ✅ |
| Quality scoring (blur, black/white, exposure) that does **not** discard minimalist drawings for having few details | ✅ |
| Contact sheets (PNG, JPEG, PDF) and image export | ✅ |
| Background job queue: progress, pause, cancel, retry, recovery after a restart | ✅ |
| Local API protected by a token; originals are read-only | ✅ |
| Spanish web interface for library, jobs, virtualized frame review, comparison and evaluation reports | ✅ |
| 43 backend tests and 7 frontend tests | ✅ |

## What is coming
Color palettes, storyboards, moodboards → optional local AI (semantic search, classification) → AI reference packs → reusable **workflows** with a node editor → transcription and motion analysis. See [ROADMAP.md](ROADMAP.md). Nothing in this list is available yet.

## Download & install (Windows)
```powershell
git clone https://github.com/AngelmzDev/FrameAtlas.git
cd FrameAtlas

# create the environment with uv (downloads the right Python 3.13 for you) ...
uv venv --python 3.13 backend\.venv
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements.txt
# ... or with a Python 3.13 you already have:
#   py -3.13 -m venv backend\.venv ; backend\.venv\Scripts\python -m pip install -r backend\requirements.txt

# build the web interface once the frontend dependencies are available
npm --prefix frontend run build

# start the local server and open the URL printed in the terminal
backend\.venv\Scripts\python backend\serve.py
```
Install [FFmpeg](https://ffmpeg.org/download.html) first and make sure `ffmpeg -version` and `ffprobe -version` work in a terminal. Your data (library, frames, thumbnails, exports) goes to `%USERPROFILE%\FrameAtlas` — change it with the `FRAMEATLAS_HOME` environment variable. Your original videos are **never modified**.

## Use it
Open the URL printed by the server. The browser stores your token and removes it
from the address bar. In **Biblioteca**, enter a video or folder path per line and
choose **Referencia** or **Copia**. Open a video to detect scenes, extract frames,
find duplicates, or review the results. **Informe de evaluación** shows counts,
discard reasons and job timings, and exports JSON, Markdown and comparison
contact sheets. Images and contact sheets are saved under `<home>/exports/`.

To drive the local API directly, open a second PowerShell window:
```powershell
$api = "http://127.0.0.1:8090"
$h   = @{ "X-Token" = (Get-Content "$env:USERPROFILE\FrameAtlas\token.txt").Trim() }
function Call($m, $p, $b) { Invoke-RestMethod -Method $m -Uri "$api$p" -Headers $h -ContentType "application/json" -Body $b }

# 1. import a video (reference = keep it where it is; copy = copy into the library)
Call Post /api/videos/import '{"path":"C:\\videos\\demo.mp4","mode":"reference"}'

# 2. detect scenes, then pick one representative frame per scene (video id 1)
Call Post /api/videos/1/scenes '{"mode":"content"}'          # returns a job_id
Call Get  /api/jobs/1                                        # progress, result, errors
Call Post /api/videos/1/extract '{"method":"scene","format":"png"}'

# 3. or let FrameAtlas choose varied, sharp, non-transition frames
Call Post /api/videos/1/extract '{"method":"smart"}'

# 4. group near-duplicates (nothing is deleted: discarded frames can be restored)
Call Post /api/videos/1/dedup '{"method":"perceptual","threshold":6,"keep":"sharpest"}'

# 5. review, then export a contact sheet or the images
Call Get  /api/videos/1/frames
Call Post /api/contact-sheet '{"video_id":1,"columns":6,"format":"png","timestamps":true}'
Call Post /api/export '{"video_id":1,"format":"png"}'
```
Other extraction methods: `interval` (every *N* seconds), `range`, `keyframes`, `manual`. Every discarded frame keeps its **reason** and can be recovered with `PATCH /api/frames/{id}` (`{"status":"kept"}`). Interactive API docs: `http://127.0.0.1:8090/docs`.

### Process a whole collection

With many videos, run the batch helper. It processes several videos at once (scenes, smart extraction, duplicates) and skips videos whose extraction is complete (one frame or more per scene):
```powershell
$env:FRAMEATLAS_JOB_WORKERS = "4"                       # job pool of the server (default 2, max 32); set before starting the server
backend\.venv\Scripts\python backend\serve.py          # start the server in one window
backend\.venv\Scripts\python scripts\batch_process.py --workers 4   # run in another
```
Rough speed on a 12-core PC: about 0.5 s of processing per second of 1080p video per lane. More lanes help until the CPU is full.

## How it works
```
 video ──► FFprobe ──► scenes (PySceneDetect) ──► frames (OpenCV) ──► quality + pHash ──► SQLite library
                                                                  └─► duplicates (reversible) ──► contact sheets / export
```
FastAPI + SQLite (no external services), FFmpeg/FFprobe, OpenCV, PySceneDetect, ImageHash, Pillow. FastAPI serves the React interface and its API on the same local port. Details in [ARCHITECTURE.md](ARCHITECTURE.md).

## Privacy and rights
Local-first: no uploads, no telemetry, no account. AI is optional and will never be required. FrameAtlas records the source video and timestamp of every frame so you can always trace where a reference came from. You are responsible for only processing material you have the right to use; study techniques and styles, do not reproduce other people's work. It does not bypass DRM or platform restrictions.

## Documentation
[ARCHITECTURE.md](ARCHITECTURE.md) · [ROADMAP.md](ROADMAP.md) · [PROJECT_STATUS.md](PROJECT_STATUS.md) · [TESTING.md](TESTING.md) · [DECISIONS.md](DECISIONS.md) · [CHANGELOG.md](CHANGELOG.md) · [SECURITY.md](SECURITY.md) · [AGENTS.md](AGENTS.md)

## Contributing
Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Run the tests first: `backend\.venv\Scripts\python -m pytest`.

## License
[MIT](LICENSE)
