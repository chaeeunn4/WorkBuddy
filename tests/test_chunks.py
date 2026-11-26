import json

import pytest

from preprocess import chunking, release

CONFIG = {"target_chars": 100, "max_chars": 160, "header_allowance": 120}


def statute(no="55", text="(1) Short.", status="ok", **kw):
    return {"doc_key": f"LSA:{no}", "source": "lsa_en", "lang": "en", "law": "LSA",
            "law_title": "Labor Standards Act", "article_no": no, "article_title": "Holidays",
            "topic": "working_hours", "status": status, "text": text, "location": {"page": 3},
            "as_of": "2026-08-20", "notes": ["<Amended on Mar. 20, 2018>"], **kw}


def guide(key="GUIDE:1-2-(3)", text="(3) Using an ATM\nShort body.", **kw):
    return {"doc_key": key, "source": "guidebook", "lang": "en", "kind": "subsection", "topic": "banking",
            "status": "ok", "title": "Using an ATM", "breadcrumb": ["Banking", "Using Banking Services", "Using an ATM"],
            "text": text, "location": {"pages": [22, 23]}, "as_of": "2022-11-08", "group": None,
            "see_also": [], "notes": [], **kw}


def ref(name="woori-bank"):
    return guide(key=f"GUIDE:REF-4:{name}", kind="reference", status="unverified", group="GUIDE:REF-4",
                 breadcrumb=["References", "Banks Offering ATMs", "Woori Bank"], title="Reference 4 - Woori Bank",
                 text="Woori Bank\nATM English, Nepali")


# ── 자르기 ───────────────────────────────────

def test_short_article_is_one_chunk_with_header():
    chunks = release.make_chunks([statute()], CONFIG)
    assert len(chunks) == 1
    c = chunks[0]
    assert c["chunk_id"] == "LSA:55#1" and c["text"] == "Labor Standards Act, Article 55 (Holidays)\n(1) Short."
    assert c["corpus"] == "statute" and c["pages"] == [3] and "answer_notes" not in c   # 개정 표기는 안내 문장 아님


def test_long_article_splits_at_paragraphs():
    text = "\n".join(f"({i}) " + "word " * 15 for i in range(1, 5))     # 항 4개, 각 ~80자
    chunks = release.make_chunks([statute(text=text)], CONFIG)
    assert len(chunks) > 1 and all(c["parts"] == len(chunks) for c in chunks)
    bodies = [c["text"].split("\n", 1)[1] for c in chunks]
    assert all(b.startswith("(") for b in bodies)                          # 항 중간에서 자르지 않음
    assert chunks[0]["text"].startswith("Labor Standards Act, Article 55 (Holidays) (part 1/")


def test_long_sentence_splits_at_semicolons():
    text = "(1) The worker shall satisfy: " + "; ".join(f"({c}) " + "x " * 40 for c in "abcd") + "."
    assert all(len(p) <= 160 for p in chunking._fit(text, 160))


def test_heading_never_ends_a_chunk():
    text = "(3) Using an ATM\n" + "A" * 90 + ".\nWithdrawal\n" + "B" * 90 + ".\nDeposit\n" + "C" * 90 + "."
    bodies = [c["text"].split("\n", 1)[1] for c in release.make_chunks([guide(text=text)], CONFIG)]
    assert [b.split("\n")[0] for b in bodies] == ["(3) Using an ATM", "Withdrawal", "Deposit"]


def test_guidebook_and_reference_metadata():
    g = guide(see_also=["GUIDE:REF-4"], notes=["Ask your bank."])
    chunks = {c["doc_key"]: c for c in release.make_chunks([g, ref()], CONFIG)}
    body = chunks["GUIDE:1-2-(3)"]
    assert body["text"].startswith("Financial Guidebook for Foreigners in Korea > Banking > Using Banking Services")
    assert body["see_also"] == ["GUIDE:REF-4"] and body["answer_notes"] == ["Ask your bank."]
    assert body["pages"] == [22, 23]
    r = chunks["GUIDE:REF-4:woori-bank"]
    assert r["group"] == "GUIDE:REF-4" and r["status"] == "unverified" and r["parts"] == 1


def test_deleted_articles_are_skipped():
    assert release.make_chunks([statute(status="deleted", text="Deleted")], CONFIG) == []


# ── release / promote ────────────────────────

def write_inputs(tmp_path, docs_by_name):
    paths = {}
    for name, docs in docs_by_name.items():
        p = tmp_path / "in" / f"{name}.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(d) + "\n" for d in docs), encoding="utf-8")
        paths[name] = p
    cfg = tmp_path / "chunking.json"
    cfg.write_text(json.dumps(CONFIG), encoding="utf-8")
    return paths, cfg


def test_build_promote_and_diff(tmp_path):
    root = tmp_path / "releases"
    paths, cfg = write_inputs(tmp_path, {"statutes": [statute()],
                                         "guidebook": [guide(see_also=["GUIDE:REF-4"]), ref()]})
    m1 = release.build(root, paths, cfg, release_id="r1")
    assert m1["ok"] and m1["counts"]["chunks"] == 3 and m1["compared_to"] is None
    assert (root / "r1" / "documents.jsonl").exists()
    assert release.promote(root=root) == "r1" and release.current_id(root) == "r1"

    paths, cfg = write_inputs(tmp_path, {"statutes": [statute(text="(1) Changed.")],
                                         "guidebook": [guide(see_also=["GUIDE:REF-4"]), ref(), ref("kb")]})
    m2 = release.build(root, paths, cfg, release_id="r2")
    assert m2["compared_to"] == "r1" and m2["changes"] == {"added": 1, "removed": 0, "changed": 1}
    assert release.diff([{"chunk_id": "a", "text": "x", "topic": "other"}],
                        [{"chunk_id": "a", "text": "x", "topic": "wages"}])["changed"] == ["a"]   # 메타데이터 변경
    assert release.current_id(root) == "r1"                       # build만으로는 바뀌지 않음
    release.promote("r2", root=root)
    release.promote("r1", root=root)                              # 되돌리기
    assert release.current_id(root) == "r1" and release.list_releases(root) == ["r1", "r2"]


def test_failed_checks_block_promote(tmp_path):
    root = tmp_path / "releases"
    paths, cfg = write_inputs(tmp_path, {"guidebook": [guide(see_also=["GUIDE:REF-9"]), guide()]})
    m = release.build(root, paths, cfg, release_id="bad")
    assert not m["ok"]
    assert m["checks"]["see_also_targets"]["detail"] == ["GUIDE:REF-9"]
    assert m["checks"]["unique_doc_keys"]["detail"] == ["GUIDE:1-2-(3)"]
    with pytest.raises(SystemExit):
        release.promote("bad", root=root)
    assert release.promote("bad", root=root, force=True) == "bad"


def test_promote_refuses_edited_chunks(tmp_path):
    root = tmp_path / "releases"
    paths, cfg = write_inputs(tmp_path, {"statutes": [statute()]})
    release.build(root, paths, cfg, release_id="r1")
    with (root / "r1" / "chunks.jsonl").open("a", encoding="utf-8") as f:
        f.write("{}\n")
    with pytest.raises(SystemExit):
        release.promote("r1", root=root)


def test_missing_input_stops_build(tmp_path):
    with pytest.raises(SystemExit):
        release.build(tmp_path / "releases", {"statutes": tmp_path / "nope.jsonl"}, None)


def test_repository_chunk_config():
    from preprocess import settings
    cfg = json.loads((settings.REFERENCE / "chunking.json").read_text(encoding="utf-8"))
    assert 0 < cfg["target_chars"] < cfg["max_chars"]
