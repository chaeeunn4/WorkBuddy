"""검색 평가 (검색 평가서의 지표를 계산한다).

질문 파일: data/eval/retrieval_questions.jsonl
    id, category(clean|broken|vocab|linked|refuse), route, question,
    gold          정답 문서. 하나라도 상위 k에 있으면 적중. 'GUIDE:5-2-*'처럼 끝의 *는 접두어 일치
    context_gold  (linked) see_also로 덧붙인 뒤 근거에 있어야 하는 부록 group
    expect_refuse (refuse) True면 상위 결과가 거절 topic으로 모여야 함

지표 (문서 단위, 필터 없는 순위)
    hit@1, hit@3, hit@5   정답 문서가 상위 k 안에 있는 질문 비율
    mrr@5                 첫 정답 순위의 역수 평균 (5위 밖은 0)
    context@linked        linked 질문에서 정책 적용 + see_also 뒤 context_gold가 근거에 있는 비율
    refuse_recall         expect_refuse 질문 중 refuse=True 비율
    false_refuse          그 밖의 질문 중 refuse=True 비율
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

from app.retrieval.config import EVAL
from app.retrieval.search import Retriever

QUESTIONS_PATH = EVAL / "retrieval_questions.jsonl"
RESULTS_DIR = EVAL / "results"
K = 5


def load_questions(path: Path | None = None) -> list[dict]:
    with (path or QUESTIONS_PATH).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def matches(doc_key: str, pattern: str) -> bool:
    return doc_key.startswith(pattern[:-1]) if pattern.endswith("*") else doc_key == pattern


def first_gold_rank(ranked_keys: list[str], gold: list[str]) -> int | None:
    for i, key in enumerate(ranked_keys, 1):
        if any(matches(key, g) for g in gold):
            return i
    return None


def check_gold(questions: list[dict], doc_keys: set[str]) -> list[str]:
    """정답 표기가 release에 없는 문서를 가리키면 그 목록 (평가 전에 막는다)."""
    bad = []
    for q in questions:
        for g in q.get("gold", []):
            if not any(matches(k, g) for k in doc_keys):
                bad.append(f"{q['id']}: {g}")
        for g in q.get("context_gold", []) or []:
            if not any(k.startswith(g + ":") for k in doc_keys):
                bad.append(f"{q['id']}: context {g}")
    return bad


def evaluate(retriever: Retriever, questions: list[dict]) -> dict:
    bad = check_gold(questions, set(retriever.release.docs))
    if bad:
        raise ValueError(f"정답 표기가 release에 없음: {bad}")
    rows = []
    started = time.time()
    for q in questions:
        r = retriever.retrieve(q["question"], route=q.get("route"), top_k=K)
        keys = [h.doc_key for h in r.ranked]
        rank = first_gold_rank(keys[:K], q["gold"]) if q["gold"] else None
        context_keys = [c.doc_key for c in r.context]
        ctx_ok = None
        if q.get("context_gold"):
            ctx_ok = all(any(k.startswith(g + ":") for k in context_keys) for g in q["context_gold"])
        rows.append({
            "id": q["id"], "category": q["category"], "question": q["question"],
            "gold": q["gold"], "rank": rank, "top5": keys[:K],
            "top5_topics": [h.topic for h in r.ranked[:K]],
            "refuse": r.refuse, "refuse_share": r.refuse_share,
            "expect_refuse": bool(q.get("expect_refuse")), "context_ok": ctx_ok,
            "excluded": r.excluded,
        })
    seconds = time.time() - started
    return {"metrics": metrics(rows), "rows": rows, "seconds": round(seconds, 1),
            "per_query_ms": round(seconds / max(len(rows), 1) * 1000)}


def _rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def metrics(rows: list[dict]) -> dict:
    def block(rs: list[dict]) -> dict:
        graded = [r for r in rs if r["gold"]]
        return {
            "n": len(graded),
            "hit@1": _rate([r["rank"] is not None and r["rank"] <= 1 for r in graded]),
            "hit@3": _rate([r["rank"] is not None and r["rank"] <= 3 for r in graded]),
            "hit@5": _rate([r["rank"] is not None for r in graded]),
            "mrr@5": round(sum(1 / r["rank"] for r in graded if r["rank"]) / len(graded), 3) if graded else None,
        }

    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
    return {
        "overall": block(rows),
        "by_category": {c: block(rs) for c, rs in sorted(by_cat.items()) if c != "refuse"},
        "context@linked": _rate([r["context_ok"] for r in rows if r["context_ok"] is not None]),
        "refuse_recall": _rate([r["refuse"] for r in rows if r["expect_refuse"]]),
        "false_refuse": _rate([r["refuse"] for r in rows if not r["expect_refuse"]]),
        "misses": [r["id"] for r in rows if r["gold"] and r["rank"] is None],
    }


def save(results: dict[str, dict], meta: dict, out_dir: Path | None = None) -> Path:
    """results: {모델: evaluate 결과}. JSON 전체 + 비교표 md를 저장한다."""
    out_dir = out_dir or RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out_dir / f"retrieval-{stamp}.json").write_text(
        json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = out_dir / f"retrieval-{stamp}.md"
    md.write_text(render_markdown(results, meta), encoding="utf-8")
    return md


def render_markdown(results: dict[str, dict], meta: dict) -> str:
    cats = ["clean", "broken", "vocab", "linked"]
    lines = [f"# 검색 평가 {meta.get('release_id')}", "",
             f"- 질문 {meta.get('questions')}개, k={K}, 필터 없는 문서 순위", "",
             "| 모델 | hit@1 | hit@3 | hit@5 | mrr@5 | " + " | ".join(f"hit@5 {c}" for c in cats)
             + " | context@linked | refuse_recall | false_refuse | 질의당 ms | 인덱스 토큰 |",
             "| --- " * (11 + len(cats)) + "|"]
    for model, res in results.items():
        m = res["metrics"]
        o = m["overall"]
        cat = [str(m["by_category"].get(c, {}).get("hit@5")) for c in cats]
        lines.append(f"| {model} | {o['hit@1']} | {o['hit@3']} | {o['hit@5']} | {o['mrr@5']} | "
                     + " | ".join(cat)
                     + f" | {m['context@linked']} | {m['refuse_recall']} | {m['false_refuse']} | "
                       f"{res['per_query_ms']} | {res.get('index_tokens', '')} |")
    for model, res in results.items():
        misses = [r for r in res["rows"] if r["gold"] and r["rank"] is None]
        wrong_refuse = [r for r in res["rows"] if r["refuse"] != r["expect_refuse"]]
        lines += ["", f"## {model}: 놓친 질문 {len(misses)}개, 거절 판정 틀림 {len(wrong_refuse)}개", ""]
        for r in misses + wrong_refuse:
            lines.append(f"- {r['id']} [{r['category']}] {r['question']} → 상위5 {r['top5']} "
                         f"(거절 {r['refuse']}, 비율 {r['refuse_share']})")
    return "\n".join(lines) + "\n"
