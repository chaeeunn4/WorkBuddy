"""라우터 평가 (라우터 평가서의 지표를 계산한다).

질문 파일: data/eval/router_test.jsonl (평가 100), data/eval/router_dev.jsonl (개발 20)
    id, type, route(정답), question, ko(검수용), note

같은 질문을 runs번 부르고, 질문마다 대표 결과 하나를 고른다.
    대표 라벨  runs번 중 가장 많이 나온 라벨 (동률이면 먼저 나온 것). 모두 실패면 실패
    대표 결과  대표 라벨이 처음 나온 실행의 결과 (확신도·순위는 이것을 씀)
1순위 지표 (τ 적용 전, 대표 결과)
    accuracy        대표 라벨 = 정답 (실패는 맞힌 것으로 치지 않고 failures로 따로 셈)
    out_recall      범위 밖 질문 중 OUT_OF_SCOPE로 보낸 비율
    false_out       범위 안 질문을 OUT_OF_SCOPE로 보낸 수
    critical        범위 밖 질문을 다른 경로로 보낸 수 (치명 오류)
    representative  설계서 대표 질문(type=representative)을 모두 맞혔는지
    consistency     runs번 모두 성공하고 라벨이 같은 질문 비율
τ (개발 세트에서 정함): 모든 실행 결과에서, 범위 안 경로로 바로 진행했는데 틀린 결과가 하나도 없게 하는 가장 낮은 값.
    단 하한 TAU_FLOOR(0.7)보다 낮으면 0.7을 쓴다 (개발 세트가 쉬워서 τ가 0이 되는 것을 막음)
τ 적용 후 (대표 결과): direct_rate, direct_accuracy, out_to_choices
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from app.retrieval.config import EVAL
from app.router.client import RouteResult
from app.router.labels import IN_SCOPE, LABELS, OUT
from app.router.policy import decide

SETS = {"test": EVAL / "router_test.jsonl", "dev": EVAL / "router_dev.jsonl"}
RESULTS_DIR = EVAL / "results"
TAU_PATH = RESULTS_DIR / "router-tau.json"
NEVER = 1.01                      # 이 τ면 범위 안은 항상 선택지
TAU_FLOOR = 0.7                   # τ 하한. 개발 세트에서 틀린 결과가 없어도 이보다 낮은 확신도는 선택지로


def load_questions(name_or_path: str | Path = "test") -> list[dict]:
    path = SETS.get(str(name_or_path), Path(name_or_path))
    with Path(path).open(encoding="utf-8") as f:
        qs = [json.loads(line) for line in f if line.strip()]
    bad = [q["id"] for q in qs if q.get("route") not in LABELS]
    if bad:
        raise ValueError(f"정답 라벨이 잘못됨: {bad}")
    return qs


def file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


# ── 실행 ─────────────────────────────────────────

def run(classify: Callable[[str], RouteResult], questions: list[dict], runs: int = 3, workers: int = 4,
        progress: Callable[[int, int], None] | None = None) -> list[list[dict]]:
    """질문 × runs번 호출. 결과[질문][실행] = RouteResult dict."""
    jobs = [(i, r) for r in range(runs) for i in range(len(questions))]
    out: list[list[dict | None]] = [[None] * runs for _ in questions]
    done = 0

    def one(job):
        i, r = job
        try:
            res = classify(questions[i]["question"])
        except Exception as e:              # 실패도 결과로 남긴다 (선택지 표시로 집계)
            res = RouteResult(model="?", status="error", error=str(e))
        return i, r, res.as_dict()

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for i, r, res in ex.map(one, jobs):
            out[i][r] = res
            done += 1
            if progress:
                progress(done, len(jobs))
    return out  # type: ignore[return-value]


# ── 지표 ─────────────────────────────────────────

def representative(results: list[dict]) -> dict:
    labels = [r["label"] for r in results if r["status"] == "ok"]
    if not labels:
        return results[0]
    counts = Counter(labels)
    top = max(counts.values())
    label = next(l for l in labels if counts[l] == top)
    return next(r for r in results if r["status"] == "ok" and r["label"] == label)


def _res(d: dict) -> RouteResult:
    return RouteResult(**d)


def _rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def choose_tau(questions: list[dict], results: list[list[dict]], floor: float = TAU_FLOOR) -> float:
    """바로 진행한 범위 안 결과가 모두 맞는 가장 낮은 τ (개발 세트의 모든 실행). 단 floor보다 낮지 않게."""
    return max(raw_tau(questions, results), floor)


def raw_tau(questions: list[dict], results: list[list[dict]]) -> float:
    """하한을 적용하기 전의 τ (기록용)."""
    wrong, right = [], []
    for q, rs in zip(questions, results):
        for r in rs:
            if r["status"] == "ok" and r["label"] in IN_SCOPE:
                conf = r["confidence"] if r["confidence"] is not None else 0.0
                (right if r["label"] == q["route"] else wrong).append(conf)
    if not wrong:
        return 0.0
    worst = max(wrong)
    above = sorted(c for c in right if c > worst)
    return round(above[0], 4) if above else NEVER


def metrics(questions: list[dict], results: list[list[dict]], tau: float | None = None) -> dict:
    reps = [representative(rs) for rs in results]
    pred = [r["label"] if r["status"] == "ok" else None for r in reps]
    gold = [q["route"] for q in questions]
    out_idx = [i for i, g in enumerate(gold) if g == OUT]
    in_idx = [i for i, g in enumerate(gold) if g != OUT]
    confusion = {g: {p: 0 for p in (*LABELS, "FAILED")} for g in LABELS}
    for g, p in zip(gold, pred):
        confusion[g][p or "FAILED"] += 1
    runs = len(results[0]) if results else 0
    per_run = [_rate([rs[k]["status"] == "ok" and rs[k]["label"] == g for rs, g in zip(results, gold)])
               for k in range(runs)]
    flat = [r for rs in results for r in rs]
    m = {
        "n": len(questions),
        "accuracy": _rate([p == g for p, g in zip(pred, gold)]),
        "correct": sum(p == g for p, g in zip(pred, gold)),
        "accuracy_by_run": per_run,
        "out_recall": _rate([pred[i] == OUT for i in out_idx]),
        "out_n": len(out_idx),
        "false_out": sum(pred[i] == OUT for i in in_idx),
        "critical": sum(pred[i] is not None and pred[i] != OUT for i in out_idx),
        "failures": sum(p is None for p in pred),
        "representative": all(p == g for p, g, q in zip(pred, gold, questions) if q.get("type") == "representative"),
        "consistency": _rate([all(r["status"] == "ok" for r in rs) and len({r["label"] for r in rs}) == 1
                              for rs in results]),
        "by_type": by_type(questions, results),
        "by_label": {lab: _rate([pred[i] == lab for i, g in enumerate(gold) if g == lab]) for lab in LABELS},
        "confusion": confusion,
        "per_query_ms": round(sum(r["ms"] for r in flat) / max(len(flat), 1)),
        "input_tokens": sum(r["input_tokens"] for r in flat),
        "output_tokens": sum(r["output_tokens"] for r in flat),
        "cost": round(sum(r["cost"] or 0 for r in flat), 6) if any(r["cost"] is not None for r in flat) else None,
        "calls": len(flat),
        "wrong": [{"id": q["id"], "question": q["question"], "gold": g, "pred": p or "FAILED",
                   "confidence": r["confidence"], "runs": [x["label"] or x["status"] for x in rs]}
                  for q, g, p, r, rs in zip(questions, gold, pred, reps, results) if p != g],
    }
    if tau is not None:
        acts = [decide(_res(r), tau) for r in reps]
        direct = [i for i, a in enumerate(acts) if a.kind in ("route", "out")]
        m["tau"] = tau
        m["direct_rate"] = _rate([a.kind != "choices" for a in acts])
        m["direct_accuracy"] = _rate([acts[i].route == gold[i] for i in direct])
        m["out_to_choices"] = sum(acts[i].kind == "choices" for i in out_idx)
        m["choices_have_gold"] = _rate([gold[i] in acts[i].options[:3] for i in in_idx if acts[i].kind == "choices"])
    m["passed"] = passed(m)
    return m


def passed(m: dict) -> bool:
    """합격 기준 (τ 적용 후 지표는 기록만, 선정 규칙에서 비교)."""
    ok = (m["accuracy"] or 0) >= 0.90 and (m["out_recall"] or 0) >= 0.95 and m["false_out"] <= 3 \
        and m["representative"] and (m["consistency"] or 0) >= 0.95
    return bool(ok)


# ── 저장 ─────────────────────────────────────────

def save(results: dict[str, dict], meta: dict, out_dir: Path | None = None) -> Path:
    """results: {모델: {"metrics", "results", ...}}. JSON 전체 + 비교표 md."""
    out_dir = out_dir or RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"router-{meta.get('set', 'x')}-{stamp}"
    (out_dir / f"{name}.json").write_text(
        json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    md = out_dir / f"{name}.md"
    md.write_text(render_markdown(results, meta), encoding="utf-8")
    return md


def save_tau(taus: dict[str, float], meta: dict, path: Path | None = None) -> Path:
    path = path or TAU_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for model, tau in taus.items():
        current[model] = {"tau": tau, **meta}
    path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_tau(path: Path | None = None) -> dict[str, dict]:
    path = path or TAU_PATH
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _f(v) -> str:
    return "" if v is None else str(v)


def render_markdown(results: dict[str, dict], meta: dict) -> str:
    lines = [f"# 라우터 평가 ({meta.get('set')})", "",
             f"- 질문 {meta.get('questions')}개 × {meta.get('runs')}번, 질문 파일 sha {meta.get('questions_sha')}, "
             f"라벨 정의 v{meta.get('labels_version')}", "",
             "| 모델 | 정확도 | 범위 밖 재현율 | 잘못된 거절 | 치명 | 대표 질문 | 반복 일관성 | 실패 | τ | 바로 진행 비율 "
             "| 바로 진행 정확도 | 선택지로 간 범위 밖 | 질의당 ms | 입력 토큰 | 비용 | 합격 |",
             "| --- " * 16 + "|"]
    for model, res in results.items():
        m = res["metrics"]
        lines.append(
            f"| {model} | {m['accuracy']} ({m['correct']}/{m['n']}) | {m['out_recall']} | {m['false_out']} "
            f"| {m['critical']} | {'O' if m['representative'] else 'X'} | {m['consistency']} | {m['failures']} "
            f"| {_f(m.get('tau'))} | {_f(m.get('direct_rate'))} | {_f(m.get('direct_accuracy'))} "
            f"| {_f(m.get('out_to_choices'))} | {m['per_query_ms']} | {m['input_tokens']} | {_f(m['cost'])} "
            f"| {'합격' if m['passed'] else '불합격'} |")
    for model, res in results.items():
        m = res["metrics"]
        lines += ["", f"## {model}", "", f"- 실행별 정확도 {m['accuracy_by_run']}",
                  "- 라벨별 정확도 " + ", ".join(f"{k} {v}" for k, v in m["by_label"].items()),
                  "- 유형별 정확도 " + ", ".join(f"{k} {v}" for k, v in m["by_type"].items()), "",
                  "| 정답 \\ 예측 | " + " | ".join((*LABELS, "FAILED")) + " |", "| --- " * 6 + "|"]
        for g, row in m["confusion"].items():
            lines.append(f"| {g} | " + " | ".join(str(row[p]) for p in (*LABELS, "FAILED")) + " |")
        lines += ["", f"틀린 질문 {len(m['wrong'])}개", ""]
        for w in m["wrong"]:
            lines.append(f"- {w['id']} 정답 {w['gold']} → {w['pred']} (확신도 {_f(w['confidence'])}, "
                         f"실행 {w['runs']}) {w['question']}")
    return "\n".join(lines) + "\n"


def by_type(questions: list[dict], results: list[list[dict]]) -> dict[str, float | None]:
    """유형별 정확도 (기록용)."""
    groups = defaultdict(list)
    for q, rs in zip(questions, results):
        r = representative(rs)
        groups[q.get("type", "")].append(r["status"] == "ok" and r["label"] == q["route"])
    return {k: _rate(v) for k, v in sorted(groups.items())}
