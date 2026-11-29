"""별표1·2 정리 문장(data/reference/curated_notes.json) → 검색 문서.

공식 영어판이 없는 별표는 PDF를 통째로 번역하지 않고, 서비스 범위에 필요한 내용만
사람이 확인한 영어 문장으로 둔다. 이 모듈은 문장마다 근거가 등록된 별표 PDF에 실제로
있는지 대조한다.

checks (없으면 source_ko 문장이 원문에 그대로 있는지 확인)
    contains     원문에 있어야 하는 구절 (공백 무시)
    listed       별표1 목록에 있어야 하는 조 번호 ('제N조' 또는 '제A조부터 제B조까지' 범위)
    not_listed   별표1 목록에 없어야 하는 조 번호
또한 별표 머리의 '<개정 YYYY. M. D.>'가 annexes[*].revised와 같은지 확인한다.

상태
    curated     대조 통과 + reviewed_by 기록됨 → 검색 대상 (답변에 '비공식 번역' 표시)
    unreviewed  대조 통과, 사람 검토 전 → 문서는 만들지만 scope_policy에서 제외
    대조 실패    문서로 내보내지 않고 report에 남긴다 (CLI 종료 코드 1)

data/processed/curated/
    documents.jsonl / report.json / report.md
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from preprocess import pdftext, raw_store, settings
from preprocess.statutes.common import iso

NOTES_PATH = settings.REFERENCE / "curated_notes.json"
OUT_DIR = settings.PROCESSED / "curated"
REVISED = re.compile(r"<\s*개정\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?\s*>")
ARTICLE = re.compile(r"제(\d+)조")
# 공백을 지운 텍스트 기준. 표 칸 때문에 '부'와 '터' 사이에 장 이름이 끼는 경우('제20조부제2장근로계약터제22조')와
# 끝 번호 뒤가 끊기는 경우('제47조부터제49제3장임금조까지')도 범위로 읽는다.
RANGE = re.compile(r"제(\d+)조부(?:제\d+장[가-힣]*)?터제(\d+)")
_space = re.compile(r"\s+")


def squash(text: str) -> str:
    """공백·줄바꿈을 모두 지운다 ('통상 근로\\n자의' → '통상근로자의')."""
    return _space.sub("", text)


def listed_articles(text: str) -> set[int]:
    """별표1 본문에 나오는 조 번호. 범위('제43조부터 제45조까지')는 펼친다."""
    flat = squash(text)
    found = {int(n) for n in ARTICLE.findall(flat)}
    for a, b in RANGE.findall(flat):
        found.update(range(int(a), int(b) + 1))
    return found


def check_note(note: dict, text: str) -> list[str]:
    """실패한 항목 목록 (비어 있으면 통과)."""
    checks = note.get("checks") or {"contains": [note["source_ko"]]}
    flat = squash(text)
    errors = [f"원문에 없음: {c}" for c in checks.get("contains", []) if squash(c) not in flat]
    if "listed" in checks or "not_listed" in checks:
        articles = listed_articles(text)
        errors += [f"목록에 없음: 제{n}조" for n in checks.get("listed", []) if n not in articles]
        errors += [f"목록에 있음(없어야 함): 제{n}조" for n in checks.get("not_listed", []) if n in articles]
    return errors


def revised_date(text: str) -> str | None:
    m = REVISED.search(text)
    return iso(*m.groups()) if m else None


def assemble(config: dict, texts: dict[str, str | None]) -> tuple[list[dict], dict]:
    """texts: {annex source id: 원문 텍스트 또는 None(미등록)}"""
    reviewed = bool(config.get("reviewed_by"))
    annexes = config["annexes"]
    annex_report: dict[str, dict] = {}
    for sid, cfg in annexes.items():
        text = texts.get(sid)
        found = revised_date(text) if text else None
        annex_report[sid] = {"registered": text is not None, "revised_expected": cfg["revised"],
                             "revised_found": found, "revised_ok": found == cfg["revised"]}

    docs: list[dict] = []
    results: list[dict] = []
    for note in config["notes"]:
        sid = note["source"]
        text = texts.get(sid)
        if text is None:
            errors = [f"{sid} 미등록"]
        else:
            errors = check_note(note, text)
            if not annex_report[sid]["revised_ok"]:
                errors.append(f"개정일 불일치: 기대 {annexes[sid]['revised']}, "
                              f"원문 {annex_report[sid]['revised_found']}")
        results.append({"id": note["id"], "ok": not errors, "errors": errors})
        if errors:
            continue
        annex = annexes[sid]
        docs.append({
            "doc_key": f"NOTE:{note['id']}",
            "source": sid,
            "lang": "en",
            "role": "search",
            "topic": note["topic"],
            "status": "curated" if reviewed else "unreviewed",
            "kind": "note",
            "title": note["title"],
            "breadcrumb": [annex["title_en"], note["item"]],
            "text": note["text"],
            "translation": "unofficial",
            "legal_basis": f"근로기준법 시행령 별표 {sid.split('_')[-1]} ({note['item']})",
            "location": {"annex": sid, "item": note["item"]},
            "as_of": annex["revised"],
            "related_conditions": note.get("related_conditions", []),
            "group": None,
            "see_also": [],
            "notes": [],
            "figures": [],
            "pair": {"lang": "ko", "text": note["source_ko"]},
        })
    report = {
        "reviewed_by": config.get("reviewed_by"),
        "reviewed_at": config.get("reviewed_at"),
        "annexes": annex_report,
        "notes": results,
        "documents": len(docs),
        "failed": [r["id"] for r in results if not r["ok"]],
    }
    return docs, report


def build(raw_root: Path | None = None, out_dir: Path | None = None,
          notes_path: Path | None = None) -> dict:
    config = json.loads((notes_path or NOTES_PATH).read_text(encoding="utf-8"))
    texts: dict[str, str | None] = {}
    inputs: dict[str, dict] = {}
    for sid in config["annexes"]:
        snap = raw_store.latest(sid, raw_root)
        if snap is None:
            texts[sid] = None
            continue
        if not snap.verify():
            raise SystemExit(f"{sid} 원본 해시가 맞지 않습니다 ({snap.path}). 다시 등록하세요.")
        texts[sid] = "\n".join(pdftext.pages(snap.pdf))
        inputs[sid] = {"snapshot_id": snap.snapshot_id, "sha256": snap.manifest["sha256"]}
    docs, report = assemble(config, texts)
    report = {"generated_at": raw_store.now_kst().isoformat(timespec="seconds"), "inputs": inputs, **report}
    out_dir = out_dir or OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "documents.jsonl").open("w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "report.md").write_text(render_markdown(report, docs), encoding="utf-8")
    return report


def render_markdown(report: dict, docs: list[dict]) -> str:
    reviewer = report["reviewed_by"] or "검토 전 (curated_notes.json의 reviewed_by가 비어 있음)"
    lines = ["# 별표 정리 문장 보고서", "", f"- 검토: {reviewer} {report['reviewed_at'] or ''}",
             f"- 문서 {report['documents']}개, 대조 실패 {len(report['failed'])}개", "", "## 별표 원본", ""]
    for sid, a in report["annexes"].items():
        state = "미등록" if not a["registered"] else ("일치" if a["revised_ok"] else "불일치")
        lines.append(f"- {sid}: 개정일 기대 {a['revised_expected']} / 원문 {a['revised_found']} → {state}")
    lines += ["", "## 문장별 대조", "", "| id | 결과 | 내용 |", "| --- | --- | --- |"]
    for r in report["notes"]:
        lines.append(f"| {r['id']} | {'통과' if r['ok'] else '실패'} | {'; '.join(r['errors'])} |")
    lines += ["", "## 문장 (검토용)", ""]
    for d in docs:
        lines += [f"### {d['doc_key']} ({d['location']['item']})", "", f"- EN: {d['text']}",
                  f"- KO: {d['pair']['text']}", ""]
    return "\n".join(lines) + "\n"
