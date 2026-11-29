from preprocess.guidebook import build, references, toc
from preprocess.guidebook.layout import line_style
from preprocess.guidebook.textutil import fix_drop_caps, join_lines, strip_side_tab
from tests.guidebook_fixtures import REFS, TOPICS, pages


def run():
    docs, report = build.assemble(pages(), TOPICS, "2022-11-08", REFS)
    return {d["doc_key"]: d for d in docs}, report


# ── 목차 ─────────────────────────────────────

def test_toc_reads_pages_without_header_and_wrapped_titles():
    texts = [p.en for p in pages()]
    t = toc.parse(toc.toc_pages(texts))
    assert [c.title for c in t.chapters()] == ["How to Use Banking Services", "How to Prevent Financial Fraud"]
    assert t.references_page == 12
    sec = next(e for e in t.entries if e.key == "2-1")
    assert sec.title == "Voice Phishing and Some Common Characteristics"
    assert all(e.page < 12 for e in t.entries)          # 부록 항목은 버림


# ── 문서 단위 ────────────────────────────────

def test_documents_and_keys():
    docs, _ = run()
    assert list(docs) == ["GUIDE:1-1-(1)", "GUIDE:1-1-(2)", "GUIDE:1-1-(3)", "GUIDE:1-wrapup",
                          "GUIDE:2-cases", "GUIDE:2-1-(1)",
                          "GUIDE:REF-2:woori-bank", "GUIDE:REF-2:hana-bank",
                          "GUIDE:REF-2:standard-chartered-bank"]


def test_excluded_pages_by_reason():
    _, report = run()
    ex = report["pages_excluded"]
    assert ex["front_matter"] == [1, 2, 3]
    assert ex["intro"] == [4, 8, 9]           # 장 도입부, 절 시작~첫 소절 사이
    assert ex["contact_table"] == [11]
    assert ex["references_or_back_matter"] == [12, 13, 14]   # 본문 규칙에서 제외, 부록 규칙으로 처리


def test_page_shared_by_two_subsections_split_in_both_languages():
    docs, _ = run()
    atm, web = docs["GUIDE:1-1-(2)"], docs["GUIDE:1-1-(3)"]
    assert "check the fee" in atm["text"] and "Scammers" not in atm["text"]
    assert web["text"].startswith("(3) Using Internet Banking")
    assert "수수료" in atm["pair"]["text"] and "사기범" not in atm["pair"]["text"]
    assert "사기범" in web["pair"]["text"]           # 원문 오타 '3)'도 제목으로 인정


def test_case_box_above_subsection_on_same_page():
    docs, _ = run()
    case, sub = docs["GUIDE:2-cases"], docs["GUIDE:2-1-(1)"]
    assert "Mr. K" in case["text"] and "police" not in case["text"]
    assert sub["text"].startswith("(1) What is Voice Phishing?")
    assert "K씨" in case["pair"]["text"] and "경찰" in sub["pair"]["text"]


def test_wrapup_document_and_metadata():
    docs, _ = run()
    w = docs["GUIDE:1-wrapup"]
    assert w["kind"] == "wrapup" and w["location"]["pages"] == [7]
    d = docs["GUIDE:1-1-(1)"]
    assert d["topic"] == "banking" and d["as_of"] == "2022-11-08" and d["role"] == "search"
    assert docs["GUIDE:2-1-(1)"]["topic"] == "voice_phishing"      # 절 단위 topic이 우선
    assert d["breadcrumb"] == ["How to Use Banking Services", "Using Banking Services", "Opening a Bank Account"]


def test_text_cleanup_in_documents():
    docs, _ = run()
    first = docs["GUIDE:1-1-(1)"]
    assert "withdrawal card" in first["text"]                    # 줄 끝 하이픈
    assert "Banking" not in first["text"].split("card.")[-1]      # 세로 장 표시 제거
    assert "만듭니다(" in first["pair"]["text"]                    # 한국어 글자 단위 줄바꿈
    atm = docs["GUIDE:1-1-(2)"]["text"]
    assert "(2) Using an ATM" in atm and "If you use" in atm and "I am sure" in atm


def test_headings_stay_on_their_own_line():
    docs, _ = run()
    atm = docs["GUIDE:1-1-(2)"]["text"]
    assert atm.split("\n")[0] == "(2) Using an ATM and Transferring Money"   # 두 줄 제목은 이어 붙임
    web_ko = docs["GUIDE:1-1-(3)"]["pair"]["text"].split("\n")
    assert web_ko[:4] == ["3) 인터넷뱅킹 이용하기", "사기범이 은행 사이트를 흉내 낼 수 있습니다.",
                          "① 사이트 확인", "주소를 확인합니다."]          # 제목·소제목이 본문에 붙지 않음, '① ①' → '①'


# ── 부록과 연결 ──────────────────────────────

def test_reference_table_becomes_one_document_per_bank():
    docs, _ = run()
    hana = docs["GUIDE:REF-2:hana-bank"]
    assert hana["kind"] == "reference" and hana["group"] == "GUIDE:REF-2"
    assert hana["status"] == "unverified" and hana["topic"] == "banking" and hana["location"]["pages"] == [13]
    assert hana["text"].split("\n")[2:] == ["Hana Bank", "1599-6111 English (Call-center)", "1599-1111 Nepali"]
    assert docs["GUIDE:REF-2:woori-bank"]["text"].endswith("1599-2288 English, Chinese, Vietnamese")
    sc = docs["GUIDE:REF-2:standard-chartered-bank"]["text"]
    assert sc.endswith("1577-7744 English") and "References" not in sc      # 이어지는 줄·세로 표시 제거
    assert "우리은행" in hana["pair"]["text"]


def test_body_links_to_references():
    docs, report = run()
    assert docs["GUIDE:1-1-(1)"]["see_also"] == ["GUIDE:REF-2"]        # 'Reference 2' (p.13)
    assert docs["GUIDE:2-1-(1)"]["see_also"] == ["GUIDE:REF-2"]        # extra_links 패턴
    wrap = docs["GUIDE:1-wrapup"]
    assert wrap["see_also"] == [] and wrap["notes"] == ["Ask your bank about a foreigner desk."]
    assert report["links"]["GUIDE:1-wrapup"] == ["1"]
    assert report["references"]["1"]["included"] is False


def test_find_links_reads_english_korean_and_page_numbers():
    assert references.find_links("see p. 13", "", REFS) == ["2"]
    assert references.find_links("", "p.12 '참고자료 1' 참조", REFS) == ["1"]
    assert references.find_links("Reference 9", "", REFS) == []          # 없는 부록은 무시


def test_parse_table_fills_merged_category_cell():
    cfg = {"entities": {"Woori Bank": ["Woori Bank"], "KB Kookmin Bank": ["KB Kookmin Bank"]},
           "categories": ["ATM", "Internet banking"], "first_row_category": "ATM"}
    rows, skipped = references.parse_table(
        ["Woori Bank ATM English", "Internet banking(Internet) Chinese,", "Thai",
         "KB Kookmin Bank English, Nepali", "Internet banking(Internet) English"], cfg)
    assert rows == {"Woori Bank": ["ATM English", "Internet banking(Internet) Chinese, Thai"],
                    "KB Kookmin Bank": ["ATM English, Nepali", "Internet banking(Internet) English"]}
    assert skipped == []


# ── 그림 ─────────────────────────────────────

def test_figures_recorded_and_image_heavy_pages_reported():
    docs, report = run()
    assert docs["GUIDE:1-1-(1)"]["figures"] == [{"page": 5, "count": 1, "source": "Woori Bank (wooribank.com)"}]
    assert report["image_heavy_pages"] == [7]      # 그림 50%, 영어 400자 미만


def test_line_style():
    body = [{"text": "a", "size": 10.3, "fontname": "MyriadPro-Regular"}] * 5
    drop_cap = [{"text": "S", "size": 30, "fontname": "MyriadPro-Bold"}] + body
    assert line_style(body) is None and line_style(drop_cap) is None
    assert line_style([{"text": "a", "size": 13.0, "fontname": "MyriadPro-Bold"}] * 3) == "h13"
    assert line_style([{"text": "가", "size": 10.3, "fontname": "SDGothic-cBd"}] * 3) == "b"


# ── 정리 함수 ────────────────────────────────

def test_fix_drop_caps_keeps_real_words():
    assert fix_drop_caps("S cammers call. A bank is safe. I am here. A s a rule, I t works.") == \
        "Scammers call. A bank is safe. I am here. As a rule, It works."


def test_strip_side_tab_only_dotted_single_words():
    assert strip_side_tab("text\nVI.\nHow\nto\nPrevent") == "text"
    assert strip_side_tab("Ⅴ\n환전과 해외송금하기\n(1) 환율이란?") == "Ⅴ\n환전과 해외송금하기\n(1) 환율이란?"


def test_join_lines_lists_start_new_lines():
    assert join_lines("Steps:\n1. Insert card\n2. Enter PIN", "en") == "Steps:\n1. Insert card\n2. Enter PIN"
    assert join_lines("도산,\n폐업", "ko") == "도산, 폐업"


def test_join_lines_with_headings():
    heads = [("(4) Using Internet", "h13"), ("Banking Services", "h13"), ("Signing up", "h11")]
    assert join_lines("(4) Using Internet\nBanking Services\nSigning up\nYou need\nan ID.", "en", heads) == \
        "(4) Using Internet Banking Services\nSigning up\nYou need an ID."
    heads = [("(4) 인터넷뱅킹", "h12"), ("이용하기", "h12"), ("① ① 가입", "b")]
    assert join_lines("(4) 인터넷뱅킹\n이용하기\n① ① 가입\n인터넷뱅킹은 컴퓨터\n로 합니다.", "ko", heads) == \
        "(4) 인터넷뱅킹 이용하기\n① 가입\n인터넷뱅킹은 컴퓨터로 합니다."
