from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from frameatlas.config import home, token


def test_directory_layout_and_token(data_home: Path) -> None:
    assert home() == data_home
    assert {path.name for path in data_home.iterdir()} == {"frames", "thumbs", "exports", "cache", "videos"}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(token) for _ in range(8)]
        values = [future.result() for future in futures]
    assert len(set(values)) == 1
    assert len(values[0]) == 43
    assert (data_home / "token.txt").read_text(encoding="ascii").strip() == values[0]

