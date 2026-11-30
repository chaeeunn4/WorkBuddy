import json
import logging

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from app.answer.generate import Answer, load_phrases  # noqa: E402
from app.answer.pipeline import Pipeline, Reply  # noqa: E402
from app.answer.sources import Source  # noqa: E402
from app.api.main import create_app  # noqa: E402
from app.calc import slots as S  # noqa: E402

SECRET = "my wage is 12345 won secret-text"


class FakePipeline(Pipeline):
    """라우터·검색·LLM 없이 경로별 Reply를 돌려준다. calculate는 실제 코드."""

    def __init__(self):
        self.phrases = load_phrases()
        self.calls = []

    def ask(self, question, slots=None, route=None, history=None):
        self.calls.append({"question": question, "slots": slots, "route": route, "history": history})
        if route == "CALC" or question.startswith("calc"):
            merged = S.merge(slots, {"hourly_wage": 10320, "weekly_hours": 40})
            from app.calc.reply import confirm_form
            form = confirm_form(merged)
            return Reply("confirm", route="CALC", text=form["intro"], slots=merged, form=form)
        if question.startswith("unsure"):
            return Reply("choices", text=self.phrases["choices"], options=["LABOR_QA", "CALC", "FINANCE_QA"],
                         note="Legal disputes: 1350.")
        if question.startswith("out"):
            return Reply("out", route="OUT_OF_SCOPE", text=self.phrases["out_of_scope"])
        if question.startswith("boom"):
            raise RuntimeError(SECRET)
        src = Source(1, "LSA:55", "Labor Standards Act Art. 55", "Holidays", "text", "한국어", "2026-08-20",
                     "answer_en", "search", 0.81)
        ans = Answer(model="m", status="ok", answer="You get one paid day [1].", used_sources=[1], raw="RAW")
        return Reply("answer", route=route or "LABOR_QA", text=ans.answer, answer=ans, sources=[src])


@pytest.fixture
def client():
    fake = FakePipeline()
    c = TestClient(create_app(lambda: fake), raise_server_exceptions=False)
    c.fake = fake
    return c


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True, "access_required": False}


def test_answer_shape_hides_internal_fields(client):
    r = client.post("/api/chat", json={"message": "  holiday?  "}).json()
    assert r["kind"] == "answer" and r["route"] == "LABOR_QA" and r["cited"] == [1]
    assert r["sources"][0] == {"n": 1, "label": "Labor Standards Act Art. 55", "title": "Holidays", "text": "text",
                               "korean": "한국어", "as_of": "2026-08-20"}
    assert "RAW" not in json.dumps(r) and "score" not in r["sources"][0]
    assert client.fake.calls[-1]["question"] == "holiday?"


def test_choices_have_labels_and_route_override(client):
    r = client.post("/api/chat", json={"message": "unsure"}).json()
    assert r["kind"] == "choices" and [o["route"] for o in r["options"]] == ["LABOR_QA", "CALC", "FINANCE_QA"]
    assert r["options"][1]["label"] == load_phrases()["route_options"]["CALC"]
    r = client.post("/api/chat", json={"message": "money question", "route": "FINANCE_QA"}).json()
    assert client.fake.calls[-1]["route"] == "FINANCE_QA" and r["route"] == "FINANCE_QA"


def test_bad_route_and_message_rejected(client):
    assert client.post("/api/chat", json={"message": "x", "route": "OUT_OF_SCOPE"}).status_code == 422
    assert client.post("/api/chat", json={"message": ""}).status_code == 422
    assert client.post("/api/chat", json={"message": "x" * 1001}).status_code == 422


def test_calc_flow_confirm_then_calculate(client):
    r = client.post("/api/chat", json={"message": "calc please"}).json()
    assert r["kind"] == "confirm" and r["slots"]["hourly_wage"] == {"value": 10320, "status": "extracted"}
    assert len(r["form"]["fields"]) == 11
    # 확인 전 값으로 계산 요청 → 계산기에 들어가지 않음 (ASK)
    r2 = client.post("/api/calc", json={"slots": r["slots"], "form": {}}).json()
    assert r2["result"]["decision"] == "ask" and r2["result"]["amount"] is None
    # 사용자가 확인·보완
    form = {"hourly_wage": 10320, "weekly_hours": 40, "industry": "manufacturing", "absent_this_week": False}
    r3 = client.post("/api/calc", json={"slots": r["slots"], "form": form}).json()
    assert r3["kind"] == "calc" and r3["result"]["decision"] == "calculated"
    assert r3["result"]["amount"] == 82560 and "82,560 won" in r3["text"]
    assert all(v["status"] == "confirmed" for v in r3["slots"].values())


def test_slots_from_browser_are_cleaned(client):
    form = {"hourly_wage": 10320, "weekly_hours": 40, "industry": "manufacturing", "absent_this_week": False}
    bad = {"hourly_wage": {"value": 1, "status": "hacked"}, "evil": {"value": 1, "status": "confirmed"}}
    r = client.post("/api/calc", json={"slots": bad, "form": form}).json()
    assert "evil" not in r["slots"] and r["result"]["amount"] == 82560


def test_error_is_generic_and_not_logged(client, caplog):
    with caplog.at_level(logging.INFO):
        r = client.post("/api/chat", json={"message": "boom " + SECRET})
    assert r.status_code == 503 and r.json() == {"error": load_phrases()["error"]}
    assert SECRET not in caplog.text and "12345" not in caplog.text


def test_pipeline_rejects_unknown_route():
    p = Pipeline.__new__(Pipeline)
    with pytest.raises(ValueError):
        Pipeline.ask(p, "x", route="OUT_OF_SCOPE")


def test_answer_parts_split_notice_and_guide():
    from app.api.serialize import answer_parts
    p = load_phrases()
    low = Answer(model="m", status="ok", answer="", low_evidence=True, general_info="General words.")
    parts = answer_parts(low, "FINANCE_QA", p)
    assert parts["notice"] == p["insufficient"] and parts["general_info"] == "General words."
    assert parts["contact"] == p["contacts"]["FINANCE_QA"] and parts["guide"] is None
    elig = Answer(model="m", status="ok", answer="Yes [1].", eligibility_question=True, eligible="unclear")
    parts = answer_parts(elig, "LABOR_QA", p)
    assert parts["notice"] is None and parts["guide"] == p["eligibility_guide"]
    elig.eligible = "no"
    assert answer_parts(elig, "LABOR_QA", p)["guide"] is None


def test_web_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "WorkBuddy" in r.text
    assert client.get("/app.js").status_code == 200


def test_demo_pipeline_flow():
    from app.api.demo import DemoPipeline
    c = TestClient(create_app(DemoPipeline), raise_server_exceptions=False)
    r = c.post("/api/chat", json={"message": "8 hours a day, 5 days a week, factory, 10320 won. How much?"}).json()
    assert r["kind"] == "confirm" and r["slots"]["weekly_hours"]["value"] == 40
    assert c.post("/api/chat", json={"message": "Can I sue my boss?"}).json()["kind"] == "out"


def test_history_is_validated_and_passed(client):
    h = [{"role": "user", "text": "How much?"}, {"role": "bot", "text": "82,560 won."}]
    r = client.post("/api/chat", json={"message": "holiday?", "history": h})
    assert r.status_code == 200 and client.fake.calls[-1]["history"] == h
    assert client.post("/api/chat", json={"message": "x", "history": [{"role": "system", "text": "hi"}]}).status_code == 422
    assert client.post("/api/chat", json={"message": "x", "history": [h[0]] * 13}).status_code == 422
