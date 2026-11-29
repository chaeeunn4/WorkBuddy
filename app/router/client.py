"""분류 모델 호출. 결정 모델(/decisions/)과 채팅 LLM(/chat/completions/)을 같은 결과 모양으로 돌려준다.

결정 모델 요청 형식은 두 가지를 지원하고, 게이트웨이가 받는 쪽을 ping으로 확인한다.
    jev     {"model", "state", "questions": {"route": {"type": "choice", "instructions", "criteria": {라벨: 설명}}}}
            → {"answers": {"route": {"type": "choice", "choice", "confidence", "probabilities"}}}
    openai  {"model", "input", "questions": [{"type": "choice", "name": "route", "instructions",
                                              "choices": [{"value", "description"}]}]}
            → {"answers": [{"name": "route", "type": "choice", "choice"|"value", "probabilities"?}]}
답이 refusal이거나 호출이 실패하면 status가 'refusal'/'error'이고 label은 None (정책에서 선택지 표시).

.env
    DECISIONS_PATH=/decisions/         (생략 시 이 값)
    DECISIONS_FORMAT=auto              (auto | jev | openai). auto는 jev로 보내고, 'state'를 거절하는
                                       모델(예: gpt-6-luna-decisions)이면 openai 형식으로 바꿔 다시 보낸다
    CHAT_PATH=/chat/completions/       (생략 시 이 값)
    ROUTER_RPM=100                     분당 요청 상한 (게이트웨이 한도 120/분보다 낮게, 모든 스레드 합계)
사용자 질문은 기록하지 않는다 (결과 파일에는 평가 질문만 남음).
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field

from app.retrieval.config import Settings, load_settings
from app.router.labels import LABELS, LabelSet

DECISION_HINTS = ("jev", "decisions")


def is_decision_model(model: str) -> bool:
    return any(h in model.lower() for h in DECISION_HINTS)


@dataclass
class RouteResult:
    model: str
    status: str                         # ok | refusal | error
    label: str | None = None
    confidence: float | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    ranking: list[str] = field(default_factory=list)
    ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None
    error: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__.copy()


class RouterError(RuntimeError):
    pass


class RateLimiter:
    """모든 스레드가 함께 쓰는 요청 간격 조절 (분당 rpm회)."""

    def __init__(self, rpm: float) -> None:
        self.interval = 60.0 / rpm if rpm > 0 else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            slot = max(now, self._next)
            self._next = slot + self.interval
        if slot > now:
            time.sleep(slot - now)


_LIMITER: RateLimiter | None = None


def limiter() -> RateLimiter:
    global _LIMITER
    if _LIMITER is None:
        _LIMITER = RateLimiter(float(os.getenv("ROUTER_RPM") or 100))
    return _LIMITER


def _retry_after(r, attempt: int) -> float:
    try:
        return min(float((getattr(r, "headers", None) or {}).get("retry-after")), 60.0)
    except (TypeError, ValueError):
        return min(2.0 ** (attempt + 1), 30.0)


def _ranking(label: str | None, probs: dict[str, float]) -> list[str]:
    if probs:
        return sorted(LABELS, key=lambda k: -probs.get(k, 0.0))
    return [label] + [k for k in LABELS if k != label] if label else []


def _usage(data: dict) -> tuple[int, int, float | None]:
    u = data.get("usage") or {}
    inp = int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
    out = int(u.get("output_tokens") or u.get("completion_tokens") or 0)
    cost = u.get("cost")
    if cost is None:
        cost = ((data.get("provider_metadata") or {}).get("gateway") or {}).get("cost")
    return inp, out, float(cost) if cost is not None else None


# ── 응답 해석 (네트워크와 분리해 테스트) ─────────────

def _probs(raw) -> dict[str, float]:
    """{라벨: 확률} 또는 [{"value"|"choice"|"label": 라벨, "probability": p}, ...] → {라벨: 확률}"""
    if isinstance(raw, dict):
        items = raw.items()
    elif isinstance(raw, list):
        items = [(x.get("value") or x.get("choice") or x.get("label") or x.get("name"),
                  x.get("probability", x.get("prob"))) for x in raw if isinstance(x, dict)]
    else:
        return {}
    return {k: float(v) for k, v in items if k in LABELS and v is not None}


def parse_decision(data: dict, model: str) -> RouteResult:
    answers = data.get("answers")
    if isinstance(answers, list):
        answer = next((a for a in answers if a.get("name") == "route"), answers[0] if answers else None)
    elif isinstance(answers, dict):
        answer = answers.get("route")
    else:
        answer = None
    inp, out, cost = _usage(data)
    base = dict(model=model, input_tokens=inp, output_tokens=out, cost=cost)
    if not answer:
        return RouteResult(status="error", error="응답에 route 답이 없음", **base)
    if answer.get("type") == "refusal":
        return RouteResult(status="refusal", **base)
    label = answer.get("choice") or answer.get("value")
    probs = _probs(answer.get("probabilities"))
    if label not in LABELS:
        return RouteResult(status="error", error=f"알 수 없는 라벨: {label!r}", **base)
    conf = answer.get("confidence")
    conf = float(conf) if conf is not None else (probs.get(label) if probs else None)
    return RouteResult(status="ok", label=label, confidence=conf, probabilities=probs,
                       ranking=_ranking(label, probs), **base)


_JSON = re.compile(r"\{.*\}", re.S)


def parse_chat(data: dict, model: str) -> RouteResult:
    inp, out, cost = _usage(data)
    base = dict(model=model, input_tokens=inp, output_tokens=out, cost=cost)
    try:
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):          # 일부 모델은 조각 목록으로 준다
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        m = _JSON.search(content or "")
        obj = json.loads(m.group(0)) if m else None
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as e:
        return RouteResult(status="error", error=f"JSON 해석 실패: {e}", **base)
    if not isinstance(obj, dict):
        return RouteResult(status="error", error=f"JSON 없음: {str(content)[:200]!r}", **base)
    label = str(obj.get("route", "")).strip().upper()
    if label not in LABELS:
        return RouteResult(status="error", error=f"알 수 없는 라벨: {label!r}", **base)
    ranking = [r for r in (str(x).strip().upper() for x in obj.get("ranking") or []) if r in LABELS]
    ranking = [label] + [r for r in dict.fromkeys(ranking) if r != label]
    ranking += [k for k in LABELS if k not in ranking]
    try:
        conf = min(max(float(obj.get("confidence")), 0.0), 1.0)
    except (TypeError, ValueError):
        conf = None
    return RouteResult(status="ok", label=label, confidence=conf, ranking=ranking, **base)


# ── 호출 ─────────────────────────────────────────

@dataclass
class GatewayRouter:
    model: str
    labels: LabelSet
    settings: Settings | None = None
    kind: str = ""                       # decision | chat (비우면 모델 이름으로 판단)
    fmt: str = ""                        # decision 요청 형식 auto | jev | openai
    max_retries: int = 6

    def __post_init__(self) -> None:
        self.settings = self.settings or load_settings()
        if not self.settings.api_key:
            raise RouterError(".env에 API_KEY가 없습니다.")
        self.kind = self.kind or ("decision" if is_decision_model(self.model) else "chat")
        self.fmt = self.fmt or (os.getenv("DECISIONS_FORMAT") or "auto").strip()
        self._auto = self.fmt == "auto"
        if self._auto:
            self.fmt = "jev"
        self.last_raw: dict | None = None

    @property
    def url(self) -> str:
        path = (os.getenv("DECISIONS_PATH") or "/decisions/") if self.kind == "decision" \
            else (os.getenv("CHAT_PATH") or "/chat/completions/")
        return self.settings.base_url + path.strip()

    def request_body(self, question: str) -> dict:
        if self.kind == "chat":
            return {"model": self.model, "temperature": 0, "max_tokens": 400,
                    "messages": [{"role": "system", "content": self.labels.chat_prompt()},
                                 {"role": "user", "content": question}]}
        if self.fmt == "openai":
            return {"model": self.model, "input": question,
                    "questions": [{"type": "choice", "name": "route", "instructions": self.labels.instructions,
                                   "choices": [{"value": k, "description": v} for k, v in self.labels.labels.items()]}]}
        return {"model": self.model, "state": {"user_message": question},
                "questions": {"route": {"type": "choice", "instructions": self.labels.instructions,
                                        "criteria": self.labels.labels}}}

    def classify(self, question: str) -> RouteResult:
        """ms는 성공한 요청 한 번의 시간 (속도 조절 대기와 재시도는 뺌)."""
        import httpx

        body = self.request_body(question)
        headers = {"Authorization": f"Bearer {self.settings.api_key}"}
        error = "재시도 초과"
        ms = 0
        for attempt in range(self.max_retries):
            limiter().wait()
            started = time.time()
            try:
                r = httpx.post(self.url, json=body, headers=headers, timeout=self.settings.timeout,
                               follow_redirects=True)
            except httpx.TransportError as e:
                error = f"연결 실패: {e}"
                time.sleep(min(2.0 ** (attempt + 1), 30.0))
                continue
            ms = round((time.time() - started) * 1000)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                error = f"{r.status_code}"
                time.sleep(_retry_after(r, attempt))
                continue
            if r.status_code == 400 and self._auto and "state" in body and "state" in r.text:
                self.fmt = "openai"                         # 이 모델은 openai 형식으로 고정 (병렬 호출도 안전)
                return self.classify(question)
            if r.status_code != 200:
                error = f"{r.status_code} {self.url}: {r.text[:300]}"
                break
            data = r.json()
            self.last_raw = data
            res = parse_decision(data, self.model) if self.kind == "decision" else parse_chat(data, self.model)
            res.ms = ms
            return res
        return RouteResult(model=self.model, status="error", error=error, ms=ms)
