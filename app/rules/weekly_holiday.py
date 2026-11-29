"""시급제·고정 근무 근로자의 주휴수당 판정과 계산.

판정 순서
1. 되묻기(ASK): 필수 입력 누락, 형식·범위 오류(R7 포함)
2. 확인 요청(CHECK_NEEDED): R3 농림·축산·수산업, R4 매주 시간이 다름, R5 다음 근무일 전 퇴사,
   R6 계약서에 주휴수당 포함 표기, 월급제, R10 4명 이하 사업장의 주 40시간 초과 계약
3. 미발생(NOT_ELIGIBLE): R1 15시간 미만, R2 결근
4. 계산(CALCULATED): min(주 소정근로시간 / 40 * 8, 8) * 시급, 원 미만 절사
   R8 최저임금 미만이면 경고, R9 5인 미만은 결과에 영향 없음을 설명
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_FLOOR, Decimal

from app.rules import conditions
from app.rules.models import Decision, Industry, WeeklyHolidayInput, WeeklyHolidayResult
from app.rules.rates import minimum_wage_on
from app.rules.validation import field_errors, missing_fields, to_decimal, to_industry

MIN_WEEKLY_HOURS = Decimal(15)
FULL_WEEK_HOURS = Decimal(40)
MAX_PAID_HOURS = Decimal(8)

ARTICLE_63_INDUSTRIES = {
    Industry.AGRICULTURE,
    Industry.LIVESTOCK,
    Industry.FORESTRY,
    Industry.FISHERY,
}


def paid_hours(weekly_hours: Decimal) -> Decimal:
    """주휴 시간 = 주 소정근로시간 / 40 * 8, 최대 8시간."""
    return min(weekly_hours / FULL_WEEK_HOURS * MAX_PAID_HOURS, MAX_PAID_HOURS)


def amount_won(hours: Decimal, hourly_wage: int) -> int:
    """원 미만 절사."""
    return int((hours * Decimal(hourly_wage)).to_integral_value(rounding=ROUND_FLOOR))


def _attach(result: WeeklyHolidayResult, condition_id: str, **values: object) -> None:
    cond = conditions.get(condition_id)
    result.explanations.append(conditions.explain(condition_id, **values))
    if cond.legal_basis and cond.legal_basis not in result.legal_basis:
        result.legal_basis.append(cond.legal_basis)
    if cond.as_of not in result.as_of:
        result.as_of.append(cond.as_of)


def evaluate(inp: WeeklyHolidayInput, today: date | None = None) -> WeeklyHolidayResult:
    # 1. 되묻기
    missing = missing_fields(inp)
    errors = field_errors(inp)
    if missing or errors:
        result = WeeklyHolidayResult(decision=Decision.ASK, missing_fields=missing, errors=errors)
        if errors.get("weekly_hours") == "over_40":
            result.condition_ids.append("R7")
            _attach(result, "R7")
        return result

    hourly_wage: int = inp.hourly_wage  # type: ignore[assignment]
    weekly_hours = to_decimal(inp.weekly_hours)
    industry = to_industry(inp.industry)
    assert weekly_hours is not None and industry is not None

    # 2. 확인 요청 (해당하는 조건을 모두 모은다)
    check_ids: list[str] = []
    if industry in ARTICLE_63_INDUSTRIES:
        check_ids.append("R3")
    if inp.hours_vary_by_week:
        check_ids.append("R4")
    if inp.leaves_before_next_workday:
        check_ids.append("R5")
    if inp.contract_includes_holiday_pay:
        check_ids.append("R6")
    if inp.monthly_salary:
        check_ids.append("M1")
    if inp.small_workplace and weekly_hours > FULL_WEEK_HOURS:
        # 제50조 미적용이라 계약은 가능하지만, 하루 소정근로시간이 8시간을 넘을 수 있어
        # min(시간/40*8, 8) 계산식이 맞는지 확정할 수 없다. 금액을 내지 않는다.
        check_ids.append("R10")
    if check_ids:
        result = WeeklyHolidayResult(decision=Decision.CHECK_NEEDED, condition_ids=check_ids)
        for cid in check_ids:
            _attach(result, cid)
        return result

    # 3. 미발생
    if weekly_hours < MIN_WEEKLY_HOURS:
        result = WeeklyHolidayResult(decision=Decision.NOT_ELIGIBLE, condition_ids=["R1"])
        _attach(result, "R1", weekly_hours=_fmt_hours(weekly_hours))
        return result
    if inp.absent_this_week:
        result = WeeklyHolidayResult(decision=Decision.NOT_ELIGIBLE, condition_ids=["R2"])
        _attach(result, "R2")
        return result

    # 4. 계산
    hours = paid_hours(weekly_hours)
    amount = amount_won(hours, hourly_wage)
    result = WeeklyHolidayResult(
        decision=Decision.CALCULATED,
        amount=amount,
        paid_hours=hours,
        hourly_wage=hourly_wage,
        condition_ids=["C0"],
    )
    _attach(
        result,
        "C0",
        weekly_hours=_fmt_hours(weekly_hours),
        paid_hours=_fmt_hours(hours),
        hourly_wage=f"{hourly_wage:,}",
        amount=f"{amount:,}",
    )

    ref_day = inp.reference_date or today or date.today()
    rate = minimum_wage_on(ref_day)
    if rate is None:
        result.warning_ids.append("W1")
        _attach(result, "W1", reference_date=ref_day.isoformat())
    else:
        result.minimum_wage = rate.hourly
        if hourly_wage < rate.hourly:
            result.warning_ids.append("R8")
            _attach(
                result,
                "R8",
                year=rate.start.year,
                minimum_wage=f"{rate.hourly:,}",
                hourly_wage=f"{hourly_wage:,}",
            )

    if inp.small_workplace:
        result.condition_ids.append("R9")
        _attach(result, "R9")

    return result


def _fmt_hours(value: Decimal) -> str:
    """40 → '40', 3.40 → '3.4'"""
    text = format(value.normalize(), "f")
    return text
