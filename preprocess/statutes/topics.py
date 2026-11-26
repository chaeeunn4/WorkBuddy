"""조문 주제(topic) 태그. 범위 판단은 검색 단계의 정책 파일이 하고, 여기서는 태그만 붙인다.

data/reference/statute_topics.json
    { "<law_id>": { "chapters": {"4": "working_hours", ...},
                    "articles": {"23": "dismissal", ...},
                    "default": "other" } }
"""

from __future__ import annotations

import json
from pathlib import Path

from preprocess import settings


def load(path: Path | None = None) -> dict:
    return json.loads((path or settings.TOPICS_PATH).read_text(encoding="utf-8"))


def topic_for(law_id: str, article_no: str, chapter_no: str | None, table: dict) -> str:
    cfg = table.get(law_id, {})
    if article_no in cfg.get("articles", {}):
        return cfg["articles"][article_no]
    if chapter_no and chapter_no in cfg.get("chapters", {}):
        return cfg["chapters"][chapter_no]
    return cfg.get("default", "other")
