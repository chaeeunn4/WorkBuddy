"""질문 하나를 끝까지: 라우터 → (근로·금융이면) 검색 → 답변. 웹앱이 부를 함수.

.env (생략하면 기본값)
    ROUTER_MODEL=claude-haiku-5-5   ROUTER_TAU=0.7     (라우터 평가서 선정값)
    ANSWER_MODEL=gpt-6-luna                            (답변 생성 평가서 선정값)
    EXTRACT_MODEL=gpt-6-luna                           (계산 경로 값 추출)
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
DEFAULT_ANSWER_MODEL = "gpt-6-luna"


def default_theta() -> float | None:
    if os.getenv("ANSWER_THETA"):
        return float(os.environ["ANSWER_THETA"])
    if THETA_PATH.exists():
        return json.loads(THETA_PATH.read_text(encoding="utf-8")).get("theta")
    return None


@dataclass
class Reply:
    kind: str                                   # answer | confirm | calc | choices | out
    route: str | None = None
    text: str = ""
    options: list[str] = field(default_factory=list)
    note: str | None = None                     # 선택지 아래 상담처 안내 (kind == choices)
    answer: Answer | None = None
    sources: list[Source] = field(default_factory=list)
    slots: dict = field(default_factory=dict)   # 계산 입력값. 브라우저가 들고 다음 요청에 다시 보낸다
    form: dict | None = None                    # 확인 화면 (kind == confirm)
    calc: object | None = None                  # WeeklyHolidayResult (kind == calc)
    understood_as: str | None = None            # 후속 질문을 바꿔 쓴 질문 (바뀌었을 때만, 화면에 표시)


class Pipeline:
    def __init__(self, retriever, answer_model: str | None = None, router=None, tau: float | None = None,
                 theta: float | None = None, extract_model: str | None = None):
        from app.router.client import GatewayRouter
        from app.router.labels import load_labels

        self.retriever = retriever
        self.answer_model = answer_model or os.getenv("ANSWER_MODEL") or DEFAULT_ANSWER_MODEL
        self.extract_model = extract_model or os.getenv("EXTRACT_MODEL") or DEFAULT_ANSWER_MODEL
        self.router = router or GatewayRouter(os.getenv("ROUTER_MODEL") or DEFAULT_ROUTER_MODEL, load_labels())
        self.tau = tau if tau is not None else float(os.getenv("ROUTER_TAU") or DEFAULT_ROUTER_TAU)
        self.theta = theta if theta is not None else default_theta()
        self.phrases = load_phrases()

    def ask(self, question: str, slots: dict | None = None, route: str | None = None,
            history: list | None = None) -> Reply:
        """slots: 같은 채팅에서 브라우저가 보낸 계산 입력값 (서버는 저장하지 않음).
        route: 사용자가 선택지에서 고른 경로 (라우터는 돌리되 범위 밖이 아니면 이 경로를 따름).
        history: 최근 대화 (브라우저가 보냄). 있으면 질문을 혼자 읽혀도 뜻이 통하게 바꿔 쓴 뒤 진행한다."""
        from app.answer.condense import condense
        from app.router.labels import IN_SCOPE

        if route is not None and route not in IN_SCOPE:
            raise ValueError(f"알 수 없는 경로: {route}")
        original = question
        c = condense(question, history, self.answer_model) if history else None
        if c and c.changed:
            question = c.question
        understood = question if question != original else None
        reply = self._route(question, original, slots, route)
        reply.understood_as = understood
        return reply

    def _route(self, question: str, original: str, slots: dict | None, route: str | None) -> Reply:
        from app.router.policy import Action, decide

        action = decide(self.router.classify(question), self.tau)
        if route and action.kind != "out":          # 선택지에서 고른 경로는 따르되, 범위 밖 차단은 우회하지 못한다
            action = Action("route", route=route)
        if action.kind == "out":
            return Reply("out", route=action.route, text=self.phrases["out_of_scope"])
        if action.kind == "choices":
            return Reply("choices", text=self.phrases["choices"], options=action.options, note=action.note)
        if action.route == "CALC":
            return self.extract(original, slots)      # 값은 사용자가 이번에 쓴 문장에서만 뽑는다
        r = self.retriever.retrieve(question)
        sources = build_sources(r, self.retriever.release)
        ans = generate(self.answer_model, question, action.route, sources, top_score(r), self.theta,
                       phrases=self.phrases)
        return Reply("answer", route=action.route, text=ans.final, answer=ans, sources=sources)

    # ── 계산 경로 ─────────────────────────────

    def extract(self, message: str, slots: dict | None = None) -> Reply:
        """메시지에서 값을 뽑아 '추출됨'으로 합치고 확인 화면을 돌려준다. 계산은 하지 않는다."""
        from app.calc import slots as S
        from app.calc.extract import extract
        from app.calc.reply import confirm_form

        e = extract(message, model=self.extract_model)
        merged = S.merge(slots, e.values if e.status == "ok" else {})
        form = confirm_form(merged)
        return Reply("confirm", route="CALC", text=form["intro"], slots=merged, form=form)

    def calculate(self, slots: dict | None, form: dict) -> Reply:
        """확인 화면 제출: 사용자가 낸 값만 '확인됨'이 되고, 확인됨 값만 계산기에 들어간다."""
        from app.calc import slots as S
        from app.calc.reply import render
        from app.rules import evaluate as calc_evaluate

        confirmed = S.confirm(slots, form)
        result = calc_evaluate(S.to_input(confirmed))
        return Reply("calc", route="CALC", text=render(result), slots=confirmed, calc=result)
