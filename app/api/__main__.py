"""python -m app.api [--port 8000] [--reload] [--demo]

--demo: LLM·검색 없이 화면 확인용 가짜 응답 (크레딧 0). 계산은 실제 계산기.
"""

import argparse
import os

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.api")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    p.add_argument("--demo", action="store_true")
    a = p.parse_args()
    if a.demo:
        os.environ["WORKBUDDY_DEMO"] = "1"
    uvicorn.run("app.api.main:app", host=a.host, port=a.port, reload=a.reload)


if __name__ == "__main__":
    main()
