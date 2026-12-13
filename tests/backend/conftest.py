from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def data_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "data"
    monkeypatch.setenv("FRAMEATLAS_HOME", str(directory))
    return directory


@pytest.fixture(scope="session")
def synthetic_source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    source = tmp_path_factory.mktemp("synthetic") / "source.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
            "testsrc=duration=6:size=320x240:rate=25", "-c:v", "mpeg4",
            "-g", "25", "-pix_fmt", "yuv420p", str(source),
        ],
        check=True, capture_output=True, timeout=30,
    )
    return source


@pytest.fixture
def make_video(tmp_path: Path, synthetic_source: Path) -> Callable[[str], Path]:
    def make(name: str) -> Path:
        destination = tmp_path / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copyfile(synthetic_source, destination))

    return make


@pytest.fixture
def video_file(make_video: Callable[[str], Path]) -> Path:
    return make_video("original.mp4")

