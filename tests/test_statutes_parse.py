from preprocess.statutes import parse_en, parse_ko
from tests.statute_fixtures import EN_PAGES, KO_PAGES


def en():
    return parse_en.parse(EN_PAGES)


def ko():
    return parse_ko.parse(KO_PAGES)


# ── 영문 ─────────────────────────────────────

def test_en_header_values():
    s = en()
    assert s.title == "LABOR STANDARDS ACT"
    assert s.enforcement_date == "2026-08-20"
    assert s.number == "Act No.21373"
    assert s.warnings == []


def test_en_article_numbers_and_chapters():
    arts = en().by_no()
    assert list(arts) == ["1", "7-2", "55", "56", "76-2"]
    assert arts["55"].chapter_no == "4"
    assert arts["55"].chapter_title == "WORK HOURS AND RECESS"
    assert arts["76-2"].chapter_no == "6-2"


def test_en_title_spanning_two_lines():
    art = en().by_no()["7-2"]
    assert art.title == "Composition and Operation of the Committee for Review of Information on Overdue Wages"
    assert art.paragraphs[0].text == "The committee shall be composed of part-time members."


def test_en_inline_citation_is_not_new_article():
    art = en().by_no()["55"]
    assert [p.no for p in art.paragraphs] == ["1", "2"]
    assert "Article 20 (1) of the Act on Holidays." in art.paragraphs[1].text


def test_en_notes_removed_from_text():
    art = en().by_no()["55"]
    assert "<Amended" not in art.text and "[Enforcement Date]" not in art.text
    assert any(n.startswith("[Enforcement Date]") for n in art.notes)
    assert art.amended_dates == ["2018-03-20"]
    assert "[This Article Newly Inserted on Jan. 15, 2019]" in en().by_no()["76-2"].notes


def test_en_footer_header_and_korean_lines_removed():
    for art in en().articles:
        assert "법제처" not in art.text and "「" not in art.text and art.text.strip() != "터"


def test_en_deleted_article():
    art = en().by_no()["56"]
    assert art.deleted and art.title == "Deleted"


def test_en_page_numbers():
    arts = en().by_no()
    assert arts["1"].page == 2 and arts["55"].page == 3


# ── 한국어 ───────────────────────────────────

def test_ko_header_values():
    s = ko()
    assert s.title == "근로기준법"
    assert s.enforcement_date == "2026-10-08"
    assert s.number == "법률 제21533호"


def test_ko_article_numbers_and_paragraphs():
    arts = ko().by_no()
    assert list(arts) == ["1", "7-2", "54", "55", "56", "60", "116"]
    assert arts["7-2"].paragraphs[0].no == "1"
    assert arts["55"].amended_dates == ["2018-03-20"]
    assert arts["56"].deleted


def test_ko_duplicate_article_second_is_pending():
    s = ko()
    current = s.by_no()["54"]
    assert "다만" not in current.text
    pending = {p.no: p for p in s.pending}
    assert pending["54"].pending_effective == "2026-12-10"
    assert "다만" in pending["54"].text


def test_ko_new_article_with_whole_marker_is_pending_only():
    s = ko()
    assert "44-4" not in s.by_no()
    assert {p.no: p.pending_effective for p in s.pending}["44-4"] == "2027-01-01"


def test_ko_partial_marker_keeps_current_version():
    art = ko().by_no()["116"]
    assert art.pending_effective is None
    assert art.pending_partial == "2027-01-01"


def test_ko_stops_at_addenda_and_removes_page_header():
    s = ko()
    assert all("공포 후 6개월" not in a.text for a in s.articles)
    assert all(not a.text.startswith("근로기준법") for a in s.articles)
