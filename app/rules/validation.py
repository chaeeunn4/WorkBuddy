"""필수 입력·형식·범위 검사. 오류가 있으면 계산하지 않고 되묻는다."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from app.rules.models import Industry, WeeklyHolidayInput

REQUIRED_FIELDS = ("hourly_wage", "weekly_hours", "industry", "absent_this_week")

MAX_HOURLY_WAGE = 1_000_000   # 입력 실수(자릿수 오류)를 걸러 내기 위한 상한
MAX_WEEKLY_HOURS = Decimal(40)  # 1주 소정근로시간 상한. 초과는 연장근로 혼동으로 보고 되묻기(R7)


def missing_fields(inp: WeeklyHolidayInput) -> list[str]:
    return [name for name in REQUIRED_FIELDS if getattr(inp, name) is None]


def to_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def to_industry(value: object) -> Industry | None:
    try:
        return Industry(value)
    except ValueError:
        return None


def field_errors(inp: WeeklyHolidayInput) -> dict[str, str]:
    """채워진 필드의 형식·범위 오류. 값은 오류 사유 코드이며, 화면 문구는 api/web에서 정한다."""
    errors: dict[str, str] = {}

    if inp.hourly_wage is not None:
        if isinstance(inp.hourly_wage, bool) or not isinstance(inp.hourly_wage, int):
            errors["hourly_wage"] = "not_integer"
        elif inp.hourly_wage <= 0:
            errors["hourly_wage"] = "not_positive"
        elif inp.hourly_wage > MAX_HOURLY_WAGE:
            errors["hourly_wage"] = "too_large"

    if inp.weekly_hours is not None:
        hours = to_decimal(inp.weekly_hours)
        if hours is None:
            errors["weekly_hours"] = "not_number"
        elif hours <= 0:
            errors["weekly_hours"] = "not_positive"
        elif hours > MAX_WEEKLY_HOURS:
            errors["weekly_hours"] = "over_40"  # R7

    if inp.industry is not None and to_industry(inp.industry) is None:
        errors["industry"] = "unknown_industry"

    if inp.absent_this_week is not None and not isinstance(inp.absent_this_week, bool):
        errors["absent_this_week"] = "not_boolean"

    return errors
