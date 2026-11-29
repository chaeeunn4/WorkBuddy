"""질문 + 출처 → 답변 (모델 JSON) → 고정 문장을 붙인 최종 답변.

근거 부족(low_evidence) = 검색 상위 1개 유사도 < θ  또는  모델이 evidence: insufficient
근거 부족이면 고정 문장(일반 정보가 있으면 '일반 정보' 표시까지)을 붙이고 상담처를 안내한다.
자격 질문이고 모델이 대상이 아니라고(eligible: no) 판단하지 않았으면 금액 입력 안내를 붙인다.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from app.answer import prompt
from app.answer.llm import ChatResult, LLMError, chat, parse_json
from app.answer.sources import Source
from app.retrieval.config import DATA

PHRASES_PATH = DATA / "reference" / "answer_phrases.json"
CITE = re.compile(r"\[(\d+)\]")
_VISA = re.compile(r"\b[EH]-\d+\b")


def load_phrases(path: Path | None = None) -> dict:
    return json.loads((path or PHRASES_PATH).read_text(encoding="utf-8"))


@dataclass
class Answer:
    model: str
    status: str                               # ok | format_error | error
    answer: str = ""
    citations: list[int] = field(default_factory=list)
    evidence: str = "sufficient"
    general_info: str = ""
    eligibility_question: bool = False
    eligible: str = "unclear"                 # yes | no | unclear (자격 질문일 때 모델 판단)
    low_evidence: bool = False
    low_reasons: list[str] = field(default_factory=list)   # similarity | model
    invalid_citations: list[int] = field(default_factory=list)
    final: str = ""                           # 사용자에게 보이는 글 (고정 문장 포함)
    used_sources: list[int] = field(default_factory=list)
    ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    error: str | None = None
    raw: str = ""
    finish_reason: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def general_info_has_numbers(text: str) -> bool:
    """일반 정보에 금액·날짜·비율 같은 숫자가 있는가 (E-9 같은 비자 이름과 [1] 같은 인용 번호는 뺌)."""
    return bool(re.search(r"\d", _VISA.sub("", CITE.sub("", text or ""))))


def _eligible(v) -> str:
    v = str(v or "").strip().lower()
    return v if v in ("yes", "no") else "unclear"


def parse_answer(content: str, model: str, n_sources: int) -> Answer:
    obj = parse_json(content)
    if obj is None or not isinstance(obj.get("answer", ""), str):
        return Answer(model=model, status="format_error", error="JSON 없음", raw=content[:500])
    text = obj.get("answer") or ""
    cited_in_text = [int(x) for x in CITE.findall(text)]
    listed = []
    for x in obj.get("citations") or []:
        try:
            listed.append(int(x))
        except (TypeError, ValueError):
            pass
    every = sorted(set(cited_in_text) | set(listed))
    evidence = str(obj.get("evidence") or "sufficient").strip().lower()
    return Answer(
        model=model, status="ok", answer=text.strip(), citations=sorted(set(listed)),
        evidence="insufficient" if evidence.startswith("insuff") else "sufficient",
        general_info=(obj.get("general_info") or "").strip(),
        eligibility_question=bool(obj.get("eligibility_question")),
        eligible=_eligible(obj.get("eligible")),
        invalid_citations=[n for n in every if not 1 <= n <= n_sources],
        used_sources=[n for n in every if 1 <= n <= n_sources], raw=content[:2000])


def finalize(ans: Answer, route: str, top_score: float | None, theta: float | None, phrases: dict) -> Answer:
    if ans.status != "ok":
        return ans
    reasons = []
    if theta is not None and (top_score is None or top_score < theta):
        reasons.append("similarity")
    if ans.evidence == "insufficient":
        reasons.append("model")
    ans.low_evidence, ans.low_reasons = bool(reasons), reasons
    parts = [ans.answer] if ans.answer else []
    if ans.low_evidence:
        block = phrases["insufficient"]
        if ans.general_info:                    # 일반 정보가 있을 때만 '일반 정보입니다' 표시
            block += " " + phrases["general_info_label"] + "\n" + ans.general_info
        parts.append(block)
        parts.append(phrases["contacts"].get(route, phrases["contacts"]["LABOR_QA"]))
    if ans.eligibility_question and ans.eligible != "no":   # 대상이 아니면 금액 입력을 안내하지 않음
        parts.append(phrases["eligibility_guide"])
    ans.final = "\n\n".join(p for p in parts if p)
    return ans


ChatFn = Callable[..., ChatResult]


def generate(model: str, question: str, route: str, sources: list[Source], top_score: float | None,
             theta: float | None, phrases: dict | None = None, chat_fn: ChatFn = chat,
             max_tokens: int = 1500) -> Answer:
    phrases = phrases or load_phrases()
    messages = [{"role": "system", "content": prompt.system_prompt()},
                {"role": "user", "content": prompt.user_message(question, sources)}]
    try:
        res = chat_fn(model, messages, max_tokens=max_tokens)
    except LLMError as e:
        return Answer(model=model, status="error", error=str(e))
    ans = parse_answer(res.content, model, len(sources))
    if ans.status == "format_error":           # 형식 실패는 한 번만 다시 묻는다
        try:
            res2 = chat_fn(model, messages, max_tokens=max_tokens)
            retry = parse_answer(res2.content, model, len(sources))
            res = ChatResult(res2.content, res.input_tokens + res2.input_tokens,
                             res.output_tokens + res2.output_tokens, res2.ms, None, res2.finish_reason, res2.raw)
            ans = retry
        except LLMError as e:
            ans.error = f"재시도 실패: {e}"
    ans.ms, ans.input_tokens, ans.output_tokens = res.ms, res.input_tokens, res.output_tokens
    ans.finish_reason = res.finish_reason
    if ans.status == "format_error":
        ans.error = f"{ans.error} (finish_reason={res.finish_reason}, 본문 {len(res.content)}자)"
    return finalize(ans, route, top_score, theta, phrases)
