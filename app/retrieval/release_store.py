"""전처리가 만든 release(문서·청크) 읽기. 서비스는 CURRENT가 가리키는 release만 쓴다."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from app.retrieval.config import RELEASES


@dataclass
class Release:
    release_id: str
    path: Path
    chunks: dict[str, dict]          # chunk_id → 청크
    docs: dict[str, dict]            # doc_key → 문서 (한국어 짝·see_also 포함)
    groups: dict[str, list[str]]     # group → doc_key 목록 (부록 묶음)
    chunks_sha256: str


def _jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def current_id(root: Path | None = None) -> str:
    path = (root or RELEASES) / "CURRENT"
    if not path.exists():
        raise FileNotFoundError("CURRENT가 없습니다. python -m preprocess chunks → promote 를 먼저 실행하세요.")
    return path.read_text(encoding="utf-8").strip()


def load(release_id: str | None = None, root: Path | None = None) -> Release:
    root = root or RELEASES
    rid = release_id or current_id(root)
    path = root / rid
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    chunks = {c["chunk_id"]: c for c in _jsonl(path / "chunks.jsonl")}
    docs = {d["doc_key"]: d for d in _jsonl(path / "documents.jsonl")}
    groups: dict[str, list[str]] = defaultdict(list)
    for d in docs.values():
        if d.get("group"):
            groups[d["group"]].append(d["doc_key"])
    return Release(rid, path, chunks, docs, dict(groups), manifest["chunks_sha256"])
