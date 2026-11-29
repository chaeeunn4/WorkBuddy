import string

from app.rules.conditions import load_conditions
from app.rules.rates import load_rates

EXPECTED_IDS = {"C0", "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "M1", "W1"}


def test_condition_ids():
    assert set(load_conditions()) == EXPECTED_IDS


def test_every_condition_has_explanation_and_as_of():
    for cond in load_conditions().values():
        assert cond.explanation_en.strip()
        assert cond.as_of


def test_explanations_have_only_known_placeholders():
    allowed = {
        "weekly_hours", "paid_hours", "hourly_wage", "amount",
        "year", "minimum_wage", "reference_date",
    }
    for cond in load_conditions().values():
        names = {f for _, f, _, _ in string.Formatter().parse(cond.explanation_en) if f}
        assert names <= allowed, cond.id


def test_rates_do_not_overlap_and_are_sorted():
    rates = load_rates()
    assert [r.hourly for r in rates] == [10_320, 10_700]
    for a, b in zip(rates, rates[1:]):
        assert a.end < b.start
