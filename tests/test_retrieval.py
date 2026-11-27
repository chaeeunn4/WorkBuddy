import json

import pytest

pytest.importorskip("chromadb")

from app.retrieval import config, evaluate, index, release_store  # noqa: E402
from app.retrieval.embedder import EmbeddingError, GatewayEmbedder, HashEmbedder  # noqa: E402
from app.retrieval.search import Retriever  # noqa: E402

POLICY = {
    "top_k": 5, "refuse_share": 0.6,
    "routes": {"LABOR_QA": {"refuse_topics": ["dismissal"]}, "FINANCE_QA": {"refuse_topics": ["stay_permit"]}},
    "status": {"ok": "answer_en", "stale": "answer_from_korean_original", "unverified": "answer_en_with_as_of",
               "unreviewed": "exclude", "deleted": "exclude"},
}


def doc(key, text, topic="working_hours", status="ok", **kw):
    return {"doc_key": key, "text": text, "topic": topic, "status": status, "title": key, "as_of": "2026-01-01",
            "see_also": [], "group": None, "notes": [], "pair": {"lang": "ko", "text": "한국어 " + key}, **kw}


DOCS = [
    doc("LSA:55", "weekly paid holiday holiday pay employer shall guarantee one paid holiday per week"),
    doc("LSA:56", "extended night holiday work additional fifty percent wage"),
    doc("LSA:23", "dismissal without justifiable cause fired employer shall not dismiss", topic="dismissal"),
    doc("LSA:26", "advance notice of dismissal fired thirty days notice", topic="dismissal"),
    doc("LSA:27", "written notice dismissal fired grounds", topic="dismissal"),
    doc("LSA_DECREE:17", "late payment interest overdue wage", topic="wages", status="stale"),
    doc("NOTE:A", "part time weekly holiday note", kind="note", status="unreviewed"),
    doc("GUIDE:1-2-(3)", "using an atm automatic teller machine languages", topic="banking", kind="subsection",
        see_also=["GUIDE:REF-4"], notes=[]),
    doc("GUIDE:REF-4:woori-bank", "Woori Bank ATM English Nepali", topic="banking", kind="reference",
        status="unverified", group="GUIDE:REF-4"),
    doc("GUIDE:REF-4:kb-kookmin-bank", "KB Kookmin Bank ATM English Thai", topic="banking", kind="reference",
        status="unverified", group="GUIDE:REF-4"),
]


def make_release(tmp_path, docs=DOCS, rid="r1"):
    root = tmp_path / "releases"
    path = root / rid
    path.mkdir(parents=True)
    chunks = [{"chunk_id": f"{d['doc_key']}#1", "doc_key": d["doc_key"], "text": d["text"], "topic": d["topic"],
               "status": d["status"], "corpus": "x", "kind": d.get("kind", "")} for d in docs]
    (path / "chunks.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chunks), encoding="utf-8")
    (path / "documents.jsonl").write_text("".join(json.dumps(d) + "\n" for d in docs), encoding="utf-8")
    (path / "manifest.json").write_text(json.dumps({"chunks_sha256": "abc" + rid}), encoding="utf-8")
    (root / "CURRENT").write_text(rid + "\n", encoding="utf-8")
    return release_store.load(root=root)


@pytest.fixture
def retriever(tmp_path):
    rel = make_release(tmp_path)
    emb = HashEmbedder()
    idx = index.build(rel, emb, root=tmp_path / "index")
    return Retriever(rel, idx, emb, POLICY)


# ── release / index ──────────────────────────

def test_release_store_reads_current_and_groups(tmp_path):
    rel = make_release(tmp_path)
    assert rel.release_id == "r1" and len(rel.chunks) == len(DOCS)
    assert sorted(rel.groups["GUIDE:REF-4"]) == ["GUIDE:REF-4:kb-kookmin-bank", "GUIDE:REF-4:woori-bank"]


def test_index_is_reused_and_tied_to_chunks(tmp_path):
    rel = make_release(tmp_path)
    root = tmp_path / "index"
    first = index.build(rel, HashEmbedder(), root=root)
    assert first.manifest["chunks"] == len(DOCS) and first.manifest["dims"] == 256
    assert index.build(rel, HashEmbedder(), root=root).manifest["created_at"] == first.manifest["created_at"]
    rel.chunks_sha256 = "changed"
    with pytest.raises(ValueError):
        index.open_index(rel, "hash-test", root=root)
    assert [m["model"] for m in index.list_indexes("r1", root=root)] == ["hash-test"]


def test_open_missing_index(tmp_path):
    with pytest.raises(FileNotFoundError):
        index.open_index(make_release(tmp_path), "text-embedding-3-small", root=tmp_path / "index")


# ── 검색과 정책 ──────────────────────────────

def test_rank_is_unfiltered_and_doc_level(retriever):
    ranked = retriever.rank("weekly paid holiday pay")
    assert ranked[0].doc_key == "LSA:55"
    assert len({h.doc_key for h in ranked}) == len(ranked)
    assert "NOTE:A" in [h.doc_key for h in ranked]          # unreviewed도 순위에는 나옴


def test_status_policy_and_korean_for_stale(retriever):
    r = retriever.retrieve("late payment interest overdue wage", route="LABOR_QA")
    stale = next(c for c in r.context if c.doc_key == "LSA_DECREE:17")
    assert stale.action == "answer_from_korean_original" and stale.korean == "한국어 LSA_DECREE:17"
    r2 = retriever.retrieve("part time weekly holiday note")
    assert ("NOTE:A", "status:unreviewed") in r2.excluded


def test_see_also_adds_reference_group(retriever):
    r = retriever.retrieve("using an atm machine", route="FINANCE_QA")
    via = {c.doc_key: c.via for c in r.context}
    assert via["GUIDE:1-2-(3)"] == "search"
    assert {"GUIDE:REF-4:woori-bank", "GUIDE:REF-4:kb-kookmin-bank"} <= set(via)


def test_refuse_when_top_results_are_refuse_topics(retriever):
    r = retriever.retrieve("fired dismissal notice", route="LABOR_QA", top_k=3)
    assert r.refuse and r.refuse_share >= 0.6
    assert all(why.startswith("refuse_topic") for _, why in r.excluded)
    assert not retriever.retrieve("fired dismissal notice", route=None, top_k=3).refuse   # 경로 없으면 판단 안 함
    assert not retriever.retrieve("weekly paid holiday pay", route="LABOR_QA").refuse


# ── 평가 ─────────────────────────────────────

QUESTIONS = [
    {"id": "Q1", "category": "clean", "route": "LABOR_QA", "question": "weekly paid holiday pay", "gold": ["LSA:55"]},
    {"id": "Q2", "category": "linked", "route": "FINANCE_QA", "question": "using an atm machine",
     "gold": ["GUIDE:REF-4:*", "GUIDE:1-2-(3)"], "context_gold": ["GUIDE:REF-4"]},
    {"id": "Q3", "category": "refuse", "route": "LABOR_QA", "question": "fired dismissal notice written",
     "gold": [], "expect_refuse": True},
    # 겹치는 단어가 있는 문서가 6개라 단어가 하나도 겹치지 않는 LSA:56은 상위 5개 밖 → 놓침
    {"id": "Q4", "category": "broken", "route": "FINANCE_QA", "question": "fired dismissal written notice atm bank",
     "gold": ["LSA:56"]},
]


def test_evaluate_metrics(retriever):
    res = evaluate.evaluate(retriever, QUESTIONS)
    m = res["metrics"]
    assert m["overall"]["n"] == 3
    assert m["by_category"]["clean"]["hit@1"] == 1.0
    assert m["context@linked"] == 1.0
    assert m["refuse_recall"] == 1.0
    rows = {r["id"]: r for r in res["rows"]}
    assert not rows["Q1"]["refuse"] and not rows["Q2"]["refuse"]
    assert m["false_refuse"] == round(sum(r["refuse"] for r in res["rows"] if not r["expect_refuse"]) / 3, 3)
    assert "Q4" in m["misses"]


def test_gold_must_exist_in_release(retriever):
    with pytest.raises(ValueError):
        evaluate.evaluate(retriever, [{"id": "X", "category": "clean", "question": "q", "gold": ["LSA:999"]}])


def test_matches_and_rank():
    assert evaluate.matches("GUIDE:5-2-(3)", "GUIDE:5-2-*") and not evaluate.matches("GUIDE:5-1-(3)", "GUIDE:5-2-*")
    assert evaluate.first_gold_rank(["A", "B", "C"], ["C", "B"]) == 2
    assert evaluate.first_gold_rank(["A"], ["Z"]) is None


def test_save_writes_json_and_table(retriever, tmp_path):
    res = evaluate.evaluate(retriever, QUESTIONS)
    md = evaluate.save({"hash-test": res}, {"release_id": "r1", "questions": 4}, out_dir=tmp_path / "out")
    text = md.read_text(encoding="utf-8")
    assert "| hash-test |" in text and "Q4" in text
    assert md.with_suffix(".json").exists()


def test_repository_question_set_is_well_formed():
    qs = evaluate.load_questions()
    assert len(qs) >= 40 and len({q["id"] for q in qs}) == len(qs)
    cats = {q["category"] for q in qs}
    assert cats == {"clean", "broken", "vocab", "linked", "refuse"}
    for q in qs:
        assert q["route"] in ("LABOR_QA", "FINANCE_QA")
        assert q["question"].isascii()                       # 설계서: 영어 질문만
        assert bool(q["gold"]) != bool(q.get("expect_refuse"))


# ── 게이트웨이 호출 (네트워크 없이) ─────────────

class FakeResponse:
    def __init__(self, status, payload):
        self.status_code, self._payload, self.text = status, payload, json.dumps(payload)

    def json(self):
        return self._payload


def test_gateway_embedder_batches_orders_and_counts(monkeypatch):
    calls = []

    def fake_post(url, json, headers, timeout, follow_redirects):
        calls.append((url, json, headers))
        data = [{"index": i, "embedding": [float(i), 1.0]} for i in reversed(range(len(json["input"])))]
        return FakeResponse(200, {"data": data, "usage": {"total_tokens": 7}})

    import httpx
    monkeypatch.setattr(httpx, "post", fake_post)
    s = config.Settings(api_key="k", base_url="https://gw.example/v1/gateway", embed_model="m")
    emb = GatewayEmbedder(s, batch_size=2)
    out = emb.embed(["a", "b", "c"])
    assert out == [[0.0, 1.0], [1.0, 1.0], [0.0, 1.0]]              # index 순서로 정렬
    assert len(calls) == 2 and emb.usage_tokens == 14
    assert calls[0][0] == "https://gw.example/v1/gateway/embeddings/"
    assert calls[0][1]["model"] == "m" and calls[0][2]["Authorization"] == "Bearer k"


def test_gateway_embedder_retries_then_fails(monkeypatch):
    import httpx
    responses = iter([FakeResponse(429, {}), FakeResponse(400, {"error": "bad model"})])
    monkeypatch.setattr(httpx, "post", lambda *a, **k: next(responses))
    monkeypatch.setattr("time.sleep", lambda s: None)
    emb = GatewayEmbedder(config.Settings(api_key="k", base_url="u", embed_model="m"))
    with pytest.raises(EmbeddingError, match="400"):
        emb.embed(["a"])


def test_missing_key_is_reported():
    with pytest.raises(EmbeddingError):
        GatewayEmbedder(config.Settings(api_key=None, base_url="u", embed_model="m"))


def test_settings_from_env_file(tmp_path, monkeypatch):
    for k in ("API_KEY", "BASE_URL", "EMBED_MODEL", "EMBED_PATH"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("API_KEY = secret\nEMBED_MODEL=gemini-embedding-2\n", encoding="utf-8")
    s = config.load_settings(env)
    assert s.api_key == "secret" and s.embed_model == "gemini-embedding-2"
    assert s.base_url == "https://api.baze.co/v1/gateway"
