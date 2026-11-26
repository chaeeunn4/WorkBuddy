"""기준 날짜에 적용되는 최저임금 시급 조회."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

RATES_PATH = Path(__file__).resolve().parents[2] / "data" / "reference" / "rates.json"


@dataclass(frozen=True)
class MinimumWage:
    hourly: int
    start: date
    end: date
    source: str


@lru_cache(maxsize=1)
def load_rates(path: Path = RATES_PATH) -> tuple[MinimumWage, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    rates = tuple(
        MinimumWage(
            hourly=int(r["hourly"]),
            start=date.fromisoformat(r["start"]),
            end=date.fromisoformat(r["end"]),
            source=r["source"],
        )
        for r in raw["minimum_wage"]
    )
    for a, b in zip(rates, rates[1:]):
        if a.end >= b.start:
            raise ValueError(f"최저임금 적용 기간이 겹칩니다: {a.start}~{a.end}, {b.start}~{b.end}")
    return rates


def minimum_wage_on(day: date) -> MinimumWage | None:
    """해당 날짜의 최저임금. 테이블에 없는 날짜면 None."""
    for rate in load_rates():
        if rate.start <= day <= rate.end:
            return rate
    return None
