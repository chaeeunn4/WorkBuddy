"""등록된 법령 PDF 전체를 파싱하고 한·영 대조 결과를 저장한다.

data/processed/statutes/
    documents.jsonl     검색 대상 영문 조문 (조문 1개 = 문서 1개, topic·status·한국어 짝 포함)
    reference_ko.jsonl  근거·검증용 한국어 조문 (현행 + 시행 예정)
    report.json         입력 스냅샷, 개수, status 집계, 경고
    report.md           사람이 읽는 요약
결과는 원본에서 언제든 다시 만들 수 있으므로 실행할 때마다 덮어쓴다.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from preprocess import pdftext, raw_store, settings, sources
from preprocess.statutes import compare, parse_en, parse_ko, topics
from preprocess.statutes.models import Statute

OUT_DIR = settings.PROCESSED / "statutes"


def _parse(kind: str, pdf: Path) -> Statute:
    pages = pdftext.pages(pdf)
    return parse_en.parse(pages) if kind == "statute_en" else parse_ko.parse(pages)


def build(corpus: dict[str, dict] | None = None, raw_root: Path | None = None,
          out_dir: Path | None = None, topic_table: dict | None = None,
          parser=_parse) -> dict:
    corpus = corpus or sources.load()
    topic_table = topic_table if topic_table is not None else topics.load()
    out_dir = out_dir or OUT_DIR

    parsed: dict[str, Statute] = {}
    inputs: dict[str, dict] = {}
    missing: list[str] = []
    for sid, cfg in corpus.items():
        if cfg["kind"] not in ("statute_en", "statute_ko"):
            continue
        snap = raw_store.latest(sid, raw_root)
        if snap is None:
            missing.append(sid)
            continue
        if not snap.verify():
            raise SystemExit(f"{sid}: 원본 해시가 맞지 않습니다 ({snap.path}). 다시 등록하세요.")
        parsed[sid] = parser(cfg["kind"], snap.pdf)
        inputs[sid] = {"snapshot_id": snap.snapshot_id, "sha256": snap.manifest["sha256"],
                       "original_name": snap.manifest["original_name"]}

    documents: list[dict] = []
    reference: list[dict] = []
    summary: dict[str, dict] = {}
    for sid, statute in parsed.items():
        cfg = corpus[sid]
        law_id = cfg["law"]
        if cfg["kind"] == "statute_ko":
            for art in [*statute.articles, *statute.pending]:
                reference.append({
                    "doc_key": f"{law_id}:{art.no}" + (f"@{art.pending_effective}" if art.pending_effective else ""),
                    "source": sid, "law": law_id, "lang": "ko", "role": "reference",
                    "law_title": statute.title, "enforcement_date": statute.enforcement_date,
                    **asdict(art), "text": art.text,
                })
            summary[sid] = {"articles": len(statute.articles), "pending": len(statute.pending),
                            "enforcement_date": statute.enforcement_date,
                            "warnings": statute.warnings}
            continue

        pair_id = cfg.get("pair")
        ko = parsed.get(pair_id) if pair_id else None
        ko_by_no = ko.by_no() if ko else {}
        ko_pending = {p.no: p for p in ko.pending} if ko else {}
        statuses: Counter = Counter()
        for art in statute.articles:
            status, detail = compare.decide(art, statute.enforcement_date, ko)
            statuses[status] += 1
            ko_art = ko_by_no.get(art.no)
            pend = ko_pending.get(art.no)
            documents.append({
                "doc_key": f"{law_id}:{art.no}",
                "source": sid,
                "law": law_id,
                "law_title": cfg.get("title") or statute.title,
                "lang": "en",
                "role": cfg["role"],
                "topic": topics.topic_for(law_id, art.no, art.chapter_no, topic_table),
                "status": status,
                "status_detail": detail,
                "article_no": art.no,
                "article_title": art.title,
                "chapter_no": art.chapter_no,
                "chapter_title": art.chapter_title,
                "paragraphs": [asdict(p) for p in art.paragraphs],
                "text": art.text,
                "notes": art.notes,
                "location": {"article": art.no, "page": art.page},
                "as_of": statute.enforcement_date,
                "pair": None if ko_art is None else {
                    "source": pair_id,
                    "title": ko_art.title,
                    "text": ko_art.text,
                    "enforcement_date": ko.enforcement_date,
                    "pending": None if pend is None else {
                        "effective": pend.pending_effective, "text": pend.text},
                },
            })
        ko_only = sorted(set(ko_by_no) - {a.no for a in statute.articles}) if ko else []
        summary[sid] = {"articles": len(statute.articles), "enforcement_date": statute.enforcement_date,
                        "pair": pair_id, "status": dict(statuses), "ko_only": ko_only,
                        "warnings": statute.warnings}

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(out_dir / "documents.jsonl", documents)
    _write_jsonl(out_dir / "reference_ko.jsonl", reference)
    report = {"generated_at": raw_store.now_kst().isoformat(timespec="seconds"),
              "inputs": inputs, "not_registered": missing, "sources": summary,
              "review": [
                  {k: d[k] for k in ("doc_key", "article_title", "topic", "status")}
                  | {"reason": d["status_detail"].get("reason")}
                  for d in documents if d["status"] in ("stale", "amended_pending", "unmatched")
              ]}
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    (out_dir / "report.md").write_text(render_markdown(report), encoding="utf-8")
    return report


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def render_markdown(report: dict) -> str:
    lines = ["# 법령 전처리 보고서", "", f"생성: {report['generated_at']}", ""]
    if report["not_registered"]:
        lines += [f"- 등록되지 않은 자료: {', '.join(report['not_registered'])}", ""]
    lines += ["| 자료 | 시행일 | 조문 수 | status | 경고 |", "| --- | --- | --- | --- | --- |"]
    for sid, s in report["sources"].items():
        status = ", ".join(f"{k} {v}" for k, v in sorted(s.get("status", {}).items())) or \
            f"시행 예정 {s.get('pending', 0)}"
        lines.append(f"| {sid} | {s.get('enforcement_date')} | {s['articles']} | {status} | "
                     f"{len(s.get('warnings', []))} |")
    if report["review"]:
        lines += ["", "## 확인할 조문", "", "| 조문 | 제목 | topic | status | 사유 |",
                  "| --- | --- | --- | --- | --- |"]
        for r in report["review"]:
            lines.append(f"| {r['doc_key']} | {r['article_title']} | {r['topic']} | {r['status']} | "
                         f"{r['reason'] or ''} |")
    for sid, s in report["sources"].items():
        if s.get("ko_only"):
            lines += ["", f"- {sid}: 한국어에만 있는 조문 {s['ko_only']}"]
        for w in s.get("warnings", [])[:10]:
            lines.append(f"- {sid} 경고: {w}")
    return "\n".join(lines) + "\n"
