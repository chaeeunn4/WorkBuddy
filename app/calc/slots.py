"""한 채팅 안의 계산 입력값 (슬롯). 서버는 저장하지 않고, 브라우저가 sessionStorage에 들고 요청마다 보낸다.

슬롯 = {"hourly_wage": {"value": 10320, "status": "extracted" | "confirmed"}, ...}  (JSON 그대로 직렬화)
- merge: 새로 추출한 값을 '추출됨'으로 넣는다. null은 기존 값을 지우지 않는다.
  이미 확인된 값과 같으면 확인 상태를 유지하고, 다르면 '추출됨'으로 바꿔 다시 확인받는다.
- confirm: 확인 화면에서 사용자가 낸 값만 '확인됨'이 된다.
- to_input: '확인됨' 값만 계산기 입력으로 만든다. 추출됨 값은 계산기에 들어가지 않는다.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.calc.extract import FIELDS, FLAG_FIELDS, normalize, _jsonable
from app.rules.models import WeeklyHolidayInput

EXTRACTED, CONFIRMED = "extracted", "confirmed"
INPUT_FIELDS = ("hourly_wage", "weekly_hours", "industry", "absent_this_week") + FLAG_FIELDS


def _clean(slots: dict | None) -> dict:
    """브라우저에서 온 슬롯은 믿지 않는다: 알려진 항목·상태만 남기고 값을 다시 정규화."""
    out = {}
    for k, s in (slots or {}).items():
        if k not in FIELDS or not isinstance(s, dict) or s.get("status") not in (EXTRACTED, CONFIRMED):
            continue
        v = normalize({k: s.get("value")}).get(k)
        if v is not None:
            out[k] = {"value": _jsonable(v), "status": s["status"]}
    return out


def merge(slots: dict | None, values: dict) -> dict:
    out = _clean(slots)
    for k, v in values.items():
        if k not in FIELDS or v is None:
            continue
        v = _jsonable(v)
        old = out.get(k)
        if old and old["status"] == CONFIRMED and old["value"] == v:
            continue
        out[k] = {"value": v, "status": EXTRACTED}
    return out


def confirm(slots: dict | None, form: dict) -> dict:
    """확인 화면 제출: form의 값(사용자가 고친 값 포함)을 '확인됨'으로. form에서 비운 항목은 지운다."""
    out = _clean(slots)
    clean = normalize(form)
    for k in FIELDS:
        if k not in form:
            continue
        if k in clean:
            out[k] = {"value": _jsonable(clean[k]), "status": CONFIRMED}
        else:
            out.pop(k, None)
    return out


def pending(slots: dict | None) -> list[str]:
    return [k for k, s in _clean(slots).items() if s["status"] == EXTRACTED]


def confirmed_values(slots: dict | None) -> dict:
    return {k: s["value"] for k, s in _clean(slots).items() if s["status"] == CONFIRMED}


def to_input(slots: dict | None, reference_date: date | None = None) -> WeeklyHolidayInput:
    c = confirmed_values(slots)
    weekly = c.get("weekly_hours")
    return WeeklyHolidayInput(
        hourly_wage=c.get("hourly_wage"),
        weekly_hours=Decimal(str(weekly)) if weekly is not None else None,
        industry=c.get("industry"),
        absent_this_week=c.get("absent_this_week"),
        reference_date=reference_date,
        **{k: bool(c.get(k, False)) for k in FLAG_FIELDS},
    )
