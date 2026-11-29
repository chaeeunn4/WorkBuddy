"""python -m app.calc <명령>

  ping [--model M]                       예시 문장 하나로 추출 형식 확인
  extract "문장" [--model M]             문장 하나에서 값 추출 (결과만 출력, 저장 안 함)
  eval --set dev|test [--models A,B]     X 세트 평가 → data/eval/results/calc-extract-*.json/.md
  demo "문장" [--model M]                추출 → (확인했다고 가정) → 계산기 → 답변 글
"""

from __future__ import annotations

import argparse
import json
import sys

from app.calc import evaluate
from app.calc.extract import DEFAULT_EXTRACT_MODEL, extract


def _progress(done: int, total: int) -> None:
    print(f"\r  {done}/{total}", end="" if done < total else "\n", flush=True)


def cmd_extract(args) -> int:
    e = extract(args.text, model=args.model)
    d = e.as_dict()
    if e.status == "ok":
        d.pop("raw", None)
    print(json.dumps(d, ensure_ascii=False, indent=2))
    return 0 if e.status == "ok" else 1


def cmd_ping(args) -> int:
    args.text = "I work 5 days a week, 8 hours a day, at a factory. My wage is 10,320 won an hour."
    return cmd_extract(args)


def cmd_eval(args) -> int:
    questions = evaluate.load_questions(args.set)
    meta = evaluate.meta_for(args.set) | {"questions": len(questions)}
    results = {}
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        print(f"{model}:")
        rows = evaluate.run(model, questions, workers=args.workers, progress=_progress)
        m = evaluate.metrics(questions, rows)
        results[model] = {"metrics": m, "rows": rows}
        acc = f"{m['field_accuracy'] * 100:.1f}%" if m["field_accuracy"] is not None else "-"
        print(f"  항목 정확도 {acc}  오채움 {m['false_fill']}  누락 {m['miss']}  형식 오류 {m['format_error']}  "
              f"p90 {m['p90_ms']}ms  → {'합격' if m['pass'] else '불합격'}")
        for item in m["false_fill_items"]:
            print(f"    오채움 {item}")
        for item in m["miss_items"]:
            print(f"    누락 {item}")
    print(f"→ {evaluate.save(results, meta)}")
    return 0


def cmd_demo(args) -> int:
    from app.calc import slots as S
    from app.calc.reply import render
    from app.rules import evaluate as calculate

    e = extract(args.text, model=args.model)
    if e.status != "ok":
        print(e.error)
        return 1
    s = S.merge({}, e.values)
    print("추출됨:", json.dumps({k: v["value"] for k, v in s.items()}, ensure_ascii=False))
    s = S.confirm(s, {k: v["value"] for k, v in s.items()})      # 데모: 추출값을 그대로 확인했다고 가정
    print()
    print(render(calculate(S.to_input(s))))
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m app.calc")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ping")
    s.add_argument("--model", default=DEFAULT_EXTRACT_MODEL)
    s.set_defaults(func=cmd_ping)
    s = sub.add_parser("extract")
    s.add_argument("text")
    s.add_argument("--model", default=DEFAULT_EXTRACT_MODEL)
    s.set_defaults(func=cmd_extract)
    s = sub.add_parser("eval")
    s.add_argument("--set", default="dev")
    s.add_argument("--models", default=DEFAULT_EXTRACT_MODEL)
    s.add_argument("--workers", type=int, default=2)
    s.set_defaults(func=cmd_eval)
    s = sub.add_parser("demo")
    s.add_argument("text")
    s.add_argument("--model", default=DEFAULT_EXTRACT_MODEL)
    s.set_defaults(func=cmd_demo)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
