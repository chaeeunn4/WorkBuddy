"""자료 목록(data/reference/corpus.json) 읽기.

각 자료(source)는 종류(kind)와 역할(role)을 가진다.
    kind: statute_en | statute_ko | wage_notice | guidebook | annex
    role: search(검색 대상) | reference(근거·검증용)
"""

from __future__ import annotations

import json
from pathlib import Path

from preprocess import settings

KINDS = {"statute_en", "statute_ko", "wage_notice", "guidebook", "annex"}
ROLES = {"search", "reference"}


def load(path: Path | None = None) -> dict[str, dict]:
    raw = json.loads((path or settings.CORPUS_PATH).read_text(encoding="utf-8"))
    sources = raw["sources"]
    for sid, cfg in sources.items():
        if cfg.get("kind") not in KINDS:
            raise ValueError(f"{sid}: 알 수 없는 kind {cfg.get('kind')!r}")
        if cfg.get("role") not in ROLES:
            raise ValueError(f"{sid}: 알 수 없는 role {cfg.get('role')!r}")
        pair = cfg.get("pair")
        if pair and pair not in sources:
            raise ValueError(f"{sid}: pair {pair!r}가 sources에 없습니다.")
    return sources


def get(source_id: str, path: Path | None = None) -> dict:
    sources = load(path)
    if source_id not in sources:
        raise SystemExit(f"corpus.json에 없는 자료입니다: {source_id}. 등록 가능한 이름: {', '.join(sources)}")
    return sources[source_id]


def of_kind(kind: str, path: Path | None = None) -> dict[str, dict]:
    return {sid: cfg for sid, cfg in load(path).items() if cfg["kind"] == kind}
