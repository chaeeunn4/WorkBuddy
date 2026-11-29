"""처리된 문서들을 묶어 청크를 만들고, 검증된 묶음(release)만 CURRENT로 올린다.

    data/processed/releases/
        20261127-153000/
            documents.jsonl   모든 검색 문서 (한국어 짝·see_also 등 전체 필드, 검색 후 문서 조회용)
            chunks.jsonl      검색 단위 (벡터 DB에 넣을 것)
            manifest.json     입력 해시, 설정, 개수, 점검 결과, 직전 CURRENT와의 차이
            report.md
        CURRENT               지금 서비스가 쓰는 release id 한 줄

흐름: statutes / guidebook / curated → `chunks`(새 release) → report 확인 → `promote` → CURRENT 교체.
벡터 DB(다음 단계)는 CURRENT가 가리키는 release만 읽는다. 문제가 생기면 `promote <이전 id>`로 되돌린다.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from preprocess import chunking, raw_store, settings

RELEASES = settings.PROCESSED / "releases"
CONFIG_PATH = settings.REFERENCE / "chunking.json"
INPUTS = {
    "statutes": settings.PROCESSED / "statutes" / "documents.jsonl",
    "guidebook": settings.PROCESSED / "guidebook" / "documents.jsonl",
    "curated": settings.PROCESSED / "curated" / "documents.jsonl",
}
SKIP_STATUS = {"deleted"}      # 내용이 없는 문서. 나머지 status는 모두 넣고 검색 단계에서 거른다.
CHUNK_FIELDS = ("doc_key", "source", "lang", "topic", "status", "kind", "title", "as_of",
                "law", "article_no", "group", "see_also", "related_conditions", "translation")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def corpus_of(doc: dict) -> str:
    if doc.get("article_no"):
        return "statute"
    return "note" if doc.get("kind") == "note" else "guidebook"


def make_chunks(docs: list[dict], config: dict) -> list[dict]:
    target, max_chars = config["target_chars"], config["max_chars"]
    chunks: list[dict] = []
    for doc in docs:
        if doc.get("status") in SKIP_STATUS or not doc.get("text", "").strip():
            continue
        header = chunking.header_for(doc)
        bodies = chunking.split(doc, target, max_chars)
        pages = doc.get("location", {}).get("pages") or \
            ([doc["location"]["page"]] if doc.get("location", {}).get("page") else [])
        for i, body in enumerate(bodies, 1):
            part = f" (part {i}/{len(bodies)})" if len(bodies) > 1 else ""
            row = {"chunk_id": f"{doc['doc_key']}#{i}", "corpus": corpus_of(doc), "part": i,
                   "parts": len(bodies), "text": f"{header}{part}\n{body}", "pages": pages}
            row.update({k: doc.get(k) for k in CHUNK_FIELDS if doc.get(k) not in (None, [], "")})
            if doc.get("kind") in ("subsection", "section", "cases", "wrapup", "reference", "note") \
                    and doc.get("notes"):
                row["answer_notes"] = doc["notes"]          # 가이드북·별표 notes = 답변 안내 문장
            chunks.append(row)
    return chunks


def check(docs: list[dict], chunks: list[dict], config: dict) -> dict[str, dict]:
    keys = Counter(d["doc_key"] for d in docs)
    groups = {d["group"] for d in docs if d.get("group")}
    too_long = [c["chunk_id"] for c in chunks if len(c["text"]) > config["max_chars"] + config["header_allowance"]]
    dangling = sorted({g for d in docs for g in d.get("see_also", []) if g not in groups})
    chunked = {c["doc_key"] for c in chunks}
    missing = [d["doc_key"] for d in docs if d["doc_key"] not in chunked
               and d.get("status") not in SKIP_STATUS and d.get("text", "").strip()]
    return {
        "unique_doc_keys": {"ok": all(n == 1 for n in keys.values()),
                            "detail": [k for k, n in keys.items() if n > 1]},
        "chunk_length": {"ok": not too_long, "detail": too_long},
        "see_also_targets": {"ok": not dangling, "detail": dangling},
        "every_doc_chunked": {"ok": not missing, "detail": missing},
        "no_empty_chunk": {"ok": all(c["text"].split("\n", 1)[-1].strip() for c in chunks), "detail": []},
    }


def current_id(root: Path | None = None) -> str | None:
    path = (root or RELEASES) / "CURRENT"
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def list_releases(root: Path | None = None) -> list[str]:
    root = root or RELEASES
    return sorted(p.name for p in root.iterdir() if (p / "manifest.json").exists()) if root.exists() else []


def diff(old: list[dict], new: list[dict]) -> dict:
    """청크 id 기준 차이. 본문뿐 아니라 topic·status 같은 메타데이터가 바뀌어도 changed로 센다."""
    before = {c["chunk_id"]: json.dumps(c, sort_keys=True, ensure_ascii=False) for c in old}
    after = {c["chunk_id"]: json.dumps(c, sort_keys=True, ensure_ascii=False) for c in new}
    return {"added": sorted(after.keys() - before.keys()),
            "removed": sorted(before.keys() - after.keys()),
            "changed": sorted(k for k in after.keys() & before.keys() if after[k] != before[k])}


def build(root: Path | None = None, inputs: dict[str, Path] | None = None,
          config_path: Path | None = None, release_id: str | None = None) -> dict:
    root = root or RELEASES
    inputs = inputs or INPUTS
    config = json.loads((config_path or CONFIG_PATH).read_text(encoding="utf-8"))
    missing = [name for name, path in inputs.items() if not path.exists()]
    if missing:
        raise SystemExit(f"먼저 만들어야 하는 문서: {', '.join(missing)} "
                         f"(python -m preprocess {' / '.join(missing)})")
    docs: list[dict] = []
    for path in inputs.values():
        docs += read_jsonl(path)
    chunks = make_chunks(docs, config)
    checks = check(docs, chunks, config)

    release_id = release_id or raw_store.now_kst().strftime("%Y%m%d-%H%M%S")
    out = root / release_id
    if out.exists():
        raise SystemExit(f"이미 있는 release입니다: {out}")
    out.mkdir(parents=True)
    for name, rows in (("documents.jsonl", docs), ("chunks.jsonl", chunks)):
        with (out / name).open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")

    prev = current_id(root)
    changes = diff(read_jsonl(root / prev / "chunks.jsonl"), chunks) if prev else None
    lengths = sorted(len(c["text"]) for c in chunks)
    manifest = {
        "release_id": release_id,
        "created_at": raw_store.now_kst().isoformat(timespec="seconds"),
        "config": config,
        "inputs": {name: {"path": str(path.relative_to(settings.ROOT)) if path.is_relative_to(settings.ROOT)
                          else str(path), "sha256": _sha256(path)} for name, path in inputs.items()},
        "chunks_sha256": _sha256(out / "chunks.jsonl"),
        "counts": {
            "documents": len(docs),
            "chunks": len(chunks),
            "by_corpus": dict(Counter(c["corpus"] for c in chunks)),
            "by_status": dict(Counter(c["status"] for c in chunks)),
            "by_topic": dict(Counter(c["topic"] for c in chunks)),
            "split_documents": len({c["doc_key"] for c in chunks if c["parts"] > 1}),
            "length": {"min": lengths[0], "median": lengths[len(lengths) // 2], "max": lengths[-1]}
            if lengths else {},
        },
        "checks": checks,
        "ok": all(c["ok"] for c in checks.values()),
        "compared_to": prev,
        "changes": None if changes is None else {k: len(v) for k, v in changes.items()},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report.md").write_text(render_markdown(manifest, changes), encoding="utf-8")
    return manifest


def promote(release_id: str | None = None, root: Path | None = None, force: bool = False) -> str:
    root = root or RELEASES
    ids = list_releases(root)
    if not ids:
        raise SystemExit("release가 없습니다. 먼저 python -m preprocess chunks")
    release_id = release_id or ids[-1]
    if release_id not in ids:
        raise SystemExit(f"없는 release입니다: {release_id} (있는 것: {', '.join(ids)})")
    manifest = json.loads((root / release_id / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["ok"] and not force:
        failed = [k for k, v in manifest["checks"].items() if not v["ok"]]
        raise SystemExit(f"점검 실패 항목이 있어 올리지 않습니다: {failed} (무시하려면 --force)")
    if _sha256(root / release_id / "chunks.jsonl") != manifest["chunks_sha256"]:
        raise SystemExit("chunks.jsonl이 만들어진 뒤 바뀌었습니다. 다시 만드세요.")
    tmp = root / "CURRENT.tmp"
    tmp.write_text(release_id + "\n", encoding="utf-8")
    tmp.replace(root / "CURRENT")          # 한 번에 바꿔서 읽는 쪽이 반쯤 쓴 파일을 보지 않게 함
    return release_id


def render_markdown(m: dict, changes: dict | None) -> str:
    c = m["counts"]
    lines = [f"# release {m['release_id']}", "",
             f"- 문서 {c['documents']}개 → 청크 {c['chunks']}개 (나뉜 문서 {c['split_documents']}개)",
             f"- 길이(글자) {c['length']}, 설정 target {m['config']['target_chars']} / max {m['config']['max_chars']}",
             f"- corpus {c['by_corpus']}", f"- status {c['by_status']}", f"- topic {c['by_topic']}", "",
             "## 점검", "", "| 항목 | 결과 | 내용 |", "| --- | --- | --- |"]
    for name, r in m["checks"].items():
        lines.append(f"| {name} | {'통과' if r['ok'] else '실패'} | {', '.join(map(str, r['detail'][:10]))} |")
    lines += ["", f"→ promote {'가능' if m['ok'] else '불가 (점검 실패)'}", ""]
    if changes is None:
        lines.append("## 직전 CURRENT와 차이\n\n- 첫 release")
    else:
        lines += [f"## 직전 CURRENT({m['compared_to']})와 차이", ""]
        for kind in ("added", "removed", "changed"):
            items = changes[kind]
            lines.append(f"- {kind} {len(items)}: {', '.join(items[:20])}" + (" …" if len(items) > 20 else ""))
    return "\n".join(lines) + "\n"
