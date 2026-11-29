"""국가법령정보센터 영문 법령 PDF 파서.

구조: CHAPTER → Article N (Title) → (1) 항 → 1. 호
- 표지(첫 쪽), 쪽 머리글 「…」, 바닥글, 담당 부서 줄(한글 포함 줄)은 지운다.
- 개정 표기 <Amended on …>, [This Article …], [Enforcement Date] … 는 본문에서 떼어 notes로 옮긴다.
- 줄 맨 앞에 'Article 20 (1)'처럼 괄호 안이 숫자인 것은 본문 속 인용이므로 조문 시작으로 보지 않는다.
"""

from __future__ import annotations

import re

from preprocess.statutes.common import (EN_MONTHS, en_dates, iso, join_lines, roman_to_int,
                                        strip_page_furniture)
from preprocess.statutes.models import Article, Paragraph, Statute

HANGUL = re.compile(r"[가-힣]")
RUNNING_HEADER = re.compile(r"^「.*」$")
CHAPTER = re.compile(r"^CHAPTER\s+([IVXL]+)(?:-(\d+))?\s*(.*)$")
ARTICLE = re.compile(r"^Article\s+(\d+(?:-\d+)?)\s+\((.*)$")
ARTICLE_DELETED = re.compile(r"^Article\s+(\d+(?:-\d+)?)\s+Deleted\.?(.*)$")
ENF_DATE = re.compile(r"\[Enforcement Date\s+(\d{1,2})\.\s*([A-Z][a-z]{2})[a-z]*,?\s*(\d{4})\.?\]")
LAW_NO = re.compile(r"\[((?:Act|Presidential Decree|Ordinance)[^\]]*?No\.\s*\d+)")
PARA = re.compile(r"^\((\d+)\)\s*")
SUBPARA = re.compile(r"^\d+(?:-\d+)?\.\s")
NOTE_ANGLE = re.compile(r"\s*<[^<>]*\d{4}[^<>]*>")
NOTE_BRACKET = re.compile(r"\s*\[(?:This Article|Title|Moved|Newly|Wholly|Article)[^\[\]]*\]")
ENF_NOTE = re.compile(r"\s*\[Enforcement Date\]\s*(.*)$", re.S)


def _drop(line: str) -> bool:
    return bool(HANGUL.search(line) or RUNNING_HEADER.match(line))


def _starts_block(line: str) -> bool:
    return bool(PARA.match(line) or SUBPARA.match(line))


def _split_title(rest: str, following: list[str]) -> tuple[str, str, int] | None:
    """'Holidays) (1) An employer…' → (제목, 본문, 이어 붙인 줄 수). 조문 시작이 아니면 None."""
    buf, used = rest, 0
    while ")" not in buf and used < 2 and used < len(following):
        buf += " " + following[used]
        used += 1
    if ")" not in buf:
        return None
    title, body = buf.split(")", 1)
    title = title.strip()
    if not re.search(r"[A-Za-z]", title) or re.fullmatch(r"[\d\s,]+", title):
        return None
    return title, body.strip(), used


def _paragraphs(body: str) -> tuple[list[Paragraph], list[str]]:
    notes: list[str] = []
    m = ENF_NOTE.search(body)
    if m:
        notes.append("[Enforcement Date] " + m.group(1).strip())
        body = body[:m.start()]
    for pattern in (NOTE_ANGLE, NOTE_BRACKET):
        notes.extend(x.strip() for x in pattern.findall(body))
        body = pattern.sub("", body)
    paras: list[Paragraph] = []
    for line in body.split("\n"):
        line = line.strip()
        if not line:
            continue
        pm = PARA.match(line)
        if pm:
            paras.append(Paragraph(pm.group(1), line[pm.end():].strip()))
        elif paras:
            paras[-1].text += "\n" + line
        else:
            paras.append(Paragraph(None, line))
    return paras, notes


def parse(pages: list[str]) -> Statute:
    warnings: list[str] = []
    first = pages[0] if pages else ""
    enf = ENF_DATE.search(" ".join(pages[:2]).replace("\n", " "))
    enforcement = iso(enf.group(3), EN_MONTHS[enf.group(2)], enf.group(1)) if enf else None
    if not enforcement:
        warnings.append("시행일(Enforcement Date)을 찾지 못함")
    law_no = LAW_NO.search(" ".join(pages[:2]).replace("\n", " "))
    title_line = next((ln.strip() for ln in first.split("\n")
                       if ln.strip() and not HANGUL.search(ln) and ln.strip().isupper()), "")

    body_pages = pages[1:] if "Article" not in first else pages
    lines = strip_page_furniture(body_pages, _drop)
    offset = 1 if body_pages is not pages else 0

    articles: list[Article] = []
    chapter_no = chapter_title = None
    current: dict | None = None

    def close() -> None:
        if current is None:
            return
        body = join_lines(current["lines"], _starts_block)
        paras, notes = _paragraphs(body)
        art = Article(no=current["no"], title=current["title"], chapter_no=current["ch_no"],
                      chapter_title=current["ch_title"], paragraphs=paras, notes=notes,
                      amended_dates=sorted(set(d for n in notes if not n.startswith("[Enforcement Date]")
                                               for d in en_dates(n))),
                      deleted=current["deleted"], page=current["page"])
        articles.append(art)

    i = 0
    seen_body = False
    while i < len(lines):
        page_no, line = lines[i]
        page_no += offset
        cm = CHAPTER.match(line)
        if cm:
            close(); current = None
            chapter_no = str(roman_to_int(cm.group(1))) + (f"-{cm.group(2)}" if cm.group(2) else "")
            chapter_title = cm.group(3).strip() or None
            seen_body = True
            i += 1
            continue
        dm = ARTICLE_DELETED.match(line)
        am = ARTICLE.match(line)
        split = _split_title(am.group(2), [ln for _, ln in lines[i + 1:i + 3]]) if am else None
        if dm or split:
            close()
            seen_body = True
            if dm:
                current = {"no": dm.group(1), "title": "Deleted", "lines": [dm.group(2).strip()],
                           "deleted": True, "ch_no": chapter_no, "ch_title": chapter_title,
                           "page": page_no}
            else:
                title, body, used = split
                current = {"no": am.group(1), "title": title, "lines": [body] if body else [],
                           "deleted": False, "ch_no": chapter_no, "ch_title": chapter_title,
                           "page": page_no}
                i += used
            i += 1
            continue
        if current is not None:
            current["lines"].append(line)
        elif seen_body:
            warnings.append(f"조문 밖 텍스트(p.{page_no}): {line[:60]}")
        i += 1
    close()

    seen: set[str] = set()
    unique: list[Article] = []
    for art in articles:
        if art.no in seen:
            warnings.append(f"Article {art.no}가 두 번 나옴 (두 번째는 버림)")
            continue
        seen.add(art.no)
        unique.append(art)

    return Statute(lang="en", title=title_line, enforcement_date=enforcement,
                   number=law_no.group(1) if law_no else None, articles=unique,
                   warnings=warnings)
