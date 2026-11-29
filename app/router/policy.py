"""분류 결과 → 동작 (라우터 평가서 '불확실한 분류').

    1순위가 범위 밖                         → out      (확신도와 상관없이)
    1순위가 범위 안, 확신도 ≥ τ             → route    (그 경로로 바로 진행)
    1순위가 범위 안, 확신도 < τ / 실패 / refusal → choices (계산·근로·금융을 확률 순으로 + 1350·1577-0071 안내)
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.router.client import RouteResult
from app.router.labels import IN_SCOPE, OUT

HELP_NOTE = ("Legal disputes: 1350 (Ministry of Employment and Labor). "
             "Visa, stay or changing your workplace: 1577-0071 (Foreign Workforce Counseling Center).")


@dataclass(frozen=True)
class Action:
    kind: str                        # route | out | choices
    route: str | None = None
    options: list[str] = field(default_factory=list)
    note: str | None = None


def decide(res: RouteResult, tau: float) -> Action:
    if res.status == "ok" and res.label == OUT:
        return Action("out", route=OUT)
    if res.status == "ok" and res.confidence is not None and res.confidence >= tau:
        return Action("route", route=res.label)
    ranked = [k for k in (res.ranking or []) if k in IN_SCOPE]
    options = ranked + [k for k in IN_SCOPE if k not in ranked]
    return Action("choices", options=options, note=HELP_NOTE)
