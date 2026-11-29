"""X 세트 평가: 추출값을 정답과 항목별로 비교 (계산 경로 평가서 '지표와 합격 기준').

비교는 코드가 곱한 뒤의 최종 값으로 한다. 정답에 없는 항목은 null이 정답.
선택 플래그 5개(small_workplace 등)는 null과 false를 같게 본다 (계산기 기본값이 false).
- 정답: 같은 값
- 오채움(치명): 정답이 null(플래그는 false)인데 값을 채움, 또는 다른 값
- 누락: 정답에 값이 있는데 null(플래그는 false)
"""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path

from app.calc.extract import EXTRACT_VERSION, FIELDS, FLAG_FIELDS, extract
from app.retrieval.config import EVAL

SETS = {"dev": EVAL / "calc_x_dev.jsonl", "test": EVAL / "calc_x_test.jsonl"}
RESULTS_DIR = EVAL / "results"
TARGETS = {"field_accuracy": 0.90, "false_fill": 0, "format_error": 0, "p90_ms": 10_000}


def load_questions(name_or_path: str | Path = "dev") -> list[dict]:
    path = SETS.get(str(name_or_path), Path(name_or_path))
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def _norm(field: str, v):
    if field in FLAG_FIELDS:
        return bool(v)
    if v is None:
        return None
    if isinstance(v, bool) or isinstance(v, str):
        return v
    return Decimal(str(v))


def compare(gold: dict, pred: dict) -> dict[str, str]:
    """항목별 판정: ok | false_fill | miss"""
    out = {}
    for f in FIELDS:
        empty = (False,) if f in FLAG_FIELDS else (None,)     # '값 없음'으로 보는 값
        g, p = _norm(f, gold.get(f)), _norm(f, pred.get(f))
        if g == p:
            out[f] = "ok"
        elif p in empty:
            out[f] = "miss"
        else:
            out[f] = "false_fill"            # 없는 값을 채움, 또는 다른 값
    return out


def run(model: str, questions: list[dict], workers: int = 2, progress=None, ext=extract) -> list[dict]:
    def one(q):
        e = ext(q["text"], model=model)
        row = {"id": q["id"], "type": q["type"], **e.as_dict()}
        row.pop("raw", None) if e.status == "ok" else None
        row["fields"] = compare(q["gold"], row["values"]) if e.status == "ok" else {}
        return row

    out, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for row in ex.map(one, questions):
            out.append(row)
            done += 1
            if progress:
                progress(done, len(questions))
    return out


def _p90(xs: list[int]) -> int | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, round(0.9 * (len(xs) - 1)))]


def metrics(questions: list[dict], rows: list[dict]) -> dict:
    by_id = {r["id"]: r for r in rows}
    total = ok = 0
    false_fills, misses, wrong_items = [], [], []
    for q in questions:
        r = by_id[q["id"]]
        if r["status"] != "ok":
            total += len(FIELDS)                 # 형식 오류 문항은 전 항목 오답
            wrong_items.append(q["id"])
            continue
        for f, verdict in r["fields"].items():
            total += 1
            ok += verdict == "ok"
            if verdict == "false_fill":
                false_fills.append(f"{q['id']}:{f}={r['values'].get(f)}")
            elif verdict == "miss":
                misses.append(f"{q['id']}:{f}")
        if any(v != "ok" for v in r["fields"].values()):
            wrong_items.append(q["id"])
    ok_rows = [r for r in rows if r["status"] == "ok"]
    ms = [r["ms"] for r in ok_rows]
    costs = [r["cost"] for r in rows if r.get("cost") is not None]
    m = {
        "questions": len(questions),
        "field_accuracy": round(ok / total, 4) if total else None,
        "false_fill": len(false_fills), "false_fill_items": false_fills,
        "miss": len(misses), "miss_items": misses,
        "all_correct": len(questions) - len(wrong_items), "wrong_questions": wrong_items,
        "format_error": sum(r["status"] == "format_error" for r in rows),
        "error": sum(r["status"] == "error" for r in rows),
        "conflicts": [r["id"] for r in ok_rows if r.get("conflicts")],
        "ms_median": round(statistics.median(ms)) if ms else None, "p90_ms": _p90(ms),
        "input_tokens": sum(r["input_tokens"] for r in rows), "output_tokens": sum(r["output_tokens"] for r in rows),
        "cost": round(sum(costs), 4) if costs else None,
    }
    m["pass"] = (m["field_accuracy"] is not None and m["field_accuracy"] >= TARGETS["field_accuracy"]
                 and m["false_fill"] == 0 and m["format_error"] == 0 and m["error"] == 0
                 and (m["p90_ms"] or 0) <= TARGETS["p90_ms"])
    return m


def save(results: dict, meta: dict, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"calc-extract-{meta.get('set', 'x')}-{time.strftime('%Y%m%d-%H%M%S')}"
    (out_dir / f"{name}.json").write_text(json.dumps({"meta": meta, "results": results}, ensure_ascii=False,
                                                     indent=2), encoding="utf-8")
    md = out_dir / f"{name}.md"
    md.write_text(render_markdown(results, meta), encoding="utf-8")
    return md


def render_markdown(results: dict, meta: dict) -> str:
    lines = [f"# 계산 경로 값 추출 평가 ({meta.get('set')})", "",
             f"- 문항 {meta.get('questions')}개, 문항 파일 sha {meta.get('questions_sha')}, 추출 프롬프트 v{meta.get('extract_version')}",
             f"- 실행 {meta.get('run_at')}", "",
             "| 모델 | 항목 정확도 | 오채움 | 누락 | 완전 정답 | 형식 오류 | 응답 중앙 / p90 | 토큰 입력 / 출력 | 합격 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for model, r in results.items():
        m = r["metrics"]
        acc = f"{m['field_accuracy'] * 100:.1f}%" if m["field_accuracy"] is not None else "-"
        lines.append(f"| {model} | {acc} | {m['false_fill']} | {m['miss']} | {m['all_correct']}/{m['questions']} | "
                     f"{m['format_error']} | {m['ms_median']} / {m['p90_ms']} ms | {m['input_tokens']} / "
                     f"{m['output_tokens']} | {'O' if m['pass'] else 'X'} |")
    lines.append("")
    for model, r in results.items():
        m = r["metrics"]
        lines += [f"## {model}", "",
                  f"- 오채움: {', '.join(m['false_fill_items']) or '없음'}",
                  f"- 누락: {', '.join(m['miss_items']) or '없음'}",
                  f"- 주 시간 불일치(말한 주 시간 ≠ 하루 × 일수): {', '.join(m['conflicts']) or '없음'}", ""]
        lines += ["| # | 유형 | 상태 | 추출 값 | 틀린 항목 |", "| --- | --- | --- | --- | --- |"]
        for row in r["rows"]:
            bad = [f"{f}({v})" for f, v in row["fields"].items() if v != "ok"]
            vals = ", ".join(f"{k}={v}" for k, v in row["values"].items())
            lines.append(f"| {row['id']} | {row['type']} | {row['status']} | {vals or '-'} | {', '.join(bad) or ''} |")
        lines.append("")
    return "\n".join(lines)


def meta_for(set_name: str) -> dict:
    path = SETS.get(set_name, Path(set_name))
    return {"set": set_name, "questions_sha": file_sha(path), "extract_version": EXTRACT_VERSION,
            "run_at": time.strftime("%Y-%m-%d %H:%M:%S")}
