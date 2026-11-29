"""python -m app.api [--port 8000] [--reload]"""

import argparse

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.api")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    a = p.parse_args()
    uvicorn.run("app.api.main:app", host=a.host, port=a.port, reload=a.reload)


if __name__ == "__main__":
    main()
