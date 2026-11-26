import json

import pytest

from preprocess import notices, raw_store

NOTICE_2026 = """고용노동부고시 제2025–47호
2026년 적용 최저임금 고시
「최저임금법」제10조제1항에 따라 2026년 1월 1일부터 2026년
12월 31일까지 적용되는 최저임금액을 다음과 같이 고시합니다.
2025. 8. 5.
고 용 노 동 부 장 관
1. 최저임금액
결정단위
시 간 급
업 종
모 든 산 업 10,320원
◈ 월 환산액 2,156,880원: 주 소정근로 40시간을 근무할 경우,
3. 최저임금 적용 기간: 2026. 1. 1. ~ 2026. 12. 31."""


def test_register_dedupes_and_verifies(tmp_path):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4 one")
    snap, created = raw_store.register("lsa_en", pdf, root=tmp_path / "raw", snapshot_id="s1")
    assert created and snap.verify()
    again, created = raw_store.register("lsa_en", pdf, root=tmp_path / "raw")
    assert not created and again.snapshot_id == "s1"
    pdf.write_bytes(b"%PDF-1.4 two")
    newer, created = raw_store.register("lsa_en", pdf, root=tmp_path / "raw", snapshot_id="s2")
    assert created and raw_store.latest("lsa_en", tmp_path / "raw").snapshot_id == "s2"
    (newer.pdf).write_bytes(b"%PDF-1.4 tampered")
    assert not newer.verify()


def test_register_rejects_non_pdf(tmp_path):
    bad = tmp_path / "x.pdf"
    bad.write_bytes(b"hello")
    with pytest.raises(ValueError):
        raw_store.register("lsa_en", bad, root=tmp_path / "raw")


def test_parse_wage_notice():
    n = notices.parse(NOTICE_2026)
    assert n.notice_no == "고용노동부고시 제2025-47호"
    assert n.issued == "2025-08-05"
    assert (n.hourly, n.start, n.end) == (10_320, "2026-01-01", "2026-12-31")


def test_check_rates_apply(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    pdf = tmp_path / "n.pdf"
    pdf.write_bytes(b"%PDF-1.4 notice")
    raw_store.register("wage_notice_2026", pdf, root=raw)
    monkeypatch.setattr(notices.pdftext, "pages", lambda path: [NOTICE_2026])
    rates = tmp_path / "rates.json"
    rates.write_text(json.dumps({"minimum_wage": [
        {"hourly": 10320, "start": "2026-01-01", "end": "2026-12-31", "source": "?", "verified": False}
    ]}), encoding="utf-8")
    corpus = {"wage_notice_2026": {"kind": "wage_notice", "role": "reference"}}
    result = notices.check(apply=True, raw_root=raw, rates_path=rates, corpus=corpus)
    assert result[0]["result"] == "일치"
    saved = json.loads(rates.read_text(encoding="utf-8"))["minimum_wage"][0]
    assert saved["verified"] is True and "제2025-47호" in saved["source"]


def test_check_rates_mismatch(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    pdf = tmp_path / "n.pdf"
    pdf.write_bytes(b"%PDF-1.4 notice")
    raw_store.register("wage_notice_2026", pdf, root=raw)
    monkeypatch.setattr(notices.pdftext, "pages", lambda path: [NOTICE_2026])
    rates = tmp_path / "rates.json"
    rates.write_text(json.dumps({"minimum_wage": [
        {"hourly": 10230, "start": "2026-01-01", "end": "2026-12-31", "source": "?"}
    ]}), encoding="utf-8")
    corpus = {"wage_notice_2026": {"kind": "wage_notice", "role": "reference"}}
    result = notices.check(raw_root=raw, rates_path=rates, corpus=corpus)
    assert result[0]["result"].startswith("불일치")


def test_corpus_config_is_valid():
    from preprocess import sources
    corpus = sources.load()
    assert corpus["lsa_en"]["pair"] == "lsa_ko"
    assert {c["role"] for c in corpus.values()} == {"search", "reference"}
