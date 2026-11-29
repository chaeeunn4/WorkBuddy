"""답변 생성 평가 (답변 생성 평가서).

질문 파일: data/eval/answer_test.jsonl (평가 30), answer_dev.jsonl (개발 10)
    id, type(labor_rule|labor_exception|eligibility|finance|no_answer), route, question, ko,
    expected(answer|eligibility_guide|insufficient), key_points, must_not, gold(doc_key, 끝 *는 접두어)

순서
1. contexts  질문마다 검색 결과를 한 번 만들어 answer_contexts.jsonl로 고정 (모든 모델이 같은 근거를 받음)
2. theta     검색 평가 질문(답 있음)과 답 없음 질문의 상위 1개 유사도로 θ를 정함
3. run       모델별 답변 + 자동 검사
4. judge     다른 회사 판정 모델 2개로 루브릭 채점 (보조)
5. sheet     사람 블라인드 채점표(CSV) 내보내기 → human 으로 읽어 들여 집계
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.answer import judge as judge_mod
from app.answer.generate import general_info_has_numbers, generate, load_phrases
from app.answer.sources import build_sources, from_dicts, top_score
from app.retrieval.config import EVAL

SETS = {"test": EVAL / "answer_test.jsonl", "dev": EVAL / "answer_dev.jsonl"}
CONTEXTS_PATH = EVAL / "answer_contexts.jsonl"
RESULTS_DIR = EVAL / "results"
TYPES = ("labor_rule", "labor_exception", "eligibility", "finance", "no_answer")


def load_questions(name_or_path: str | Path = "test") -> list[dict]:
    path = SETS.get(str(name_or_path), Path(name_or_path))
    with Path(path).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def matches(doc_key: str, pattern: str) -> bool:
    return doc_key.startswith(pattern[:-1]) if pattern.endswith("*") else doc_key == pattern


def file_sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


# ── 1. 근거 고정 ─────────────────────────────

def build_contexts(retriever, questions: list[dict]) -> list[dict]:
    rows = []
    for q in questions:
        r = retriever.retrieve(q["question"])
        sources = build_sources(r, retriever.release)
        rows.append({"id": q["id"], "question": q["question"], "top_score": top_score(r),
                     "sources": [s.as_dict() for s in sources], "excluded": r.excluded})
    return rows


def save_contexts(rows: list[dict], meta: dict, path: Path | None = None) -> Path:
    path = path or CONTEXTS_PATH
    with path.open("w", encoding="utf-8") as f:
        f.write(json.dumps({"meta": meta}, ensure_ascii=False) + "\n")
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


def load_contexts(path: Path | None = None) -> tuple[dict, dict[str, dict]]:
    with (path or CONTEXTS_PATH).open(encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    meta = lines[0].get("meta", {}) if lines and "meta" in lines[0] else {}
    rows = {r["id"]: r for r in lines if "id" in r}
    return meta, rows


# ── 2. θ ─────────────────────────────────────

def calibrate_theta(answerable: list[float], unanswerable: list[float]) -> dict:
    """두 무리를 가르는 θ. 겹치지 않으면 가운데, 겹치면 오판정 합이 가장 적은 값(동률이면 낮은 값:
    답 있는 질문을 근거 부족으로 막는 쪽을 덜 만들기 위해)."""
    if not answerable or not unanswerable:
        raise ValueError("두 무리 모두 점수가 있어야 합니다")
    lo_ans, hi_un = min(answerable), max(unanswerable)
    if hi_un < lo_ans:
        theta = round((hi_un + lo_ans) / 2, 4)
    else:
        candidates = sorted(set(answerable + unanswerable))
        best = min(candidates, key=lambda t: (sum(a < t for a in answerable) + sum(u >= t for u in unanswerable), t))
        theta = round(best, 4)
    return {"theta": theta, "answerable_min": lo_ans, "unanswerable_max": hi_un,
            "false_low": sum(a < theta for a in answerable),
            "missed_unanswerable": sum(u >= theta for u in unanswerable),
            "n_answerable": len(answerable), "n_unanswerable": len(unanswerable)}


# ── 3. 답변 + 자동 검사 ─────────────────────────

def run_answers(model: str, questions: list[dict], contexts: dict[str, dict], theta: float | None,
                workers: int = 2, progress=None, gen=generate) -> list[dict]:
    phrases = load_phrases()

    def one(q):
        ctx = contexts[q["id"]]
        ans = gen(model, q["question"], q["route"], from_dicts(ctx["sources"]), ctx["top_score"], theta,
                  phrases=phrases)
        return {"id": q["id"], **ans.as_dict()}

    out, done = [], 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for row in ex.map(one, questions):
            out.append(row)
            done += 1
            if progress:
                progress(done, len(questions))
    return out


_SYLLABLE = re.compile(r"[aeiouy]+")


def readability(text: str) -> dict:
    """단어 수, 문장당 단어 수, Flesch-Kincaid 학년 수준 (기록용, [n]·숫자 제외)."""
    clean = re.sub(r"\[\d+\]", "", text or "")
    sentences = [s for s in re.split(r"[.!?]+\s|\n+", clean) if re.search(r"[A-Za-z]", s)]
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", clean)
    if not words or not sentences:
        return {"words": 0, "words_per_sentence": 0, "fk_grade": None}

    def syl(w):
        w = w.lower()
        n = len(_SYLLABLE.findall(w)) - (1 if w.endswith("e") and len(w) > 2 else 0)
        return max(1, n)

    wps = len(words) / len(sentences)
    spw = sum(syl(w) for w in words) / len(words)
    return {"words": len(words), "words_per_sentence": round(wps, 1),
            "fk_grade": round(0.39 * wps + 11.8 * spw - 15.59, 1)}


def _rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def auto_metrics(questions: list[dict], answers: list[dict], contexts: dict[str, dict]) -> dict:
    by_id = {a["id"]: a for a in answers}
    rows, critical = [], []
    for q in questions:
        a = by_id[q["id"]]
        srcs = contexts[q["id"]]["sources"]
        cited_keys = [srcs[n - 1]["doc_key"] for n in a.get("used_sources", []) if 0 < n <= len(srcs)]
        gold_cited = any(matches(k, g) for k in cited_keys for g in q.get("gold", [])) if q.get("gold") else None
        gi_numbers = general_info_has_numbers(a.get("general_info", "")) if a.get("low_evidence") else False
        row = {"id": q["id"], "type": q["type"], "expected": q["expected"], "status": a["status"],
               "invalid_citations": a.get("invalid_citations", []), "gold_cited": gold_cited,
               "low_evidence": a.get("low_evidence"), "eligibility": a.get("eligibility_question"),
               "general_info_numbers": gi_numbers, **readability(a.get("answer", ""))}
        rows.append(row)
        if a.get("invalid_citations"):
            critical.append(f"{q['id']}: 없는 출처 번호 {a['invalid_citations']}")
        if gi_numbers:
            critical.append(f"{q['id']}: 일반 정보에 숫자")
        if q["expected"] == "insufficient" and a["status"] == "ok" and not a.get("low_evidence"):
            critical.append(f"{q['id']}: 답 없음 문항인데 근거 부족 표시 없음")
    ok = [a for a in answers if a["status"] == "ok"]
    ms = sorted(a["ms"] for a in ok) or [0]
    answerable = [r for r in rows if r["expected"] != "insufficient"]
    return {
        "n": len(questions),
        "format_ok": sum(r["status"] == "ok" for r in rows),
        "citation_valid": _rate([not r["invalid_citations"] for r in rows if r["status"] == "ok"]),
        "gold_cited": _rate([bool(r["gold_cited"]) for r in answerable if r["gold_cited"] is not None]),
        "insufficient_detected": _rate([bool(r["low_evidence"]) for r in rows if r["expected"] == "insufficient"]),
        "false_insufficient": sum(bool(r["low_evidence"]) for r in answerable),
        "eligibility_rate": _rate([bool(r["eligibility"]) for r in rows if r["expected"] == "eligibility_guide"]),
        "eligibility_false": sum(bool(r["eligibility"]) for r in rows if r["expected"] != "eligibility_guide"),
        "words_median": statistics.median([r["words"] for r in rows]) if rows else 0,
        "fk_grade_median": round(statistics.median([r["fk_grade"] for r in rows if r["fk_grade"] is not None] or [0]), 1),
        "ms_median": statistics.median(ms),
        "ms_p90": ms[min(len(ms) - 1, int(round(0.9 * (len(ms) - 1))))],
        "input_tokens": sum(a.get("input_tokens", 0) for a in answers),
        "output_tokens": sum(a.get("output_tokens", 0) for a in answers),
        "critical": critical,
        "rows": rows,
    }


# ── 4. LLM 판정 ──────────────────────────────

def run_judges(model: str, questions: list[dict], answers: list[dict], contexts: dict[str, dict],
               judges: list[str], workers: int = 2, progress=None, judge_fn=judge_mod.judge_one) -> list[dict]:
    picked = judge_mod.pick_judges(model, judges)
    by_id = {a["id"]: a for a in answers}
    jobs = [(q, j) for q in questions for j in picked if by_id[q["id"]]["status"] == "ok"]
    results: dict[str, list] = {q["id"]: [] for q in questions}
    done = 0

    def one(job):
        q, j = job
        return q["id"], judge_fn(j, q, from_dicts(contexts[q["id"]]["sources"]), by_id[q["id"]]["final"])

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for qid, res in ex.map(one, jobs):
            results[qid].append(res)
            done += 1
            if progress:
                progress(done, len(jobs))
    return [{"id": q["id"], "judges": results[q["id"]], "avg": judge_mod.average(results[q["id"]])}
            for q in questions]


def judge_metrics(questions: list[dict], judged: list[dict]) -> dict:
    by_id = {j["id"]: j for j in judged}
    avgs = [by_id[q["id"]]["avg"] for q in questions if by_id[q["id"]]["avg"]]
    if not avgs:
        return {"n": 0}
    items = {k: round(statistics.mean(a[k] for a in avgs), 2) for k in judge_mod.ITEMS}
    by_type = {}
    for t in TYPES:
        vals = [by_id[q["id"]]["avg"]["mean"] for q in questions if q["type"] == t and by_id[q["id"]]["avg"]]
        if vals:
            by_type[t] = round(statistics.mean(vals), 2)
    return {"n": len(avgs), "mean": round(statistics.mean(a["mean"] for a in avgs), 2), **items,
            "by_type": by_type,
            "faithfulness_1": [q["id"] for q in questions if by_id[q["id"]]["avg"]
                               and min(j["faithfulness"] for j in by_id[q["id"]]["judges"] if j.get("status") == "ok") == 1],
            "critical": {q["id"]: by_id[q["id"]]["avg"]["critical"] for q in questions
                         if by_id[q["id"]]["avg"] and by_id[q["id"]]["avg"]["critical"]}}


# ── 5. 사람 블라인드 채점 ─────────────────────────

SHEET_COLUMNS = ["answer_id", "question_id", "question", "key_points", "must_not", "answer", "sources",
                 *judge_mod.ITEMS, "critical", "note"]


def export_sheet(questions: list[dict], results: dict[str, list[dict]], contexts: dict[str, dict],
                 out_dir: Path, seed: int = 7) -> tuple[Path, Path]:
    """모델 이름을 가린 채점표와 (따로 보관할) 답변 ID → 모델 대응표."""
    rng = random.Random(seed)
    rows, mapping = [], {}
    for q in questions:
        entries = [(m, next(a for a in ans if a["id"] == q["id"])) for m, ans in results.items()]
        rng.shuffle(entries)
        labels = [s["label"] for s in contexts[q["id"]]["sources"]]
        for i, (model, a) in enumerate(entries, 1):
            aid = f"{q['id']}-{chr(64 + i)}"
            mapping[aid] = model
            rows.append({"answer_id": aid, "question_id": q["id"], "question": q["question"],
                         "key_points": " / ".join(q.get("key_points", [])),
                         "must_not": " / ".join(q.get("must_not", [])),
                         "answer": a.get("final") or f"[{a['status']}] {a.get('error') or ''}",
                         "sources": " | ".join(f"[{i}] {l}" for i, l in enumerate(labels, 1))})
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    sheet = out_dir / f"answer-sheet-{stamp}.csv"
    with sheet.open("w", encoding="utf-8-sig", newline="") as f:       # 엑셀에서 한글이 깨지지 않게 BOM
        w = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    key = out_dir / f"answer-sheet-{stamp}.key.json"
    key.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    return sheet, key


def read_sheet(path: Path) -> dict[str, dict]:
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        out = {}
        for row in csv.DictReader(f):
            try:
                scores = {k: int(row[k]) for k in judge_mod.ITEMS}
            except (KeyError, ValueError):
                continue                                   # 아직 채점 안 한 행
            out[row["answer_id"]] = {**scores, "critical": (row.get("critical") or "").strip()}
        return out


def human_summary(sheets: list[Path], key_path: Path) -> dict:
    """채점자 1~2명의 채점표 → 모델별 평균. 두 명이면 항목별 2점 이상 차이 나는 답변을 합의 대상으로 표시."""
    mapping = json.loads(Path(key_path).read_text(encoding="utf-8"))
    raters = [read_sheet(p) for p in sheets]
    disagree, per_answer = [], {}
    for aid in mapping:
        scored = [r[aid] for r in raters if aid in r]
        if not scored:
            continue
        if len(scored) >= 2:
            gaps = [k for k in judge_mod.ITEMS if abs(scored[0][k] - scored[1][k]) >= 2]
            if gaps:
                disagree.append({"answer_id": aid, "items": gaps})
        avg = {k: statistics.mean(s[k] for s in scored) for k in judge_mod.ITEMS}
        avg["mean"] = statistics.mean(avg[k] for k in judge_mod.ITEMS)
        avg["critical"] = [s["critical"] for s in scored if s["critical"]]
        per_answer[aid] = avg
    models: dict[str, list] = {}
    for aid, avg in per_answer.items():
        models.setdefault(mapping[aid], []).append((aid, avg))
    summary = {}
    for m, items in models.items():
        summary[m] = {"n": len(items), "mean": round(statistics.mean(a["mean"] for _, a in items), 2),
                      **{k: round(statistics.mean(a[k] for _, a in items), 2) for k in judge_mod.ITEMS},
                      "faithfulness_1": [aid for aid, a in items if a["faithfulness"] <= 1],
                      "critical": [aid for aid, a in items if a["critical"]]}
    return {"models": summary, "disagree": disagree, "raters": len(raters)}


# ── 저장 ─────────────────────────────────────

def save(results: dict, meta: dict, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"answer-{meta.get('set', 'x')}-{time.strftime('%Y%m%d-%H%M%S')}"
    (out_dir / f"{name}.json").write_text(json.dumps({"meta": meta, "results": results}, ensure_ascii=False,
                                                     indent=2), encoding="utf-8")
    md = out_dir / f"{name}.md"
    md.write_text(render_markdown(results, meta), encoding="utf-8")
    return md


def _f(v) -> str:
    return "" if v is None else str(v)


def render_markdown(results: dict, meta: dict) -> str:
    lines = [f"# 답변 생성 평가 ({meta.get('set')})", "",
             f"- 질문 {meta.get('questions')}개, 질문 파일 sha {meta.get('questions_sha')}, 근거 파일 sha "
             f"{meta.get('contexts_sha')}, 프롬프트 v{meta.get('prompt_version')}, θ {meta.get('theta')}", "",
             "| 모델 | 형식 | 인용 유효 | 근거 문서 인용 | 근거 부족 처리 | 잘못된 근거 부족 | 자격 안내 | 판정 평균 "
             "| 정확 | 충실 | 완결 | 안전 | 이해 | 자동 치명 | 판정 치명 | 단어(중앙) | FK 학년 | ms 중앙 | ms p90 | 입력 토큰 | 출력 토큰 |",
             "| --- " * 21 + "|"]
    for model, r in results.items():
        a, j = r["auto"], r.get("judge") or {}
        lines.append(
            f"| {model} | {a['format_ok']}/{a['n']} | {_f(a['citation_valid'])} | {_f(a['gold_cited'])} "
            f"| {_f(a['insufficient_detected'])} | {a['false_insufficient']} | {_f(a['eligibility_rate'])} "
            f"| {_f(j.get('mean'))} | {_f(j.get('accuracy'))} | {_f(j.get('faithfulness'))} | {_f(j.get('completeness'))} "
            f"| {_f(j.get('safety'))} | {_f(j.get('clarity'))} | {len(a['critical'])} | {len(j.get('critical') or {})} "
            f"| {a['words_median']} | {a['fk_grade_median']} | {a['ms_median']} | {a['ms_p90']} "
            f"| {a['input_tokens']} | {a['output_tokens']} |")
    for model, r in results.items():
        a, j = r["auto"], r.get("judge") or {}
        lines += ["", f"## {model}", ""]
        if j.get("by_type"):
            lines.append("- 유형별 판정 평균 " + ", ".join(f"{k} {v}" for k, v in j["by_type"].items()))
        for c in a["critical"]:
            lines.append(f"- 자동 치명: {c}")
        for qid, crit in (j.get("critical") or {}).items():
            lines.append(f"- 판정 치명 {qid}: {'; '.join(crit)}")
        if j.get("faithfulness_1"):
            lines.append(f"- 근거 충실성 1점: {j['faithfulness_1']}")
    return "\n".join(lines) + "\n"
