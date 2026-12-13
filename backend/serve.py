from __future__ import annotations

import uvicorn

from frameatlas.config import token


def main() -> None:
    print(f"http://127.0.0.1:8090/?token={token()}", flush=True)
    uvicorn.run("frameatlas.app:app", host="127.0.0.1", port=8090, access_log=False)


if __name__ == "__main__":
    main()

