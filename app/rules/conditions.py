"""조건표 로드. 계산기와 챗봇 설명이 같은 표를 참조한다."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CONDITIONS_PATH = Path(__file__).resolve().parents[2] / "data" / "reference" / "conditions.json"


@dataclass(frozen=True)
class Condition:
    id: str
    condition_ko: str
    decision: str
    explanation_en: str
    legal_basis: str
    as_of: str
    verified: bool


@lru_cache(maxsize=1)
def load_conditions(path: Path = CONDITIONS_PATH) -> dict[str, Condition]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    table = {c["id"]: Condition(**c) for c in raw["conditions"]}
    if len(table) != len(raw["conditions"]):
        raise ValueError("조건 ID가 중복됩니다.")
    return table


def get(condition_id: str) -> Condition:
    return load_conditions()[condition_id]


def explain(condition_id: str, **values: object) -> str:
    """조건표의 영어 문장에 값을 채운다. 금액은 계산기 출력만 넣는다."""
    return get(condition_id).explanation_en.format(**values)
