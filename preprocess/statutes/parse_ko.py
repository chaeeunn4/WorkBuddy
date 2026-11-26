"""국가법령정보센터 한국어 법령 PDF 파서 (근거·검증용).

구조: 제N장 → 제N조(제목) / 제N조의M(제목) → ①② 항 → 1. 호
- 첫 쪽의 제목·시행일·담당 부서 줄, 쪽마다 나오는 법령명 머리글과 바닥글을 지운다.
- 같은 조문이 두 번 나오고 뒤에 '[시행일: YYYY. M. D.] 제N조'가 붙은 것은 시행 예정 판이다.
- 부칙은 파싱하지 않는다.
"""

from __future__ import annotations

import re

from preprocess.statutes.common import iso, join_lines, ko_dates, strip_page_furniture
from preprocess.statutes.models import Article, Paragraph, Statute

ENF = re.compile(r"\[시행\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?\]")
LAW_NO = re.compile(r"\[((?:법률|대통령령|고용노동부령|총리령|부령)\s*제\s*[\d]+호)")
CHAPTER = re.compile(r"^제(\d+)장(?:의(\d+))?\s+(.*)$")
ARTICLE = re.compile(r"^제(\d+)조(?:의(\d+))?\(([^)]*)\)\s*(.*)$")
ARTICLE_DELETED = re.compile(r"^제(\d+)조(?:의(\d+))?\s*삭제\s*(.*)$")
ADDENDA = re.compile(r"^부칙(?:\s|<|$)")
CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
PARA = re.compile(rf"^([{CIRCLED}])\s*")
SUBPARA = re.compile(r"^\d+(?:의\d+)?\.\s")
PENDING = re.compile(r"\[시행일:\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?\]\s*((?:제\d+조(?:의\d+)?(?:제\d+항)?(?:제\d+호)?(?:[,ㆍ·]\s*)?)*)")
NOTE_ANGLE = re.compile(r"\s*<(?:개정|신설|전문개정|본조신설|타법개정)?[^<>]*\d{4}\.[^<>]*>")
NOTE_BRACKET = re.compile(r"\s*\[(?:전문개정|본조신설|제목개정|종전|시행일\])[^\[\]]*\]")
ENF_NOTE = re.compile(r"\s*\[시행일\]\s*(.*)$", re.S)
AMEND_MARK = re.compile(r"<(?:개정|신설|전문개정|본조신설)[^<>]*>|\[(?:전문개정|본조신설|제목개정)[^\[\]]*\]|삭제\s*<[^<>]*>")


def _article_no(main: str, sub: str | None) -> str:
    return f"{int(main)}-{int(sub)}" if sub else str(int(main))


def _starts_block(line: str) -> bool:
    return bool(PARA.match(line) or SUBPARA.match(line) or PENDING.match(line))


def _paragraphs(body: str, no: str) -> tuple[list[Paragraph], list[str], tuple[str, bool] | None, list[str]]:
    """pending: (시행일, 조문 전체를 가리키는지)"""
    notes: list[str] = []
    pending = None
    main, _, sub = no.partition("-")
    whole_ref = re.compile(rf"^제{main}조" + (rf"의{sub}" if sub else "") + r"(?!의|제)")
    pm = PENDING.search(body)
    if pm:
        target = pm.group(4).strip()
        # '제54조', '제101조, 제102조' → 조문 전체 / '제116조제1항제2호' → 일부
        is_whole = not target or whole_ref.match(target) is not None
        pending = (iso(pm.group(1), pm.group(2), pm.group(3)), is_whole)
        notes.append(pm.group(0).strip())
        body = body[:pm.start()] + body[pm.end():]
    amended = sorted(set(d for mark in AMEND_MARK.findall(body) for d in ko_dates(mark)))
    em = ENF_NOTE.search(body)
    if em:
        notes.append("[시행일] " + em.group(1).strip())
        body = body[:em.start()]
    for pattern in (NOTE_ANGLE, NOTE_BRACKET):
        notes.extend(x.strip() for x in pattern.findall(body))
        body = pattern.sub("", body)
    paras: list[Paragraph] = []
    for line in body.split("\n"):
        line = line.strip()
        if not line:
            continue
        m = PARA.match(line)
        if m:
            paras.append(Paragraph(str(CIRCLED.index(m.group(1)) + 1), line[m.end():].strip()))
        elif paras:
            paras[-1].text += "\n" + line
        else:
            paras.append(Paragraph(None, line))
    return paras, notes, pending, amended


def parse(pages: list[str]) -> Statute:
    warnings: list[str] = []
    head = " ".join(pages[:1]).replace("\n", " ")
    enf = ENF.search(head)
    law_no = LAW_NO.search(head)
    first_lines = [ln.strip() for ln in (pages[0] if pages else "").split("\n") if ln.strip()]
    title = first_lines[0] if first_lines else ""

    def drop(line: str) -> bool:
        return line == title or line.startswith("고용노동부 (") or bool(ENF.match(line))

    lines = strip_page_furniture(pages, drop)

    current_list: list[tuple[Article, tuple[str, bool] | None]] = []
    chapter_no = chapter_title = None
    current: dict | None = None

    def close() -> None:
        if current is None:
            return
        body = join_lines(current["lines"], _starts_block)
        paras, notes, pending, amended = _paragraphs(body, current["no"])
        art = Article(
            no=current["no"], title=current["title"], chapter_no=current["ch_no"],
            chapter_title=current["ch_title"], paragraphs=paras, notes=notes,
            amended_dates=amended, deleted=current["deleted"], page=current["page"])
        current_list.append((art, pending))

    for page_no, line in lines:
        if ADDENDA.match(line):
            break
        cm = CHAPTER.match(line)
        if cm:
            close(); current = None
            chapter_no = cm.group(1) + (f"-{cm.group(2)}" if cm.group(2) else "")
            chapter_title = re.sub(r"\s*<[^>]*>", "", cm.group(3)).strip()
            continue
        dm = ARTICLE_DELETED.match(line)
        am = ARTICLE.match(line)
        if dm or am:
            close()
            if dm:
                current = {"no": _article_no(dm.group(1), dm.group(2)), "title": "삭제",
                           "lines": [dm.group(3)], "deleted": True, "ch_no": chapter_no,
                           "ch_title": chapter_title, "page": page_no}
            else:
                current = {"no": _article_no(am.group(1), am.group(2)), "title": am.group(3).strip(),
                           "lines": [am.group(4)] if am.group(4) else [], "deleted": False,
                           "ch_no": chapter_no, "ch_title": chapter_title, "page": page_no}
            continue
        if current is not None:
            current["lines"].append(line)
    close()

    # 같은 번호가 두 번 나오면 첫 번째가 현행, 두 번째가 시행 예정 판.
    # 한 번만 나오면 시행일 표기가 조문 전체를 가리킬 때만 시행 예정 판(새로 생기는 조문)이다.
    counts: dict[str, int] = {}
    for art, _ in current_list:
        counts[art.no] = counts.get(art.no, 0) + 1
    current_by_no: dict[str, Article] = {}
    pending: list[Article] = []
    for art, pend in current_list:
        if art.no not in current_by_no and counts[art.no] > 1:
            current_by_no[art.no] = art
            if pend:
                art.pending_partial = pend[0]
        elif art.no in current_by_no:
            if pend is None:
                warnings.append(f"제{art.no}조가 시행일 표기 없이 두 번 나옴 (두 번째는 버림)")
                continue
            art.pending_effective = pend[0]
            pending.append(art)
        elif pend and pend[1]:
            art.pending_effective = pend[0]
            pending.append(art)
        else:
            if pend:
                art.pending_partial = pend[0]
            current_by_no[art.no] = art
    return Statute(lang="ko", title=title,
                   enforcement_date=iso(*enf.groups()) if enf else None,
                   number=law_no.group(1) if law_no else None,
                   articles=list(current_by_no.values()), pending=pending, warnings=warnings)
