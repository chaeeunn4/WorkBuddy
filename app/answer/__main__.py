"""python -m app.answer <명령>

  contexts                               평가 질문(개발+평가 40개)의 근거를 만들어 data/eval/answer_contexts.jsonl로 고정
  theta                                  θ(근거 부족 유사도 기준) 계산 → data/eval/answer_theta.json
  ping --model M                         질문 하나로 답변 형식 확인 (고정된 근거 사용)
  run --models A,B --set dev|test [--judges J1,J2,J3]
                                         답변 + 자동 검사 (+ 다른 회사 판정 모델 2개로 루브릭 채점)
  judge FILE --judges J1,J2,J3           저장된 run 결과에 판정만 추가 (답변은 다시 만들지 않음)
  rescore FILE                           저장된 답변으로 자동 검사만 다시 계산 (질문 파일 정정 뒤, 호출 없음)
  sheet FILE [--models A,B]              사람 블라인드 채점표(CSV)와 대응표(key.json) 내보내기
  human KEY SHEET [SHEET2]               채점표 집계 (두 명이면 2점 이상 차이 나는 답변 표시)
  ask "질문" [--model M]                 라우터 → 검색 → 답변 전체 실행 (계산 질문이면 추출값 확인 화면)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.answer import evaluate, prompt


def _progress(done: int, total: int) -> None:
    print(f"\r  {done}/{total}", end="" if done < total else "\n", flush=True)


def _retriever(model: str | None = None):
    from app.retrieval import config, index, release_store
    from app.retrieval.embedder import GatewayEmbedder
    from app.retrieval.search import Retriever

    rel = release_store.load()
    emb = GatewayEmbedder(config.load_settings(), model=model or "")
    return Retriever(rel, index.open_index(rel, emb.model), emb, config.load_policy())


def _all_questions() -> list[dict]:
    return evaluate.load_questions("dev") + evaluate.load_questions("test")


def cmd_contexts(args) -> int:
    ret = _retriever(args.embed_model)
    qs = _all_questions()
    missing = [f"{q['id']}: {g}" for q in qs for g in q["gold"]
               if not any(evaluate.matches(k, g) for k in ret.release.docs)]
    if missing:
        raise ValueError(f"정답 근거 문서가 release에 없음: {missing}")
    rows = evaluate.build_contexts(ret, qs)
    meta = {"release_id": ret.release.release_id, "embed_model": ret.embedder.model,
            "top_k": ret.policy.get("top_k"), "questions": len(rows)}
    path = evaluate.save_contexts(rows, meta)
    print(f"→ {path} ({len(rows)}개, release {meta['release_id']}, {meta['embed_model']})")
    for r in rows:
        print(f"  {r['id']} 유사도 {r['top_score']}  출처 {len(r['sources'])}개")
    return 0


def cmd_theta(args) -> int:
    from app.retrieval import evaluate as retrieval_eval

    ret = _retriever(args.embed_model)
    answerable = [ret.rank(q["question"])[0].score for q in retrieval_eval.load_questions()]
    answerable += [r["top_score"] for q, r in _paired() if q["expected"] != "insufficient"]
    unanswerable = [r["top_score"] for q, r in _paired() if q["expected"] == "insufficient"]
    res = evaluate.calibrate_theta(answerable, unanswerable)
    res["embed_model"] = ret.embedder.model
    evaluate.EVAL.joinpath("answer_theta.json").write_text(json.dumps(res, ensure_ascii=False, indent=2),
                                                          encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def _paired():
    _, ctx = evaluate.load_contexts()
    return [(q, ctx[q["id"]]) for q in _all_questions()]


def _theta() -> float | None:
    from app.answer.pipeline import default_theta
    return default_theta()


def cmd_ping(args) -> int:
    from app.answer.generate import generate
    from app.answer.llm import chat
    from app.answer.sources import from_dicts

    raw = {}

    def recording_chat(*a, **k):
        res = chat(*a, **k)
        raw["last"] = res
        return res

    _, ctx = evaluate.load_contexts()
    q = evaluate.load_questions("dev")[0]
    c = ctx[q["id"]]
    a = generate(args.model, q["question"], q["route"], from_dicts(c["sources"]), c["top_score"], _theta(),
                 chat_fn=recording_chat)
    print(f"{args.model}: {a.status} {a.ms}ms 토큰 {a.input_tokens}/{a.output_tokens} finish {a.finish_reason} "
          f"인용 {a.used_sources} 잘못된 인용 {a.invalid_citations} 근거 부족 {a.low_evidence}")
    print(a.final or a.error)
    if a.status != "ok" and raw.get("last") is not None:
        print("응답 원문:", json.dumps(raw["last"].raw, ensure_ascii=False)[:1500])
    return 0 if a.status == "ok" else 1


def _judge_list(s: str | None) -> list[str]:
    return [m.strip() for m in (s or "").split(",") if m.strip()]


def cmd_run(args) -> int:
    questions = evaluate.load_questions(args.set)
    meta_ctx, ctx = evaluate.load_contexts()
    theta = _theta()
    meta = {"set": args.set, "questions": len(questions),
            "questions_sha": evaluate.file_sha(evaluate.SETS.get(args.set, Path(args.set))),
            "contexts_sha": evaluate.file_sha(evaluate.CONTEXTS_PATH), "release_id": meta_ctx.get("release_id"),
            "prompt_version": prompt.PROMPT_VERSION, "theta": theta, "judges": _judge_list(args.judges)}
    results = {}
    for model in _judge_list(args.models):
        print(f"{model}: 답변 {len(questions)}개")
        answers = evaluate.run_answers(model, questions, ctx, theta, workers=args.workers, progress=_progress)
        auto = evaluate.auto_metrics(questions, answers, ctx)
        results[model] = {"answers": answers, "auto": auto}
        print(f"  형식 {auto['format_ok']}/{auto['n']}  인용 유효 {auto['citation_valid']}  근거 문서 인용 "
              f"{auto['gold_cited']}  근거 부족 처리 {auto['insufficient_detected']}  자동 치명 {len(auto['critical'])}")
        if meta["judges"]:
            _judge_into(model, questions, results[model], ctx, meta["judges"], args.workers)
    md = evaluate.save(results, meta)
    print(f"→ {md}")
    return 0


def _judge_into(model, questions, entry, ctx, judges, workers):
    print(f"  판정 ({', '.join(evaluate.judge_mod.pick_judges(model, judges))})")
    judged = evaluate.run_judges(model, questions, entry["answers"], ctx, judges, workers=workers,
                                 progress=_progress)
    entry["judged"] = judged
    entry["judge"] = evaluate.judge_metrics(questions, judged)
    print(f"  판정 평균 {entry['judge'].get('mean')}  판정 치명 {len(entry['judge'].get('critical') or {})}")


def cmd_judge(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    questions = evaluate.load_questions(data["meta"]["set"])
    _, ctx = evaluate.load_contexts()
    judges = _judge_list(args.judges)
    for model, entry in data["results"].items():
        print(model)
        _judge_into(model, questions, entry, ctx, judges, args.workers)
    data["meta"]["judges"] = judges
    md = evaluate.save(data["results"], data["meta"])
    print(f"→ {md}")
    return 0


def cmd_rescore(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    questions = evaluate.load_questions(data["meta"]["set"])
    _, ctx = evaluate.load_contexts()
    for model, entry in data["results"].items():
        entry["auto"] = evaluate.auto_metrics(questions, entry["answers"], ctx)
        a = entry["auto"]
        print(f"{model}: 근거 부족 처리 {a['insufficient_detected']}  잘못된 근거 부족 {a['false_insufficient']}  "
              f"근거 문서 인용 {a['gold_cited']}  자동 치명 {a['critical']}")
    data["meta"]["questions_sha"] = evaluate.file_sha(evaluate.SETS.get(data["meta"]["set"], Path(data["meta"]["set"])))
    data["meta"]["rescored_from"] = Path(args.file).name
    md = evaluate.save(data["results"], data["meta"])
    print(f"→ {md}")
    return 0


def cmd_sheet(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    questions = evaluate.load_questions(data["meta"]["set"])
    _, ctx = evaluate.load_contexts()
    keep = _judge_list(args.models) or list(data["results"])
    results = {m: data["results"][m]["answers"] for m in keep}
    sheet, key = evaluate.export_sheet(questions, results, ctx, evaluate.RESULTS_DIR)
    print(f"채점표 → {sheet}\n대응표 → {key}  (채점이 끝날 때까지 열어 보지 않기)")
    return 0


def cmd_human(args) -> int:
    res = evaluate.human_summary([Path(p) for p in args.sheets], Path(args.key))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_ask(args) -> int:
    from app.answer.pipeline import Pipeline

    reply = Pipeline(_retriever(), args.model).ask(args.query)
    print(f"[{reply.kind}] {reply.route or ''}")
    print(reply.text or reply.options)
    if reply.kind == "confirm":
        for k, v in reply.slots.items():
            print(f"  {k} = {v['value']} ({v['status']})")
    for s in reply.sources:
        print(f"  [{s.n}] {s.label} (as of {s.as_of})")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m app.answer", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("contexts")
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_contexts)
    s = sub.add_parser("theta")
    s.add_argument("--embed-model")
    s.set_defaults(func=cmd_theta)
    s = sub.add_parser("ping")
    s.add_argument("--model", required=True)
    s.set_defaults(func=cmd_ping)
    s = sub.add_parser("run")
    s.add_argument("--models", required=True)
    s.add_argument("--set", default="dev")
    s.add_argument("--judges")
    s.add_argument("--workers", type=int, default=2)
    s.set_defaults(func=cmd_run)
    s = sub.add_parser("judge")
    s.add_argument("file")
    s.add_argument("--judges", required=True)
    s.add_argument("--workers", type=int, default=2)
    s.set_defaults(func=cmd_judge)
    s = sub.add_parser("rescore")
    s.add_argument("file")
    s.set_defaults(func=cmd_rescore)
    s = sub.add_parser("sheet")
    s.add_argument("file")
    s.add_argument("--models")
    s.set_defaults(func=cmd_sheet)
    s = sub.add_parser("human")
    s.add_argument("key")
    s.add_argument("sheets", nargs="+")
    s.set_defaults(func=cmd_human)
    s = sub.add_parser("ask")
    s.add_argument("query")
    s.add_argument("--model", default=None, help="기본: ANSWER_MODEL 또는 gpt-6-luna")
    s.set_defaults(func=cmd_ask)
    args = p.parse_args(argv)
    try:
        return args.func(args)
    except Exception as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
