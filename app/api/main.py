"""WorkBuddy API (FastAPI). 서버는 대화도 계산 입력값도 저장하지 않는다.

    POST /api/chat   {"message": "...", "slots": {...}?, "route": "CALC"?}  → 답변 / 선택지 / 확인 화면 / 범위 밖
    POST /api/calc   {"slots": {...}, "form": {...}}                        → 확인된 값으로 계산
    POST /api/auth   {"code": "..."}                                        → 접속 코드 확인 (ACCESS_CODE가 있을 때)
    GET  /api/health                                                        → {"ok", "access_required"}

배포(버셀)에서는 접속 코드와 IP별 요청 수 제한을 켠다 (app/api/guard.py, docs/deploy.md).

- slots: 계산 입력값. 브라우저가 sessionStorage에 들고 요청마다 보낸다. 서버는 받은 값을 다시 검사하고 돌려줄 뿐 저장하지 않는다
- route: 선택지에서 사용자가 고른 경로 (라우터를 건너뜀)
- 사용자 메시지와 값은 로그에 남기지 않는다 (오류 로그에도 넣지 않음)

실행: python -m app.api [--reload] [--demo]   (--demo: LLM 없이 화면 확인용 가짜 응답)
"""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.api.guard import RateLimiter, check_code, guard
from app.api.serialize import reply_json

log = logging.getLogger("workbuddy.api")
MAX_MESSAGE = 1000                     # 글자 수 상한 (너무 긴 입력은 되묻기 전에 막음)
WEB_DIR = Path(__file__).resolve().parents[2] / "web"


class Turn(BaseModel):
    role: Literal["user", "bot"]
    text: str = Field(max_length=2000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE)
    slots: dict[str, Any] | None = Field(None, description="이전 응답의 slots를 그대로. 처음엔 보내지 않음")
    route: Literal["CALC", "LABOR_QA", "FINANCE_QA"] | None = Field(
        None, description="선택지(choices)에서 사용자가 고른 경로. 처음 질문에는 보내지 않음")
    history: list[Turn] | None = Field(None, max_length=12,
                                       description="최근 대화 (브라우저 보관). 후속 질문을 독립 질문으로 바꾸는 데만 씀")


class CalcIn(BaseModel):
    slots: dict[str, Any] | None = None
    form: dict[str, Any]


class AuthIn(BaseModel):
    code: str = Field(max_length=200)


def default_pipeline():
    from app.answer.__main__ import _retriever
    from app.answer.pipeline import Pipeline
    from app.deploy.bundle import ensure_data

    ensure_data()                      # 배포: 비공개 Dataset에서 검색 데이터 받기 (로컬은 건너뜀)
    return Pipeline(_retriever())


def create_app(pipeline_factory: Callable[[], Any] = default_pipeline) -> FastAPI:
    public = bool(os.getenv("ACCESS_CODE"))
    app = FastAPI(title="WorkBuddy API", docs_url=None if public else "/api/docs",
                  openapi_url=None if public else "/api/openapi.json")
    state: dict[str, Any] = {}
    lock = threading.Lock()
    protect = Depends(guard(RateLimiter()))
    auth_limiter = RateLimiter(per_minute=10, per_day=200)      # 접속 코드 맞히기 시도 막기

    origins = [o.strip() for o in (os.getenv("CORS_ORIGINS") or "").split(",") if o.strip()]
    if origins:                        # 웹을 다른 포트에서 따로 띄울 때만 (예: http://localhost:5500)
        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                           allow_headers=["Content-Type", "X-Access-Code"])

    def pipeline():
        with lock:
            if "p" not in state:       # 첫 요청 때 한 번만 만든다 (데이터 받기·검색 색인 로드)
                state["p"] = pipeline_factory()
        return state["p"]

    def phrases() -> dict:
        from app.answer.generate import load_phrases

        if "phrases" not in state:
            state["phrases"] = load_phrases()
        return state["phrases"]

    @app.exception_handler(Exception)
    async def on_error(request: Request, exc: Exception):
        log.error("요청 처리 실패: %s %s (%s)", request.method, request.url.path, type(exc).__name__)
        return JSONResponse(status_code=503, content={"error": phrases().get("error", "Error")})

    @app.get("/api/health")
    def health():
        return {"ok": True, "access_required": bool(os.getenv("ACCESS_CODE"))}

    @app.post("/api/auth")
    def auth(body: AuthIn, request: Request):
        from app.api.guard import client_ip

        if not auth_limiter.allow(client_ip(request)):
            raise HTTPException(status_code=429, detail={"error_code": "rate_limited"})
        if not check_code(body.code):
            raise HTTPException(status_code=401, detail={"error_code": "access"})
        return {"ok": True}

    @app.post("/api/chat", dependencies=[protect])
    def chat(body: ChatIn):
        try:
            reply = pipeline().ask(body.message.strip(), slots=body.slots, route=body.route,
                                   history=[t.model_dump() for t in body.history or []])
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        return reply_json(reply, phrases())

    @app.post("/api/calc", dependencies=[protect])
    def calc(body: CalcIn):
        return reply_json(pipeline().calculate(body.slots, body.form), phrases())

    if WEB_DIR.is_dir():               # 웹 단계에서 web/ 폴더를 만들면 같은 주소에서 화면을 연다
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


def demo_pipeline():
    from app.api.demo import DemoPipeline

    return DemoPipeline()


app = create_app(demo_pipeline if os.getenv("WORKBUDDY_DEMO") == "1" else default_pipeline)
