"""python -m app.retrieval <명령>

  ping [--model M]                       게이트웨이 임베딩 호출 확인 (차원, 토큰)
  index [--model M] [--release ID] [--rebuild]
                                         CURRENT(또는 ID) release의 청크를 임베딩해 Chroma 인덱스 생성
  search "질문" [--model M] [--route LABOR_QA|FINANCE_QA]
                                         필터 없는 순위 + 정책 적용 근거 출력
  eval --models A,B,... [--build]        검색 평가. --build면 없는 인덱스를 먼저 만든다
  list                                   CURRENT release의 인덱스 목록

모델을 생략하면 .env의 EMBED_MODEL (기본 text-embedding-3-small).
"""

from __future__ import annotations

import argparse
import sys

from app.retrieval import config, evaluate, index, release_store
from app.retrieval.embedder import GatewayEmbedder, HashEmbedder
from app.retrieval.search import Retriever


def _embedder(model: str | None):
    if model == "hash-test":
        return HashEmbedder()
    return GatewayEmbedder(config.load_settings(), model=model or "")


def _progress(done: int, total: int) -> None:
    print(f"\r  임베딩 {done}/{total}", end="" if done < total else "\n", flush=True)


def cmd_ping(args) -> int:
    emb = _embedder(args.model)
    vec = emb.embed(["weekly paid holiday"])[0]
    print(f"{emb.model}: 차원 {len(vec)}, 토큰 {getattr(emb, 'usage_tokens', 0)}")
    return 0


def cmd_index(args) -> int:
    rel = release_store.load(args.release)
    emb = _embedder(args.model)
    print(f"release {rel.release_id}: 청크 {len(rel.chunks)}개, 추정 {index.estimate_tokens(rel):,} 토큰 → {emb.model}")
    idx = index.build(rel, emb, rebuild=args.rebuild, progress=_progress)
    m = idx.manifest
    print(f"→ {idx.path} (차원 {m['dims']}, {m['seconds']}초, 사용 토큰 {m['usage_tokens']:,})")
    return 0


def _retriever(model: str | None, release_id: str | None = None) -> Retriever:
    rel = release_store.load(release_id)
    emb = _embedder(model)
    idx = index.open_index(rel, emb.model)
    return Retriever(rel, idx, emb, config.load_policy())


def cmd_search(args) -> int:
    r = _retriever(args.model).retrieve(args.query, route=args.route)
    print("순위 (필터 없음)")
    for h in r.ranked[:10]:
        print(f"  {h.rank:>2}. {h.score:.3f}  {h.doc_key:<32} {h.topic:<24} {h.status}")
    print(f"거절: {r.refuse} (거절 topic 비율 {r.refuse_share})")
    print("근거")
    for c in r.context:
        print(f"  [{c.via}] {c.doc_key}  {c.action}  {c.title or ''}")
    for key, why in r.excluded:
        print(f"  제외 {key}: {why}")
    return 0


def cmd_eval(args) -> int:
    rel = release_store.load(args.release)
    questions = evaluate.load_questions()
    policy = config.load_policy()
    results = {}
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        emb = _embedder(model)
        try:
            idx = index.open_index(rel, emb.model)
        except FileNotFoundError:
            if not args.build:
                print(f"{model}: 인덱스 없음 (--build로 만들기)")
                continue
            print(f"{model}: 인덱스 생성")
            idx = index.build(rel, emb, progress=_progress)
        before = getattr(emb, "usage_tokens", 0)
        res = evaluate.evaluate(Retriever(rel, idx, emb, policy), questions)
        res["index_tokens"] = idx.manifest.get("usage_tokens")
        res["query_tokens"] = getattr(emb, "usage_tokens", 0) - before
        results[model] = res
        o = res["metrics"]["overall"]
        print(f"{model}: hit@5 {o['hit@5']}  mrr@5 {o['mrr@5']}  놓침 {res['metrics']['misses']}")
    if not results:
        return 1
    md = evaluate.save(results, {"release_id": rel.release_id, "questions": len(questions)})
    print(f"→ {md}")
    return 0


def cmd_list(_) -> int:
    rel = release_store.load()
    for m in index.list_indexes(rel.release_id):
        print(f"{m['model']:<28} 차원 {m['dims']:>5}  청크 {m['chunks']}  토큰 {m['usage_tokens']:,}  {m['created_at']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m app.retrieval", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("ping")
    s.add_argument("--model")
    s.set_defaults(func=cmd_ping)
    s = sub.add_parser("index")
    s.add_argument("--model")
    s.add_argument("--release")
    s.add_argument("--rebuild", action="store_true")
    s.set_defaults(func=cmd_index)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--model")
    s.add_argument("--route", choices=["LABOR_QA", "FINANCE_QA"])
    s.set_defaults(func=cmd_search)
    s = sub.add_parser("eval")
    s.add_argument("--models", required=True)
    s.add_argument("--release")
    s.add_argument("--build", action="store_true")
    s.set_defaults(func=cmd_eval)
    sub.add_parser("list").set_defaults(func=cmd_list)
    args = p.parse_args(argv)
    try:
        return args.func(args)
    except Exception as e:          # 키 없음, 인덱스 없음 등은 한 줄로
        print(f"오류: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
