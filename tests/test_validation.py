from app.rules import Decision, Industry, WeeklyHolidayInput, evaluate
from app.rules.validation import field_errors, missing_fields


def test_all_missing():
    assert missing_fields(WeeklyHolidayInput()) == [
        "hourly_wage",
        "weekly_hours",
        "industry",
        "absent_this_week",
    ]


def test_missing_does_not_calculate():
    result = evaluate(WeeklyHolidayInput(hourly_wage=10_320, weekly_hours=40))
    assert result.decision == Decision.ASK
    assert result.amount is None
    assert result.missing_fields == ["industry", "absent_this_week"]


def test_invalid_values():
    errors = field_errors(
        WeeklyHolidayInput(
            hourly_wage=0,
            weekly_hours="abc",
            industry="mining",
            absent_this_week="no",
        )
    )
    assert errors == {
        "hourly_wage": "not_positive",
        "weekly_hours": "not_number",
        "industry": "unknown_industry",
        "absent_this_week": "not_boolean",
    }


def test_wage_must_be_integer_not_bool():
    assert field_errors(WeeklyHolidayInput(hourly_wage=True))["hourly_wage"] == "not_integer"
    assert field_errors(WeeklyHolidayInput(hourly_wage=10320.5))["hourly_wage"] == "not_integer"


def test_wage_typo_too_large():
    assert field_errors(WeeklyHolidayInput(hourly_wage=103_200_000))["hourly_wage"] == "too_large"


def test_hours_zero_or_negative():
    assert field_errors(WeeklyHolidayInput(weekly_hours=0))["weekly_hours"] == "not_positive"
    assert field_errors(WeeklyHolidayInput(weekly_hours=-5))["weekly_hours"] == "not_positive"


def test_industry_accepts_string_value():
    assert field_errors(WeeklyHolidayInput(industry="manufacturing")) == {}
    assert (
        evaluate(
            WeeklyHolidayInput(
                hourly_wage=10_320,
                weekly_hours=40,
                industry="fishery",
                absent_this_week=False,
            )
        ).decision
        == Decision.CHECK_NEEDED
    )


def test_hours_string_number_accepted():
    assert field_errors(WeeklyHolidayInput(weekly_hours="17.5")) == {}


def test_over_40_is_error_only_outside_small_workplaces():
    assert field_errors(WeeklyHolidayInput(weekly_hours=45))["weekly_hours"] == "over_40"
    assert "weekly_hours" not in field_errors(WeeklyHolidayInput(weekly_hours=45, small_workplace=True))
