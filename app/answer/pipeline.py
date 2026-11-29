"""질문 하나를 끝까지: 라우터 → (근로·금융이면) 검색 → 답변. 웹앱이 부를 함수.

.env (생략하면 기본값)
    ROUTER_MODEL=claude-haiku-5-5   ROUTER_TAU=0.7     (라우터 평가서 선정값)
    ANSWER_MODEL=...                                   (답변 생성 평가 후 정함)
    ANSWER_THETA=...                (없으면 data/eval/answer_theta.json, 그것도 없으면 유사도 신호는 끔)
사용자 입력은 기록하지 않는다.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from app.answer.generate import Answer, generate, load_phrases
from app.answer.sources import Source, build_sources, top_score
from app.retrieval.config import EVAL

THETA_PATH = EVAL / "answer_theta.json"
DEFAULT_ROUTER_MODEL = "claude-haiku-5-5"
DEFAULT_ROUTER_TAU = 0.7
DEFAULT_ANSWER_MODEL = "gpt-6-luna"   # 답변 생성 평가서 선정값 (2026-11-29)


def default_theta() -> float | None:
    if os.getenv("ANSWER_THETA"):
        return float(os.environ["ANSWER_THETA"])
    if THETA_PATH.exists():
        return json.loads(THETA_PATH.read_text(encoding="utf-8")).get("theta")
    return None


@dataclass
class Reply:
    kind: str                                   # answer | calc | choices | out
    route: str | None = None
    text: str = ""
    options: list[str] = field(default_factory=list)
    answer: Answer | None = None
    sources: list[Source] = field(default_factory=list)


class Pipeline:
    def __init__(self, retriever, answer_model: str, router=None, tau: float | None = None,
                 theta: float | None = None):
        from app.router.client import GatewayRouter
        from app.router.labels import load_labels

        self.retriever = retriever
        self.answer_model = answer_model
        self.router = router or GatewayRouter(os.getenv("ROUTER_MODEL") or DEFAULT_ROUTER_MODEL, load_labels())
        self.tau = tau if tau is not None else float(os.getenv("ROUTER_TAU") or DEFAULT_ROUTER_TAU)
        self.theta = theta if theta is not None else default_theta()
        self.phrases = load_phrases()

    def ask(self, question: str) -> Reply:
        from app.router.policy import decide

        action = decide(self.router.classify(question), self.tau)
        if action.kind == "out":
            return Reply("out", route=action.route, text=self.phrases["out_of_scope"])
        if action.kind == "choices":
            return Reply("choices", text=self.phrases["choices"], options=action.options)
        if action.route == "CALC":
            return Reply("calc", route="CALC")           # 값 추출·확인 화면은 웹앱 단계
        r = self.retriever.retrieve(question)
        sources = build_sources(r, self.retriever.release)
        ans = generate(self.answer_model, question, action.route, sources, top_score(r), self.theta,
                       phrases=self.phrases)
        return Reply("answer", route=action.route, text=ans.final, answer=ans, sources=sources)
