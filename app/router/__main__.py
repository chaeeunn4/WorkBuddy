"""python -m app.router <명령>

  ping --model M [--format jev|openai]   한 번 호출해 요청·응답 형식 확인 (응답 원문 일부 출력)
  classify "질문" --model M [--tau T]    분류 결과와 정책 동작 출력
  eval --models A,B --set dev|test [--runs 3] [--workers 4]
                                         평가. dev면 모델마다 τ를 정해 results/router-tau.json에 저장,
                                         test면 그 τ로 τ 적용 후 지표까지 계산
  tune <router-dev-*.json>               저장된 dev 결과로 τ만 다시 정함 (호출 없음)

결정 모델(이름에 jev·decisions)은 /decisions/, 나머지는 /chat/completions/로 부른다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.router import evaluate
from app.router.client import GatewayRouter
from app.router.labels import load_labels
from app.router.policy import decide


def _router(model: str, fmt: str | None = None) -> GatewayRouter:
    return GatewayRouter(model=model, labels=load_labels(), fmt=fmt or "")


def _progress(done: int, total: int) -> None:
    print(f"\r  호출 {done}/{total}", end="" if done < total else "\n", flush=True)


def cmd_ping(args) -> int:
    r = _router(args.model, args.format)
    res = r.classify("I work 40 hours a week, 10,320 won per hour, no absence. How much weekly holiday pay do I get?")
    print(f"{r.model} [{r.kind}{'/' + r.fmt if r.kind == 'decision' else ''}] {r.url}")
    print(f"  → {res.status} {res.label} 확신도 {res.confidence} {res.ms}ms 토큰 {res.input_tokens}/{res.output_tokens}")
    if res.error:
        print(f"  오류: {res.error}")
    if r.last_raw is not None:
        print("  응답 원문:", json.dumps(r.last_raw, ensure_ascii=False)[:800])
    return 0 if res.status == "ok" else 1


def cmd_classify(args) -> int:
    res = _router(args.model).classify(args.query)
    tau = args.tau if args.tau is not None else evaluate.load_tau().get(args.model, {}).get("tau", 0.0)
    act = decide(res, tau)
    print(f"{res.status} {res.label} 확신도 {res.confidence} 순위 {res.ranking} {res.ms}ms")
    print(f"τ {tau} → {act.kind} {act.route or act.options}")
    return 0


def cmd_eval(args) -> int:
    labels = load_labels()
    questions = evaluate.load_questions(args.set)
    path = evaluate.SETS.get(args.set, Path(args.set))
    taus = evaluate.load_tau()
    meta = {"set": args.set, "questions": len(questions), "runs": args.runs,
            "questions_sha": evaluate.file_sha(path), "labels_version": labels.version}
    results, new_taus = {}, {}
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        router = _router(model)
        print(f"{model} [{router.kind}]: {len(questions)}개 × {args.runs}번")
        runs = evaluate.run(router.classify, questions, runs=args.runs, workers=args.workers, progress=_progress)
        tau = None
        if args.set == "dev":
            tau = new_taus[model] = evaluate.choose_tau(questions, runs)
            print(f"  τ 계산값 {evaluate.raw_tau(questions, runs)} → 하한 {evaluate.TAU_FLOOR} 적용 {tau}")
        elif model in taus:
            tau = taus[model]["tau"]
            if taus[model].get("labels_version") != labels.version:
                print(f"  주의: τ는 라벨 정의 v{taus[model].get('labels_version')}에서 정함 (지금 v{labels.version})")
        m = evaluate.metrics(questions, runs, tau=tau)
        results[model] = {"metrics": m, "results": runs}
        print(f"  정확도 {m['accuracy']}  범위 밖 {m['out_recall']}  잘못된 거절 {m['false_out']}  "
              f"일관성 {m['consistency']}  실패 {m['failures']}  τ {tau}")
    md = evaluate.save(results, meta)
    if new_taus:
        print(f"τ 저장 → {evaluate.save_tau(new_taus, {'labels_version': labels.version, 'from': md.name})}")
    print(f"→ {md}")
    return 0


def cmd_tune(args) -> int:
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    questions = evaluate.load_questions(data["meta"]["set"])
    taus = {m: evaluate.choose_tau(questions, r["results"]) for m, r in data["results"].items()}
    for m, t in taus.items():
        print(f"{m}: τ {t}")
    evaluate.save_tau(taus, {"labels_version": data["meta"].get("labels_version"), "from": Path(args.file).name})
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m app.router", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("ping")
    s.add_argument("--model", required=True)
    s.add_argument("--format", choices=["jev", "openai"])
    s.set_defaults(func=cmd_ping)
    s = sub.add_parser("classify")
    s.add_argument("query")
    s.add_argument("--model", required=True)
    s.add_argument("--tau", type=float)
    s.set_defaults(func=cmd_classify)
    s = sub.add_parser("eval")
    s.add_argument("--models", required=True)
    s.add_argument("--set", default="dev")
    s.add_argument("--runs", type=int, default=3)
    s.add_argument("--workers", type=int, default=2)
    s.set_defaults(func=cmd_eval)
    s = sub.add_parser("tune")
    s.add_argument("file")
    s.set_defaults(func=cmd_tune)
    args = p.parse_args(argv)
    try:
        return args.func(args)
    except Exception as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
