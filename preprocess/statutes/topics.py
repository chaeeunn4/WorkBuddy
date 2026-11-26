"""조문 주제(topic) 태그. 범위 판단은 검색 단계의 정책 파일이 하고, 여기서는 태그만 붙인다.

data/reference/statute_topics.json
    { "<law_id>": { "chapters": {"4": "working_hours", ...},
                    "ranges":   [{"from": "2", "to": "6", "topic": "wages"}, ...],
                    "articles": {"23": "dismissal", ...},
                    "default": "other" } }

우선순위: articles(조 하나) > ranges(조 범위) > chapters(장) > default.
ranges는 장 구분이 없는 시행령처럼, 조 번호 구간으로 묶어야 하는 경우에 쓴다. '23-5'(제23조의5)는 23과 24 사이.
"""

from __future__ import annotations

import json
from pathlib import Path

from preprocess import settings


def load(path: Path | None = None) -> dict:
    return json.loads((path or settings.TOPICS_PATH).read_text(encoding="utf-8"))


def article_key(no: str) -> tuple[int, ...]:
    """'23-5' → (23, 5), '7' → (7,). 조 번호 순서 비교용."""
    return tuple(int(x) for x in no.split("-"))


def in_range(no: str, first: str, last: str) -> bool:
    """last는 '23'이면 23-5 같은 가지 조문까지 포함한다."""
    key = article_key(no)
    return article_key(first) <= key and key[:len(article_key(last))] <= article_key(last)


def topic_for(law_id: str, article_no: str, chapter_no: str | None, table: dict) -> str:
    cfg = table.get(law_id, {})
    if article_no in cfg.get("articles", {}):
        return cfg["articles"][article_no]
    for r in cfg.get("ranges", []):
        if in_range(article_no, r["from"], r["to"]):
            return r["topic"]
    if chapter_no and chapter_no in cfg.get("chapters", {}):
        return cfg["chapters"][chapter_no]
    return cfg.get("default", "other")
