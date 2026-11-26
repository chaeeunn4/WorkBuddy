"""문서 → 청크 (검색 단위로 자르기).

구조를 먼저 따른다.
- 법령: 조문 하나 = 청크 하나. max_chars를 넘으면 항 단위로, 항도 넘으면 호(줄)·문장 단위로 나눈다.
- 가이드북: 문서의 줄(제목·소제목·문단)을 target_chars까지 모은다. 제목 줄이 청크 끝에 홀로 남지
  않도록 다음 청크로 넘긴다.
- 부록·별표 문장: 짧아서 문서 하나 = 청크 하나.
모든 청크 앞에 머리말(법령명·조문 제목, 가이드북 breadcrumb)을 붙여, 청크만 봐도 어디 내용인지 알게 한다.
청크끼리 겹치게(overlap) 자르지 않는다. 앞뒤 맥락은 doc_key로 문서를 찾아 보충한다.
"""

from __future__ import annotations

import re

SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'“‘])")
CLAUSE = re.compile(r"(?<=;)\s+")
TERMINAL = (".", "!", "?", ":", ")", "”", "\"")


def split_sentences(text: str) -> list[str]:
    return [s for s in SENTENCE_END.split(text) if s.strip()]


def _fit(block: str, max_chars: int) -> list[str]:
    """max_chars보다 긴 덩어리를 줄 → 문장 → ';' 단위로 쪼갠다. 그래도 길면 그대로 둔다."""
    if len(block) <= max_chars:
        return [block]
    lines = block.split("\n")
    if len(lines) > 1:
        return [piece for line in lines for piece in _fit(line, max_chars)]
    sentences = split_sentences(block)
    if len(sentences) > 1:
        return [piece for sentence in sentences for piece in _fit(sentence, max_chars)]
    clauses = CLAUSE.split(block)              # 한 문장이 (a); (b); …로 길게 이어지는 조문
    return [c for c in clauses if c.strip()] if len(clauses) > 1 else [block]


def _looks_like_heading(block: str) -> bool:
    b = block.strip()
    return len(b) <= 80 and not b.endswith(TERMINAL[:3])


def pack(blocks: list[str], target_chars: int, max_chars: int, headings: bool = False) -> list[str]:
    """덩어리를 순서대로 모아 target_chars 근처의 청크로 만든다.
    headings=True(가이드북)면 제목처럼 보이는 줄이 청크 끝에 남지 않게 다음 청크로 넘긴다."""
    is_heading = _looks_like_heading if headings else (lambda _: False)
    pieces = [p for b in blocks if b.strip() for p in _fit(b.strip(), max_chars)]
    chunks: list[list[str]] = []
    current: list[str] = []
    size = 0
    for piece in pieces:
        only_headings = bool(current) and all(is_heading(c) for c in current)
        if current and not only_headings and size + len(piece) + 1 > target_chars \
                and size + len(piece) + 1 > max_chars // 2:
            carry: list[str] = []
            while current and is_heading(current[-1]) and len(current) > 1:
                carry.insert(0, current.pop())          # 제목은 뒤 내용과 함께
            chunks.append(current)
            current, size = carry, sum(len(c) + 1 for c in carry)
        current.append(piece)
        size += len(piece) + 1
    if current:
        if chunks and size < target_chars // 4 and sum(len(c) + 1 for c in chunks[-1]) + size <= max_chars:
            chunks[-1].extend(current)                   # 너무 짧은 꼬리는 앞 청크에 붙임
        else:
            chunks.append(current)
    return ["\n".join(c) for c in chunks]


def statute_header(doc: dict) -> str:
    title = f" ({doc['article_title']})" if doc.get("article_title") else ""
    return f"{doc.get('law_title') or doc['law']}, Article {doc['article_no']}{title}"


def split_statute(doc: dict, target_chars: int, max_chars: int) -> list[str]:
    if len(doc["text"]) <= max_chars:
        return [doc["text"]]
    blocks = [p.strip() for p in doc["text"].split("\n(") if p.strip()]
    blocks = [b if i == 0 or b.startswith("(") else "(" + b for i, b in enumerate(blocks)]
    return pack(blocks, target_chars, max_chars)


def split_guidebook(doc: dict, target_chars: int, max_chars: int) -> list[str]:
    if len(doc["text"]) <= max_chars:
        return [doc["text"]]
    return pack(doc["text"].split("\n"), target_chars, max_chars, headings=True)


def header_for(doc: dict) -> str:
    if doc.get("article_no"):
        return statute_header(doc)
    if doc.get("kind") == "note":
        return f"{doc['breadcrumb'][0]} - {doc['title']} (unofficial summary)"
    if doc.get("kind") == "reference":
        return "Financial Guidebook for Foreigners in Korea > " + " > ".join(doc["breadcrumb"][:2])
    return "Financial Guidebook for Foreigners in Korea > " + " > ".join(b for b in doc["breadcrumb"] if b)


def split(doc: dict, target_chars: int, max_chars: int) -> list[str]:
    if doc.get("article_no"):
        return split_statute(doc, target_chars, max_chars)
    if doc.get("kind") in ("note", "reference"):
        return [doc["text"]]
    return split_guidebook(doc, target_chars, max_chars)
