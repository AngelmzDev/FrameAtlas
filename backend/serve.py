from __future__ import annotations

import uvicorn

from frameatlas.config import token


def main() -> None:
    token()
    uvicorn.run("frameatlas.app:app", host="127.0.0.1", port=8090)


if __name__ == "__main__":
    main()

