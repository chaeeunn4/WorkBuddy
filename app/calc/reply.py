"""계산 결과 → 사용자에게 보일 글. LLM을 쓰지 않는다 (설명은 conditions.json 템플릿, 되묻기는 calc_phrases.json)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.retrieval.config import DATA
from app.rules.models import Decision, WeeklyHolidayResult

PHRASES_PATH = DATA / "reference" / "calc_phrases.json"


@lru_cache(maxsize=1)
def load_phrases(path: Path = PHRASES_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def render(result: WeeklyHolidayResult, phrases: dict | None = None) -> str:
    p = phrases or load_phrases()
    labels = p["labels"]
    if result.decision == Decision.ASK:
        parts = []
        if result.missing_fields:
            parts.append(p["ask_missing"].format(fields=_join([labels.get(f, f) for f in result.missing_fields])))
        for f, code in result.errors.items():
            if code == "over_40":                   # R7 설명이 따로 붙는다
                continue
            parts.append(p["check_value"].format(field=labels.get(f, f)))
        parts += result.explanations
        return "\n\n".join(parts)
    return "\n\n".join(result.explanations)


def confirm_form(slots: dict, phrases: dict | None = None) -> dict:
    """확인 화면에 그릴 내용 (웹이 그대로 그린다)."""
    from app.calc.extract import FIELDS

    p = phrases or load_phrases()
    return {"intro": p["confirm_intro"],
            "fields": [{"name": f, "label": p["labels"][f], "value": (slots.get(f) or {}).get("value"),
                        "status": (slots.get(f) or {}).get("status")} for f in FIELDS],
            "industries": p["industries"]}
