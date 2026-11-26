"""목차(영어) 파싱. 목차를 섹션 지도로 쓴다.

목차 형식 (영어 글꼴만 추린 텍스트)
    Table of Contents
    How to Use Banking Services 13          ← 장 제목 + 시작 쪽
    1. Money and Financial Transactions 16  ← 절
    (1) Korean Banknotes and ... 16         ← 소절
    Damages                                 ← 앞 항목 제목이 다음 줄로 넘어간 것
    References 161                          ← 부록 (제외)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LINE = re.compile(r"^(?:(?P<sec>\d+)\.|\((?P<sub>\d+)\))?\s*(?P<title>.*?)\s+(?P<page>\d{1,3})$")
REFERENCES = "References"


@dataclass
class Entry:
    level: str              # chapter | section | subsection
    chapter: int
    section: int | None
    subsection: int | None
    title: str
    page: int

    @property
    def key(self) -> str:
        parts = [str(self.chapter)]
        if self.section is not None:
            parts.append(str(self.section))
        if self.subsection is not None:
            parts.append(f"({self.subsection})")
        return "-".join(parts)


@dataclass
class Toc:
    entries: list[Entry] = field(default_factory=list)
    references_page: int | None = None

    def chapters(self) -> list[Entry]:
        return [e for e in self.entries if e.level == "chapter"]


def is_toc_page(en_text: str) -> bool:
    return en_text.lstrip().startswith("Table of Contents")


def toc_pages(en_pages: list[str]) -> list[str]:
    """'Table of Contents'로 시작하는 첫 쪽부터, 목차 형식 줄이 절반 이상인 쪽이 이어지는 동안.
    (머리글은 펼침면의 왼쪽 쪽에만 있어서 오른쪽 쪽은 형식으로 판별한다.)"""
    start = next((i for i, t in enumerate(en_pages) if is_toc_page(t)), None)
    if start is None:
        return []
    out = []
    for text in en_pages[start:]:
        lines = [ln.strip() for ln in text.split("\n") if ln.strip() and ln.strip() != "Table of Contents"]
        if not lines or sum(bool(LINE.match(ln)) for ln in lines) < 0.5 * len(lines):
            break
        out.append(text)
    return out


def parse(toc_pages: list[str]) -> Toc:
    toc = Toc()
    chapter = section = 0
    last: Entry | None = None
    for text in toc_pages:
        for raw in text.split("\n"):
            line = raw.strip()
            if not line or line == "Table of Contents":
                continue
            m = LINE.match(line)
            if not m:
                if last is not None:            # 제목이 다음 줄로 넘어감
                    last.title = f"{last.title} {line}"
                continue
            title, page = m.group("title").strip(), int(m.group("page"))
            if m.group("sec"):
                section = int(m.group("sec"))
                last = Entry("section", chapter, section, None, title, page)
            elif m.group("sub"):
                last = Entry("subsection", chapter, section, int(m.group("sub")), title, page)
            else:
                if title == REFERENCES:
                    toc.references_page = page
                    last = None
                    continue
                chapter += 1
                section = 0
                last = Entry("chapter", chapter, None, None, title, page)
            if toc.references_page is None:
                toc.entries.append(last)
            else:
                last = None                      # 부록 안의 항목은 버림
    return toc
