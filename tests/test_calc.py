import json
from decimal import Decimal

from app.answer.llm import ChatResult, LLMError
from app.calc import evaluate, slots as S
from app.calc.extract import FIELDS, derive, extract, normalize, parse_extraction, system_prompt, to_number
from app.calc.reply import confirm_form, load_phrases, render
from app.rules import Decision, evaluate as calculate
from app.rules.conditions import load_conditions


def fake(*contents):
    calls = list(contents)

    def chat_fn(model, messages, max_tokens=0):
        c = calls.pop(0)
        if isinstance(c, Exception):
            raise c
        return ChatResult(c, 100, 20, 50, 0.01, "stop")
    return chat_fn


# ── 정규화·곱셈 ─────────────────────────────

def test_to_number():
    assert to_number(10320) == Decimal(10320)
    assert to_number("10,320 won") == Decimal(10320)
    assert to_number(5.5) == Decimal("5.5")
    assert to_number(True) is None and to_number(None) is None and to_number(0) is None and to_number("n/a") is None


def test_normalize_drops_unknown_and_bad_values():
    v = normalize({"hourly_wage": "10,320", "industry": "Factory", "absent_this_week": "no",
                   "small_workplace": None, "weekly_hours": -3, "extra": 1})
    assert v == {"hourly_wage": 10320, "absent_this_week": False}
    assert isinstance(v["hourly_wage"], int)
    assert "hourly_wage" not in normalize({"hourly_wage": 10320.5})


def test_derive_multiplies_only_when_weekly_missing():
    values, derived, conflicts = derive({"hours_per_day": Decimal("5.5"), "days_per_week": Decimal(3)})
    assert values["weekly_hours"] == Decimal("16.5") and derived == ["weekly_hours"] and conflicts == []
    values, derived, conflicts = derive({"hours_per_day": Decimal(8), "days_per_week": Decimal(5),
                                         "weekly_hours": Decimal(35)})
    assert values["weekly_hours"] == Decimal(35) and derived == [] and conflicts == ["weekly_hours"]


def test_prompt_lists_all_industries_and_keys():
    p = system_prompt()
    for f in FIELDS:
        assert f'"{f}"' in p
    assert "fishery" in p and "{" in p


# ── 추출 호출 ─────────────────────────────

def test_extract_ok_and_retry_once():
    body = json.dumps({"hourly_wage": 10320, "hours_per_day": 8, "days_per_week": 4, "weekly_hours": None,
                       "industry": "manufacturing", "absent_this_week": False})
    e = extract("x", chat_fn=fake("not json", body))
    assert e.status == "ok" and e.values["weekly_hours"] == Decimal(32)
    assert e.input_tokens == 200 and e.derived == ["weekly_hours"]
    d = e.as_dict()
    assert d["values"]["weekly_hours"] == 32 and json.dumps(d)


def test_extract_format_error_and_llm_error():
    e = extract("x", chat_fn=fake("nope", "still nope"))
    assert e.status == "format_error" and "finish_reason" in e.error
    e = extract("x", chat_fn=fake(LLMError("down")))
    assert e.status == "error"


# ── 슬롯: 확인된 값만 계산기로 ─────────────────

def test_extracted_values_never_reach_calculator():
    s = S.merge({}, {"hourly_wage": 10320, "weekly_hours": Decimal(40), "industry": "manufacturing",
                     "absent_this_week": False})
    assert S.pending(s) == ["hourly_wage", "weekly_hours", "industry", "absent_this_week"]
    inp = S.to_input(s)
    assert inp.hourly_wage is None and inp.weekly_hours is None and inp.industry is None
    assert calculate(inp).decision == Decision.ASK


def test_confirm_uses_user_edits():
    s = S.merge({}, {"hourly_wage": 10320, "weekly_hours": 40})
    s = S.confirm(s, {"hourly_wage": 11000, "weekly_hours": 40, "industry": "service", "absent_this_week": False})
    assert S.confirmed_values(s) == {"hourly_wage": 11000, "weekly_hours": 40, "industry": "service",
                                     "absent_this_week": False}
    r = calculate(S.to_input(s))
    assert r.decision == Decision.CALCULATED and r.amount == 88000


def test_merge_keeps_confirmed_unless_changed_and_null_never_erases():
    s = S.confirm({}, {"hourly_wage": 10320, "weekly_hours": 40})
    s = S.merge(s, {"hourly_wage": 10320, "weekly_hours": None, "industry": "service"})
    assert s["hourly_wage"]["status"] == S.CONFIRMED and s["weekly_hours"]["status"] == S.CONFIRMED
    s = S.merge(s, {"hourly_wage": 10500})
    assert s["hourly_wage"] == {"value": 10500, "status": S.EXTRACTED}
    assert "hourly_wage" not in S.confirmed_values(s)


def test_confirm_blank_field_removes_it():
    s = S.confirm({}, {"hourly_wage": 10320, "weekly_hours": 40})
    s = S.confirm(s, {"weekly_hours": ""})
    assert "weekly_hours" not in s and s["hourly_wage"]["status"] == S.CONFIRMED


def test_browser_slots_are_cleaned():
    bad = {"hourly_wage": {"value": "10,320", "status": "confirmed"},
           "weekly_hours": {"value": 40, "status": "trusted"},
           "evil": {"value": 1, "status": "confirmed"},
           "industry": {"value": "spaceship", "status": "confirmed"}}
    assert S.confirmed_values(bad) == {"hourly_wage": 10320}


def test_slots_are_json_serializable():
    s = S.merge({}, {"weekly_hours": Decimal("16.5"), "small_workplace": True})
    assert json.loads(json.dumps(s))["weekly_hours"]["value"] == 16.5
    assert S.to_input(S.confirm(s, {"weekly_hours": 16.5})).weekly_hours == Decimal("16.5")


# ── 답변 글 (템플릿) ─────────────────────────

def test_render_ask_lists_missing_fields():
    text = render(calculate(S.to_input(S.confirm({}, {"weekly_hours": 40}))))
    p = load_phrases()
    assert p["labels"]["hourly_wage"] in text and p["labels"]["industry"] in text


def test_render_calculated_matches_amount():
    s = S.confirm({}, {"hourly_wage": 10320, "weekly_hours": 30, "industry": "manufacturing",
                       "absent_this_week": False})
    r = calculate(S.to_input(s))
    text = render(r)
    assert f"{r.amount:,} won" in text


def test_render_check_needed_uses_condition_text():
    s = S.confirm({}, {"hourly_wage": 10320, "weekly_hours": 40, "industry": "fishery", "absent_this_week": False})
    r = calculate(S.to_input(s))
    assert r.decision == Decision.CHECK_NEEDED
    assert load_conditions()["R3"].explanation_en in render(r)


def test_confirm_form_has_every_field():
    form = confirm_form(S.merge({}, {"hourly_wage": 10320}))
    assert [f["name"] for f in form["fields"]] == list(FIELDS)
    assert form["fields"][0]["status"] == S.EXTRACTED and len(form["industries"]) == 8


# ── 평가 ─────────────────────────────────

def test_compare_verdicts():
    gold = {"hourly_wage": 10320, "weekly_hours": 40, "absent_this_week": False}
    pred = {"weekly_hours": Decimal(40), "industry": "manufacturing", "absent_this_week": False,
            "small_workplace": False, "monthly_salary": True}
    v = evaluate.compare(gold, pred)
    assert v["hourly_wage"] == "miss"
    assert v["weekly_hours"] == "ok" and v["absent_this_week"] == "ok"
    assert v["industry"] == "false_fill"
    assert v["small_workplace"] == "ok"                       # 플래그: null ≡ false
    assert v["monthly_salary"] == "false_fill"
    assert evaluate.compare({"hourly_wage": 10320}, {"hourly_wage": 9500})["hourly_wage"] == "false_fill"
    assert evaluate.compare({"absent_this_week": False}, {})["absent_this_week"] == "miss"
    assert evaluate.compare({}, {"absent_this_week": False})["absent_this_week"] == "false_fill"


def test_x_sets_are_valid():
    dev, test = evaluate.load_questions("dev"), evaluate.load_questions("test")
    assert len(dev) == 8 and len(test) == 12
    ids = [q["id"] for q in dev + test]
    assert sorted(ids) == [f"X{i:02d}" for i in range(1, 21)]
    for q in dev + test:
        assert set(q["gold"]) <= set(FIELDS)
        if "hours_per_day" in q["gold"]:
            assert Decimal(str(q["gold"]["hours_per_day"])) * q["gold"]["days_per_week"] == \
                Decimal(str(q["gold"]["weekly_hours"]))


def test_run_and_metrics_with_perfect_fake():
    qs = evaluate.load_questions("dev")
    gold = {q["text"]: q["gold"] for q in qs}

    def ext(text, model):
        g = dict(gold[text])
        if "hours_per_day" in g:
            g.pop("weekly_hours")                              # 모델은 곱하지 않는다 → 코드가 곱함
        return parse_extraction(json.dumps(g), model)

    rows = evaluate.run("fake", qs, workers=1, ext=ext)
    m = evaluate.metrics(qs, rows)
    assert m["field_accuracy"] == 1.0 and m["false_fill"] == 0 and m["all_correct"] == 8 and m["pass"]
    md = evaluate.render_markdown({"fake": {"metrics": m, "rows": rows}}, {"set": "dev", "questions": 8})
    assert "| fake | 100.0% | 0 | 0 | 8/8" in md


def test_metrics_counts_format_error_as_wrong():
    qs = evaluate.load_questions("dev")[:1]
    rows = evaluate.run("fake", qs, workers=1, ext=lambda text, model: parse_extraction("nope", model))
    m = evaluate.metrics(qs, rows)
    assert m["field_accuracy"] == 0 and m["format_error"] == 1 and not m["pass"]
