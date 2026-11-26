import json

from preprocess import curated, settings

# 실제 별표 PDF에서 뽑은 텍스트의 모양 (표 칸 때문에 줄이 끊기고, '부/터' 사이에 장 이름이 낌)
ANNEX1 = """■ 근로기준법 시행령 [별표 1] <개정 2018. 6. 29.>
상시 4명 이하의 근로자를 사용하는 사업 또는 사업장에 적용하는 법 규정(제7조 관련)
제1장 총 칙 제1조부터 제13조까지의 규정
제15조, 제17조, 제18조, 제19조제1항, 제20조부
제2장 근로계약 터 제22조까지의 규정, 제23조제2항, 제26조, 제
35조부터 제42조까지의 규정
제43조부터 제45조까지의 규정, 제47조부터 제49
제3장 임금
조까지의 규정
제4장 근로시간과 휴식 제54조, 제55조제1항, 제63조"""

ANNEX2 = """■ 근로기준법 시행령 [별표 2] <개정 2021. 10. 14.>
2. 임금의 계산
나. 단시간근로자의 1일 소정근로시간 수는 4주 동안의 소정근로시간을 그 기간의 통상 근로
자의 총 소정근로일 수로 나눈 시간 수로 한다."""

CONFIG = {
    "annexes": {"annex_1": {"title_en": "Annex 1", "revised": "2018-06-29"},
                "annex_2": {"title_en": "Annex 2", "revised": "2021-10-14"}},
    "notes": [
        {"id": "A1", "source": "annex_1", "item": "제4장", "topic": "working_hours", "title": "t",
         "text": "Article 55(1) applies.", "source_ko": "제55조제1항",
         "checks": {"contains": ["제55조제1항"], "listed": [21, 48, 55], "not_listed": [50, 56, 60]},
         "related_conditions": ["R9"]},
        {"id": "B1", "source": "annex_2", "item": "2. 나", "topic": "wages", "title": "t",
         "text": "daily hours = ...",
         "source_ko": "나. 단시간근로자의 1일 소정근로시간 수는 4주 동안의 소정근로시간을 그 기간의 "
                      "통상 근로자의 총 소정근로일 수로 나눈 시간 수로 한다."},
    ],
    "reviewed_by": None,
    "reviewed_at": None,
}


def test_listed_articles_expands_broken_ranges():
    found = curated.listed_articles(ANNEX1)
    assert {1, 13, 20, 21, 22, 35, 42, 47, 48, 49, 54, 55, 63} <= found
    assert not {14, 16, 46, 50, 53, 56, 60} & found


def test_notes_pass_against_source_ignoring_spaces():
    docs, report = curated.assemble(CONFIG, {"annex_1": ANNEX1, "annex_2": ANNEX2})
    assert report["failed"] == [] and len(docs) == 2
    b1 = next(d for d in docs if d["doc_key"] == "NOTE:B1")
    assert b1["status"] == "unreviewed" and b1["translation"] == "unofficial"
    assert b1["as_of"] == "2021-10-14" and b1["kind"] == "note" and b1["topic"] == "wages"
    assert b1["pair"]["text"].startswith("나. 단시간근로자")


def test_reviewed_notes_become_curated():
    cfg = {**CONFIG, "reviewed_by": "이채은", "reviewed_at": "2026-11-27"}
    docs, _ = curated.assemble(cfg, {"annex_1": ANNEX1, "annex_2": ANNEX2})
    assert {d["status"] for d in docs} == {"curated"}


def test_changed_source_fails_and_is_not_exported():
    changed = ANNEX2.replace("4주 동안", "2주 동안")
    docs, report = curated.assemble(CONFIG, {"annex_1": ANNEX1, "annex_2": changed})
    assert report["failed"] == ["B1"] and [d["doc_key"] for d in docs] == ["NOTE:A1"]


def test_listed_check_catches_article_added_to_annex():
    added = ANNEX1.replace("제54조, 제55조제1항", "제50조, 제54조, 제55조제1항")
    _, report = curated.assemble(CONFIG, {"annex_1": added, "annex_2": ANNEX2})
    a1 = next(r for r in report["notes"] if r["id"] == "A1")
    assert a1["errors"] == ["목록에 있음(없어야 함): 제50조"]


def test_revised_date_mismatch_and_missing_annex():
    newer = ANNEX1.replace("<개정 2018. 6. 29.>", "<개정 2027. 1. 1.>")
    _, report = curated.assemble(CONFIG, {"annex_1": newer, "annex_2": None})
    errors = {r["id"]: r["errors"] for r in report["notes"]}
    assert errors["A1"] == ["개정일 불일치: 기대 2018-06-29, 원문 2027-01-01"]
    assert errors["B1"] == ["annex_2 미등록"]


def test_repository_notes_config_is_consistent():
    cfg = json.loads((settings.REFERENCE / "curated_notes.json").read_text(encoding="utf-8"))
    policy = json.loads((settings.REFERENCE / "scope_policy.json").read_text(encoding="utf-8"))
    answer = set(policy["routes"]["LABOR_QA"]["answer_topics"])
    conditions = {c["id"] for c in json.loads(
        (settings.REFERENCE / "conditions.json").read_text(encoding="utf-8"))["conditions"]}
    ids = [n["id"] for n in cfg["notes"]]
    assert len(ids) == len(set(ids))
    for n in cfg["notes"]:
        assert n["source"] in cfg["annexes"]
        assert n["topic"] in answer, n["id"]                     # 범위 밖 주제는 정리하지 않음
        assert set(n.get("related_conditions", [])) <= conditions, n["id"]
    assert {"curated", "unreviewed"} <= set(policy["status"])
