import json

from preprocess import raw_store
from preprocess.statutes import build, compare, parse_en, parse_ko
from tests.statute_fixtures import EN_PAGES, KO_PAGES

CORPUS = {
    "lsa_en": {"kind": "statute_en", "role": "search", "law": "LSA", "title": "Labor Standards Act",
               "pair": "lsa_ko"},
    "lsa_ko": {"kind": "statute_ko", "role": "reference", "law": "LSA", "title": "근로기준법"},
    "mwa_en": {"kind": "statute_en", "role": "search", "law": "MWA", "title": "Minimum Wage Act"},
}
TOPICS = {"LSA": {"chapters": {"1": "general", "4": "working_hours"},
                  "articles": {"7-2": "wages"}, "default": "other"}}


def fake_parser(kind, pdf):
    name = pdf.parent.parent.name
    return parse_en.parse(EN_PAGES) if name == "lsa_en" else parse_ko.parse(KO_PAGES)


def register_all(tmp_path, names=("lsa_en", "lsa_ko")):
    raw = tmp_path / "raw"
    for name in names:
        pdf = tmp_path / f"{name}.pdf"
        pdf.write_bytes(b"%PDF-1.4 " + name.encode())
        raw_store.register(name, pdf, root=raw)
    return raw


def run(tmp_path, names=("lsa_en", "lsa_ko")):
    raw = register_all(tmp_path, names)
    out = tmp_path / "out"
    report = build.build(corpus=CORPUS, raw_root=raw, out_dir=out, topic_table=TOPICS,
                         parser=fake_parser)
    docs = {json.loads(line)["doc_key"]: json.loads(line)
            for line in (out / "documents.jsonl").read_text(encoding="utf-8").splitlines()}
    return report, docs, out


def test_status_per_article(tmp_path):
    _, docs, _ = run(tmp_path)
    assert docs["LSA:55"]["status"] == "ok"
    assert docs["LSA:56"]["status"] == "deleted"
    assert docs["LSA:76-2"]["status"] == "unmatched"


def test_topic_override_and_chapter_default(tmp_path):
    _, docs, _ = run(tmp_path)
    assert docs["LSA:7-2"]["topic"] == "wages"
    assert docs["LSA:55"]["topic"] == "working_hours"
    assert docs["LSA:1"]["topic"] == "general"


def test_pair_text_attached(tmp_path):
    _, docs, _ = run(tmp_path)
    pair = docs["LSA:55"]["pair"]
    assert pair["title"] == "휴일" and pair["enforcement_date"] == "2026-10-08"
    assert docs["LSA:55"]["role"] == "search" and docs["LSA:55"]["as_of"] == "2026-08-20"


def test_reports_written_and_unregistered_listed(tmp_path):
    report, _, out = run(tmp_path)
    assert report["not_registered"] == ["mwa_en"]
    assert (out / "report.md").read_text(encoding="utf-8").startswith("# 법령 전처리 보고서")
    ref = (out / "reference_ko.jsonl").read_text(encoding="utf-8")
    assert '"doc_key": "LSA:54@2026-12-10"' in ref


def test_compare_rules():
    en = parse_en.parse(EN_PAGES)
    ko = parse_ko.parse(KO_PAGES)
    en_55 = en.by_no()["55"]
    assert compare.decide(en_55, en.enforcement_date, ko)[0] == "ok"
    assert compare.decide(en_55, en.enforcement_date, None)[0] == "unverified"

    class Art:  # 영문판에 없는 54·60·116조를 흉내 냄
        def __init__(self, no):
            self.no, self.deleted = no, False

    assert compare.decide(Art("54"), "2026-08-20", ko)[0] == "amended_pending"
    status, detail = compare.decide(Art("60"), "2026-08-20", ko)
    assert status == "stale" and "2026-09-01" in detail["reason"]
    status, detail = compare.decide(Art("116"), "2026-08-20", ko)
    assert status == "amended_pending" and detail["pending_scope"] == "partial"
