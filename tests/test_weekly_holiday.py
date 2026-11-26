"""설계서 계산 테스트 케이스 1~10과 성능평가 기준서 경계값."""

from datetime import date
from decimal import Decimal

import pytest

from app.rules import Decision, Industry, WeeklyHolidayInput, evaluate
from app.rules.weekly_holiday import amount_won, paid_hours

D2026 = date(2026, 11, 22)
D2027 = date(2027, 1, 3)


def make(**overrides) -> WeeklyHolidayInput:
    base = dict(
        hourly_wage=10_320,
        weekly_hours=40,
        industry=Industry.MANUFACTURING,
        absent_this_week=False,
        reference_date=D2026,
    )
    base.update(overrides)
    return WeeklyHolidayInput(**base)


# ── 설계서 테스트 케이스 1~10 ─────────────────────────────

@pytest.mark.parametrize(
    "case, overrides, decision, amount",
    [
        (1, dict(weekly_hours=40), Decision.CALCULATED, 82_560),
        (2, dict(weekly_hours=20), Decision.CALCULATED, 41_280),
        (3, dict(weekly_hours=15), Decision.CALCULATED, 30_960),
        (4, dict(weekly_hours=14), Decision.NOT_ELIGIBLE, None),
        (5, dict(weekly_hours=17), Decision.CALCULATED, 35_088),
        (6, dict(absent_this_week=True), Decision.NOT_ELIGIBLE, None),
        (7, dict(industry=Industry.AGRICULTURE), Decision.CHECK_NEEDED, None),
        (8, dict(hourly_wage=None), Decision.ASK, None),
        (9, dict(hourly_wage=9_000), Decision.CALCULATED, 72_000),
        (10, dict(reference_date=D2027), Decision.CALCULATED, 82_560),
    ],
)
def test_design_cases(case, overrides, decision, amount):
    result = evaluate(make(**overrides))
    assert result.decision == decision, f"case {case}"
    assert result.amount == amount, f"case {case}"


def test_case4_reason_is_r1():
    assert evaluate(make(weekly_hours=14)).condition_ids == ["R1"]


def test_case6_reason_is_r2():
    assert evaluate(make(absent_this_week=True)).condition_ids == ["R2"]


def test_case7_reason_is_r3_and_no_amount():
    result = evaluate(make(industry=Industry.AGRICULTURE))
    assert result.condition_ids == ["R3"]
    assert result.amount is None


def test_case8_asks_for_wage():
    assert evaluate(make(hourly_wage=None)).missing_fields == ["hourly_wage"]


def test_case9_minimum_wage_warning():
    result = evaluate(make(hourly_wage=9_000))
    assert result.warning_ids == ["R8"]
    assert result.minimum_wage == 10_320


def test_case10_uses_2027_minimum_wage():
    result = evaluate(make(reference_date=D2027))
    assert result.minimum_wage == 10_700
    assert result.warning_ids == ["R8"]


# ── 경계값 (성능평가 기준서 C9~C16) ─────────────────────────

def test_c11_fraction_hours_exact():
    assert paid_hours(Decimal(17)) == Decimal("3.4")
    assert evaluate(make(weekly_hours=17)).amount == 35_088


def test_c12_floor_below_one_won():
    # 21 / 40 * 8 = 4.2시간, 4.2 * 10,333 = 43,398.6 → 43,398
    assert evaluate(make(weekly_hours=21, hourly_wage=10_333)).amount == 43_398


def test_c13_over_40_hours_asks_r7():
    result = evaluate(make(weekly_hours=45))
    assert result.decision == Decision.ASK
    assert result.condition_ids == ["R7"]
    assert result.errors == {"weekly_hours": "over_40"}


def test_c14_last_day_of_2026_no_warning():
    result = evaluate(make(reference_date=date(2026, 12, 27)))
    assert result.amount == 82_560
    assert result.warning_ids == []


def test_c16_one_won_below_minimum_warns():
    result = evaluate(make(hourly_wage=10_319))
    assert result.amount == 82_552
    assert result.warning_ids == ["R8"]


def test_exactly_minimum_wage_no_warning():
    assert evaluate(make(hourly_wage=10_320)).warning_ids == []


def test_paid_hours_capped_at_8():
    assert paid_hours(Decimal(40)) == Decimal(8)


# ── 확인 요청 조건 ─────────────────────────────────────

@pytest.mark.parametrize(
    "overrides, cid",
    [
        (dict(industry=Industry.LIVESTOCK), "R3"),
        (dict(industry=Industry.FORESTRY), "R3"),
        (dict(industry=Industry.FISHERY), "R3"),
        (dict(hours_vary_by_week=True), "R4"),
        (dict(leaves_before_next_workday=True), "R5"),
        (dict(contract_includes_holiday_pay=True), "R6"),
        (dict(monthly_salary=True), "M1"),
    ],
)
def test_check_needed_conditions(overrides, cid):
    result = evaluate(make(**overrides))
    assert result.decision == Decision.CHECK_NEEDED
    assert result.condition_ids == [cid]
    assert result.amount is None


def test_check_needed_wins_over_not_eligible():
    # 농업 + 14시간: 제63조 적용 여부를 먼저 확인해야 하므로 확인 요청
    result = evaluate(make(industry=Industry.AGRICULTURE, weekly_hours=14))
    assert result.decision == Decision.CHECK_NEEDED


def test_multiple_check_conditions_collected():
    result = evaluate(make(hours_vary_by_week=True, contract_includes_holiday_pay=True))
    assert result.condition_ids == ["R4", "R6"]


def test_small_workplace_does_not_change_result():
    result = evaluate(make(small_workplace=True))
    assert result.decision == Decision.CALCULATED
    assert result.amount == 82_560
    assert "R9" in result.condition_ids


def test_small_workplace_over_40_hours_needs_check_without_amount():
    # 4명 이하는 제50조 미적용 → 45시간 계약 가능. 하루 소정근로시간이 8시간을 넘을 수 있어 금액을 내지 않음
    result = evaluate(make(small_workplace=True, weekly_hours=45))
    assert result.decision == Decision.CHECK_NEEDED
    assert result.condition_ids == ["R10"]
    assert result.amount is None and result.errors == {}
    assert "1350" in result.explanations[0]


def test_small_workplace_exactly_40_hours_still_calculates():
    result = evaluate(make(small_workplace=True, weekly_hours=40))
    assert result.decision == Decision.CALCULATED and result.amount == 82_560


def test_small_workplace_over_40_collected_with_other_checks():
    result = evaluate(make(small_workplace=True, weekly_hours=45, industry=Industry.FISHERY))
    assert result.condition_ids == ["R3", "R10"]


def test_r7_tells_small_workplaces_to_say_so():
    result = evaluate(make(weekly_hours=45))
    assert "4 or fewer employees" in result.explanations[0]


# ── 설명과 계산의 일치 ────────────────────────────────

def test_explanation_uses_calculator_amount():
    result = evaluate(make(weekly_hours=17))
    assert "35,088 won" in result.explanations[0]
    assert "3.4 hours" in result.explanations[0]


def test_every_result_has_legal_basis_and_as_of():
    for inp in [make(), make(weekly_hours=14), make(industry=Industry.FISHERY)]:
        result = evaluate(inp)
        assert result.legal_basis
        assert result.as_of


def test_unknown_reference_date_warns_w1():
    result = evaluate(make(reference_date=date(2030, 1, 6)))
    assert result.amount == 82_560
    assert result.warning_ids == ["W1"]


def test_amount_won_is_floor():
    assert amount_won(Decimal("0.5"), 3) == 1
