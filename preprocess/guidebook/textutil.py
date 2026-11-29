"""가이드북 본문 정리."""

from __future__ import annotations

import re

_ws = re.compile(r"[ \t]+")
BLOCK_START = re.compile(r"^(\(\d+\)|\d+\.\s|[-•·▶◆■□○●※<①-⑳]|Step\s*\d)")
DOUBLE_CIRCLED = re.compile(r"([①-⑳])\s*\1")     # 같은 자리에 두 번 찍힌 번호 '① ①'
_space = re.compile(r"\s+")


SIDE_TAB = re.compile(r"^(?:[IVX]+|[ⅠⅡⅢⅣⅤⅥⅦ])\.$")


def strip_side_tab(text: str) -> str:
    """쪽 가장자리의 세로 장 표시('VI.' 다음에 'How'/'to'/'Prevent'… 한 단어씩)를 지운다."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        if SIDE_TAB.match(lines[i].strip()):
            i += 1
            while i < len(lines) and 0 < len(lines[i].strip()) <= 12 and len(lines[i].split()) == 1:
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


DROP_CAP = re.compile(r"(?<![A-Za-z])([A-Z]) ([a-z]+)")
SHORT_WORDS = {"If", "It", "In", "Is", "As", "At", "An"}
HANGUL_END = re.compile(r"[가-힣]$")
HANGUL_START = re.compile(r"^[가-힣]")


def fix_drop_caps(text: str) -> str:
    """장식용 첫 글자가 떨어진 것을 붙인다 ('S cammers' → 'Scammers', 'I f' → 'If').
    'I am', 'A bank'처럼 원래 맞는 영어는 그대로 둔다."""
    def join(m: re.Match) -> str:
        letter, rest = m.group(1), m.group(2)
        if letter in ("I", "A") and letter + rest not in SHORT_WORDS:
            return m.group(0)
        return letter + rest
    return DROP_CAP.sub(join, text)


def norm_key(text: str) -> str:
    """제목 비교용: 소문자 영숫자만 ('(2) H ow Can I' → '2howcani')."""
    return re.sub(r"[^0-9a-z가-힣]", "", text.lower())


def _key(line: str) -> str:
    return _space.sub("", DOUBLE_CIRCLED.sub(r"\1", line))


def join_lines(text: str, lang: str, headings=()) -> str:
    """PDF 줄바꿈을 문장으로 잇는다. 목록·번호로 시작하는 줄은 새 줄로 둔다.
    영어는 줄 끝 하이픈 뒤에 소문자가 오면 붙여 쓴다 (with-\\ndrawal → withdrawal).
    headings: (제목 줄, 모양) 목록. 모양이 다른 줄끼리(본문 포함)는 잇지 않는다.
    같은 모양으로 여러 줄에 걸친 제목은 띄어서 잇는다(제목은 단어 단위로 줄이 바뀜)."""
    heads = {_key(h): style for h, style in headings}
    out: list[str] = []
    prev_head: str | None = None
    for raw in text.split("\n"):
        line = _ws.sub(" ", raw).strip()
        if not line:
            continue
        line = DOUBLE_CIRCLED.sub(r"\1", line)
        is_head = heads.get(_key(line))
        if not out or BLOCK_START.match(line) or is_head != prev_head:
            out.append(line)
        else:
            prev = out[-1]
            if lang == "en" and prev.endswith("-") and line[:1].islower():
                out[-1] = prev[:-1] + line
            elif lang == "ko" and is_head is None and HANGUL_END.search(prev) and HANGUL_START.match(line):
                out[-1] = prev + line           # 한국어 본문은 글자 단위로 줄이 바뀜: 지\n급 → 지급
            else:
                out[-1] = f"{prev} {line}"      # 제목은 단어 단위로 줄이 바뀜
        prev_head = is_head
    joined = "\n".join(out)
    return fix_drop_caps(joined) if lang == "en" else joined


def find_heading(text: str, number: int, title: str | None = None) -> int | None:
    """본문에서 '(n) 제목' 줄이 시작하는 위치. title이 있으면 앞부분이 맞는 줄만 인정한다."""
    markers = (f"({number})", f"{number})")   # 원문에 '6)'처럼 여는 괄호가 빠진 오타가 있음
    want = norm_key(title)[:10] if title else ""
    pos = 0
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith(markers):
            if not want or want in norm_key(stripped):
                return text.index(line, pos)
        pos += len(line) + 1
    return None
