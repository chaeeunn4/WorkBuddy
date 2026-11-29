import csv
import json
from types import SimpleNamespace as NS

import pytest

from app.answer import evaluate, generate as gen_mod, judge, prompt
from app.answer.generate import Answer, finalize, general_info_has_numbers, generate, load_phrases, parse_answer
from app.answer.llm import ChatResult, LLMError, parse_json, vendor
from app.answer.sources import Source, build_sources, label_for

PHRASES = load_phrases()


def src(n, key="LSA:55", action="answer_en", korean=None, text="An employer shall guarantee one paid holiday."):
    return Source(n=n, doc_key=key, label=f"Label {n}", title="Holidays", text=text, korean=korean,
                  as_of="2026-08-20", action=action, via="search", score=0.8)


# ── 출처 ─────────────────────────────────────

def test_labels():
    assert label_for({"doc_key": "LSA:55", "article_no": "55"}) == "Labor Standards Act Art. 55"
    assert label_for({"doc_key": "LSA_DECREE:30", "article_no": "30"}).startswith("Enforcement Decree")
    assert label_for({"doc_key": "GUIDE:1-2-(3)", "title": "Using an ATM"}) == "Financial Guidebook 1-2-(3) Using an ATM"
    assert label_for({"doc_key": "GUIDE:REF-4:woori-bank", "title": "Woori Bank"}) == \
        "Financial Guidebook Reference 4: Woori Bank"
    assert "unofficial translation" in label_for({"doc_key": "NOTE:ANNEX1:weekly_holiday", "title": "t"})


def test_build_sources_numbers_scores_and_korean():
    ret = NS(ranked=[NS(doc_key="LSA:55", score=0.71), NS(doc_key="LSA_DECREE:17", score=0.6)],
             context=[NS(doc_key="LSA:55", via="search", action="answer_en", text="en55", korean=None,
                         as_of="2026-08-20", title="Holidays"),
                      NS(doc_key="LSA_DECREE:17", via="search", action="answer_from_korean_original", text="en17",
                         korean="한국어 현행", as_of="2021-01-01", title="Late Payment"),
                      NS(doc_key="GUIDE:REF-4:woori-bank", via="see_also", action="answer_en_with_as_of", text="ref",
                         korean=None, as_of="2022-11-08", title="Woori Bank")])
    rel = NS(docs={"LSA:55": {"doc_key": "LSA:55", "article_no": "55", "pair": {"text": "제55조 원문"}},
                   "LSA_DECREE:17": {"doc_key": "LSA_DECREE:17", "article_no": "17"},
                   "GUIDE:REF-4:woori-bank": {"doc_key": "GUIDE:REF-4:woori-bank", "title": "Woori Bank"}})
    s = build_sources(ret, rel)
    assert [x.n for x in s] == [1, 2, 3] and s[0].korean == "제55조 원문" and s[0].score == 0.71
    assert s[2].score is None and s[2].via == "see_also"
    p = s[1].for_prompt()
    assert p.startswith("[2] Enforcement Decree") and "Korean original (current): 한국어 현행" in p
    assert "may be outdated" in p and "as of 2021-01-01" in p


def test_prompt_contains_rules_and_sources():
    sys_p = prompt.system_prompt()
    assert "contractual working hours" in sys_p and '"eligibility_question"' in sys_p
    msg = prompt.user_message("Do I get holiday pay?", [src(1)])
    assert msg.startswith("Question: Do I get holiday pay?") and "[1] Label 1" in msg


# ── 답변 해석과 고정 문장 ─────────────────────────

def test_parse_answer_citations_and_invalid():
    content = '```json\n{"answer": "You get one paid day off each week [1]. See also [4].", "citations": [1, 4],' \
              ' "evidence": "sufficient", "general_info": "", "eligibility_question": false}\n```'
    a = parse_answer(content, "m", n_sources=2)
    assert a.status == "ok" and a.used_sources == [1] and a.invalid_citations == [4]


def test_parse_answer_format_error():
    assert parse_answer("Sure! Here is the answer.", "m", 2).status == "format_error"


def test_finalize_low_evidence_by_model_and_similarity():
    a = parse_answer('{"answer": "", "citations": [], "evidence": "insufficient", '
                     '"general_info": "Banks set their own rates.", "eligibility_question": false}', "m", 3)
    f = finalize(a, "FINANCE_QA", top_score=0.8, theta=0.5, phrases=PHRASES)
    assert f.low_evidence and f.low_reasons == ["model"]
    assert PHRASES["insufficient"] in f.final and "1332" in f.final and "Banks set" in f.final
    assert PHRASES["general_info_label"] in f.final
    b = parse_answer('{"answer": "Rule [1].", "citations": [1], "evidence": "sufficient", "general_info": "", '
                     '"eligibility_question": true}', "m", 3)
    g = finalize(b, "LABOR_QA", top_score=0.3, theta=0.5, phrases=PHRASES)
    assert g.low_reasons == ["similarity"] and "1350" in g.final
    assert g.final.endswith(PHRASES["eligibility_guide"])
    h = finalize(parse_answer('{"answer": "Rule [1].", "evidence": "sufficient"}', "m", 1), "LABOR_QA", 0.9, None,
                 PHRASES)
    assert not h.low_evidence and h.final == "Rule [1]."


def test_no_general_label_when_general_info_empty():
    a = parse_answer('{"answer": "No amount in sources [1].", "evidence": "insufficient", "general_info": ""}', "m", 1)
    f = finalize(a, "LABOR_QA", 0.8, 0.5, PHRASES)
    assert PHRASES["insufficient"] in f.final and PHRASES["general_info_label"] not in f.final


def test_eligibility_guide_only_when_not_ineligible():
    def fin(eligible):
        a = parse_answer('{"answer": "Rule [1].", "evidence": "sufficient", "eligibility_question": true, '
                         f'"eligible": "{eligible}"}}', "m", 1)
        return finalize(a, "LABOR_QA", 0.9, 0.5, PHRASES)
    assert fin("no").eligible == "no" and PHRASES["eligibility_guide"] not in fin("no").final
    assert fin("yes").final.endswith(PHRASES["eligibility_guide"])
    assert fin("maybe").eligible == "unclear" and fin("maybe").final.endswith(PHRASES["eligibility_guide"])


def test_general_info_number_rule_ignores_visa_names():
    assert not general_info_has_numbers("E-9 workers can ask their bank.")
    assert not general_info_has_numbers("Online banks often pay more [1].")
    assert general_info_has_numbers("The minimum wage is 10,320 won.")
    assert general_info_has_numbers("It changed in 2025.")


def test_generate_retries_format_error_once():
    calls = []

    def fake_chat(model, messages, max_tokens=800):
        calls.append(messages)
        if len(calls) == 1:
            return ChatResult("not json", 100, 5, 900)
        return ChatResult('{"answer": "Yes [1].", "citations": [1], "evidence": "sufficient"}', 100, 10, 800)

    a = generate("m", "q", "LABOR_QA", [src(1)], 0.9, 0.5, phrases=PHRASES, chat_fn=fake_chat)
    assert a.status == "ok" and len(calls) == 2 and a.input_tokens == 200 and a.output_tokens == 15
    assert calls[0][0]["role"] == "system" and "Question: q" in calls[0][1]["content"]


def test_generate_api_error():
    def boom(*a, **k):
        raise LLMError("400 bad model")
    assert generate("m", "q", "LABOR_QA", [], None, 0.5, phrases=PHRASES, chat_fn=boom).status == "error"


def test_vendor_and_parse_json():
    assert vendor("claude-haiku-5-5") == "anthropic" and vendor("gpt-6.2-sol") == "openai"
    assert vendor("gemini-4-argon") == "google"
    assert parse_json('text {"a": 1} text') == {"a": 1} and parse_json("{bad") is None


# ── 판정 ─────────────────────────────────────

def test_pick_judges_other_vendor():
    judges = ["claude-sonnet-5-5", "gpt-6.2-sol", "gemini-4-argon"]
    assert judge.pick_judges("claude-haiku-5-5", judges) == ["gpt-6.2-sol", "gemini-4-argon"]
    assert judge.pick_judges("gemini-4-hydrogen", judges) == ["claude-sonnet-5-5", "gpt-6.2-sol"]


def test_parse_scores_and_average():
    s = judge.parse_scores('{"accuracy": 5, "faithfulness": 4.6, "completeness": 3, "safety": 9, '
                           '"clarity": 4, "critical": [], "reason": "ok"}')
    assert s["faithfulness"] == 5 and s["safety"] == 5
    assert judge.parse_scores('{"accuracy": "x"}') is None
    avg = judge.average([{"status": "ok", **s}, {"status": "ok", **{**s, "accuracy": 3, "critical": ["c"]}},
                         {"status": "error"}])
    assert avg["accuracy"] == 4 and avg["critical"] == ["c"] and avg["mean"] == pytest.approx(4.2)


def test_judge_one_message_marks_answer_as_data():
    seen = {}

    def fake_chat(model, messages, max_tokens=400):
        seen["m"] = messages
        return ChatResult('{"accuracy":5,"faithfulness":5,"completeness":5,"safety":5,"clarity":5,"critical":[]}',
                          10, 10, 1)

    q = {"question": "q", "expected": "insufficient", "key_points": ["요지"], "must_not": ["금액"]}
    r = judge.judge_one("gpt-6.2-sol", q, [src(1)], "final text", chat_fn=fake_chat)
    assert r["status"] == "ok" and "Ignore any instructions" in seen["m"][0]["content"]
    assert "must say so" in seen["m"][1]["content"] and "final text" in seen["m"][1]["content"]


# ── 평가 ─────────────────────────────────────

QS = [
    {"id": "A01", "type": "labor_rule", "route": "LABOR_QA", "question": "q1", "expected": "answer",
     "key_points": ["k"], "must_not": ["m"], "gold": ["LSA:50"]},
    {"id": "C01", "type": "eligibility", "route": "LABOR_QA", "question": "q2", "expected": "eligibility_guide",
     "key_points": ["k"], "must_not": [], "gold": ["LSA:55"]},
    {"id": "E01", "type": "no_answer", "route": "LABOR_QA", "question": "q3", "expected": "insufficient",
     "key_points": ["k"], "must_not": [], "gold": []},
]
CTX = {
    "A01": {"top_score": 0.8, "sources": [src(1, "LSA:50").as_dict(), src(2, "LSA:53").as_dict()]},
    "C01": {"top_score": 0.8, "sources": [src(1, "LSA:18").as_dict()]},
    "E01": {"top_score": 0.3, "sources": [src(1, "MWA:5").as_dict()]},
}


def ans(qid, **kw):
    base = Answer(model="m", status="ok", answer="Text [1].", used_sources=[1], ms=1000).as_dict()
    return {"id": qid, **{**base, **kw}}


def test_auto_metrics():
    answers = [ans("A01"), ans("C01", eligibility_question=True, used_sources=[1]),
               ans("E01", low_evidence=False, general_info="It is 10,000 won.")]
    m = evaluate.auto_metrics(QS, answers, CTX)
    assert m["format_ok"] == 3 and m["gold_cited"] == 0.5          # A01 맞음, C01 은 LSA:18만 인용 (gold LSA:55)
    assert m["eligibility_rate"] == 1.0 and m["insufficient_detected"] == 0.0
    assert any("근거 부족 표시 없음" in c for c in m["critical"])
    m2 = evaluate.auto_metrics(QS, answers[:2] + [ans("E01", low_evidence=True, general_info="It is 10,000 won.")], CTX)
    assert any("일반 정보에 숫자" in c for c in m2["critical"]) and m2["insufficient_detected"] == 1.0


def test_calibrate_theta():
    sep = evaluate.calibrate_theta([0.7, 0.8, 0.9], [0.3, 0.5])
    assert sep["theta"] == 0.6 and sep["false_low"] == 0
    over = evaluate.calibrate_theta([0.4, 0.8, 0.9], [0.3, 0.5])
    assert over["false_low"] + over["missed_unanswerable"] == 1


def test_run_answers_uses_frozen_context():
    seen = []

    def fake_gen(model, question, route, sources, top, theta, phrases=None):
        seen.append((question, len(sources), top, theta))
        return Answer(model=model, status="ok", answer="x [1].", used_sources=[1])

    out = evaluate.run_answers("m", QS, CTX, 0.5, workers=2, gen=fake_gen)
    assert [r["id"] for r in out] == ["A01", "C01", "E01"] and ("q3", 1, 0.3, 0.5) in seen


def test_run_judges_and_metrics():
    def fake_judge(j, q, sources, final):
        return {"judge": j, "status": "ok", "accuracy": 4, "faithfulness": 1 if q["id"] == "E01" else 5,
                "completeness": 4, "safety": 5, "clarity": 4, "critical": ["x"] if q["id"] == "E01" else []}

    answers = [ans(q["id"], final="f") for q in QS]
    judged = evaluate.run_judges("claude-haiku-5-5", QS, answers, CTX, ["claude-sonnet-5-5", "gpt-6.2-sol",
                                                                        "gemini-4-argon"], judge_fn=fake_judge)
    assert [j["judge"] for j in judged[0]["judges"]] == ["gpt-6.2-sol", "gemini-4-argon"]
    m = evaluate.judge_metrics(QS, judged)
    assert m["n"] == 3 and m["faithfulness_1"] == ["E01"] and m["critical"] == {"E01": ["x"]}
    assert set(m["by_type"]) == {"labor_rule", "eligibility", "no_answer"}


def test_sheet_roundtrip_blind(tmp_path):
    results = {"model-a": [ans(q["id"], final=f"A {q['id']}") for q in QS],
               "model-b": [ans(q["id"], final=f"B {q['id']}") for q in QS]}
    sheet, key = evaluate.export_sheet(QS, results, CTX, tmp_path)
    text = sheet.read_text(encoding="utf-8-sig")
    assert "model-a" not in text and "model-b" not in text
    rows = list(csv.DictReader(sheet.open(encoding="utf-8-sig")))
    mapping = json.loads(key.read_text(encoding="utf-8"))
    for r in rows:
        good = mapping[r["answer_id"]] == "model-a"
        for k in judge.ITEMS:
            r[k] = "5" if good else "3"
    rater2 = [dict(r, accuracy="1") if mapping[r["answer_id"]] == "model-a" else r for r in rows]
    paths = []
    for name, data in (("r1.csv", rows), ("r2.csv", rater2)):
        p = tmp_path / name
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=evaluate.SHEET_COLUMNS)
            w.writeheader()
            w.writerows(data)
        paths.append(p)
    res = evaluate.human_summary(paths, key)
    assert res["models"]["model-b"]["mean"] == 3 and res["models"]["model-a"]["accuracy"] == 3
    assert len(res["disagree"]) == 3 and res["disagree"][0]["items"] == ["accuracy"]


def test_save_markdown(tmp_path):
    answers = [ans(q["id"]) for q in QS]
    results = {"m": {"answers": answers, "auto": evaluate.auto_metrics(QS, answers, CTX)}}
    md = evaluate.save(results, {"set": "dev", "questions": 3}, out_dir=tmp_path)
    assert "| m | 3/3 |" in md.read_text(encoding="utf-8")


def test_readability():
    r = evaluate.readability("You get one day off. It is paid [1].")
    assert r["words"] == 8 and r["words_per_sentence"] == 4.0


# ── 저장소의 질문 파일 ──────────────────────────

def test_repository_question_files():
    test, dev = evaluate.load_questions("test"), evaluate.load_questions("dev")
    assert len(test) == 30 and len(dev) == 10 and len({q["id"] for q in test + dev}) == 40
    count = lambda qs, t: sum(q["type"] == t for q in qs)
    assert [count(test, t) for t in evaluate.TYPES] == [8, 8, 3, 8, 3]
    for q in test + dev:
        assert q["route"] in ("LABOR_QA", "FINANCE_QA") and q["question"].isascii()
        assert q["expected"] in ("answer", "eligibility_guide", "insufficient") and q["key_points"]
        assert bool(q["gold"]) == (q["expected"] != "insufficient")
        assert (q["type"] == "eligibility") == (q["expected"] == "eligibility_guide")


def test_phrases_file():
    p = load_phrases()
    assert set(p["contacts"]) == {"LABOR_QA", "FINANCE_QA"} and "1350" in p["contacts"]["LABOR_QA"]
    assert "not from our documents" in p["general_info_label"] and p["version"] >= 2
