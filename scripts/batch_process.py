"""Process every video in the library (scenes -> smart extraction -> duplicates) in parallel lanes.

Usage:  python scripts/batch_process.py [--workers 3] [--url http://127.0.0.1:8090]
The server must be running. Raise its job pool to match: set FRAMEATLAS_JOB_WORKERS (default 2, max 32).
Videos with a complete extraction are skipped, so it is safe to re-run after an interruption.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=2, help="videos processed at the same time")
    parser.add_argument("--url", default="http://127.0.0.1:8090")
    args = parser.parse_args()
    home = Path(os.environ.get("FRAMEATLAS_HOME") or Path.home() / "FrameAtlas")
    token = (home / "token.txt").read_text(encoding="ascii").strip()

    def call(method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(args.url + path, data, {"X-Token": token, "Content-Type": "application/json"}, method=method)
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)

    def run(path: str, body: dict[str, Any]) -> dict[str, Any]:
        job = call("POST", path, body)["job_id"]
        while (state := call("GET", f"/api/jobs/{job}"))["status"] not in ("done", "failed", "cancelled"):
            time.sleep(3)
        return state

    def process(video: dict[str, Any]) -> str:
        detail = call("GET", f"/api/videos/{video['id']}")
        scenes = len(call("GET", f"/api/videos/{video['id']}/scenes"))
        if scenes and detail["kept"] + detail["discarded"] >= scenes:  # fewer frames than scenes = interrupted run, redo
            return f"skip   {video['name'][:60]}"
        started = time.time()
        for path, body in (
            (f"/api/videos/{video['id']}/scenes", {"mode": "content"}),
            (f"/api/videos/{video['id']}/extract", {"method": "smart"}),
            (f"/api/videos/{video['id']}/dedup", {"method": "perceptual", "threshold": 6, "keep": "sharpest"}),
        ):
            state = run(path, body)
            if state["status"] != "done":
                return f"FAILED {video['name'][:60]}: {path.rsplit('/', 1)[-1]} {state.get('error')}"
        detail = call("GET", f"/api/videos/{video['id']}")
        return f"ok     {video['name'][:60]} {time.time() - started:.0f}s kept={detail['kept']} discarded={detail['discarded']}"

    videos = sorted(call("GET", "/api/videos"), key=lambda v: v["duration"])
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for line in pool.map(process, videos):
            print(line, flush=True)


if __name__ == "__main__":
    main()
