"""게이트웨이 /chat/completions/ 호출 하나. 라우터와 같은 요청 간격 조절(분당 ROUTER_RPM)과 429 재시도를 쓴다."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass

from app.retrieval.config import Settings, load_settings
from app.router.client import _retry_after, limiter


class LLMError(RuntimeError):
    pass


@dataclass
class ChatResult:
    content: str
    input_tokens: int
    output_tokens: int
    ms: int                      # 성공한 요청 한 번의 시간 (대기·재시도 제외)
    cost: float | None = None
    finish_reason: str | None = None
    raw: dict | None = None      # 응답 원문 (형식 오류 확인용, 저장하지 않음)


def vendor(model: str) -> str:
    m = model.lower()
    if m.startswith("claude"):
        return "anthropic"
    if m.startswith("gpt") or re.match(r"o\d", m):
        return "openai"
    if m.startswith("gemini"):
        return "google"
    return m.split("-", 1)[0]


def chat(model: str, messages: list[dict], max_tokens: int = 800, temperature: float = 0.0,
         settings: Settings | None = None, max_retries: int = 6) -> ChatResult:
    import httpx

    settings = settings or load_settings()
    if not settings.api_key:
        raise LLMError(".env에 API_KEY가 없습니다.")
    url = settings.base_url + (os.getenv("CHAT_PATH") or "/chat/completions/").strip()
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    headers = {"Authorization": f"Bearer {settings.api_key}"}
    error = "재시도 초과"
    for attempt in range(max_retries):
        limiter().wait()
        started = time.time()
        try:
            r = httpx.post(url, json=body, headers=headers, timeout=max(settings.timeout, 120.0),
                           follow_redirects=True)
        except httpx.TransportError as e:
            error = f"연결 실패: {e}"
            time.sleep(min(2.0 ** (attempt + 1), 30.0))
            continue
        ms = round((time.time() - started) * 1000)
        if r.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
            error = str(r.status_code)
            time.sleep(_retry_after(r, attempt))
            continue
        if r.status_code != 200:
            raise LLMError(f"{r.status_code} {url}: {r.text[:300]}")
        data = r.json()
        try:
            choice = data["choices"][0]
            content = choice["message"].get("content")
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"응답 형식 오류: {e}") from e
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        u = data.get("usage") or {}
        return ChatResult(content or "", int(u.get("prompt_tokens") or u.get("input_tokens") or 0),
                          int(u.get("completion_tokens") or u.get("output_tokens") or 0), ms, u.get("cost"),
                          choice.get("finish_reason"), data)
    raise LLMError(error)


_JSON = re.compile(r"\{.*\}", re.S)


def parse_json(content: str) -> dict | None:
    """본문에서 JSON 객체 하나를 꺼낸다 (```json 울타리나 앞뒤 설명이 있어도)."""
    m = _JSON.search(content or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return obj if isinstance(obj, dict) else None
