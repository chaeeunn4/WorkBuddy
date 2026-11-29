"""영문·한국어 파서가 함께 쓰는 정리 함수."""

from __future__ import annotations

import re

KO_DATE = re.compile(r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?")
EN_MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
EN_DATE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})")
FOOTER = re.compile(r"^법제처\s*\d+\s*국가법령정보센?\s*터?$")
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}


def iso(y: str | int, m: str | int, d: str | int) -> str:
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def ko_dates(text: str) -> list[str]:
    return [iso(*m) for m in KO_DATE.findall(text)]


def en_dates(text: str) -> list[str]:
    return [iso(y, EN_MONTHS[mon], d) for mon, d, y in EN_DATE.findall(text)]


def roman_to_int(roman: str) -> int:
    total, prev = 0, 0
    for ch in reversed(roman.upper()):
        value = ROMAN[ch]
        total = total - value if value < prev else total + value
        prev = max(prev, value)
    return total


def strip_page_furniture(pages: list[str], drop_line) -> list[tuple[int, str]]:
    """쪽마다 바닥글(법제처 N 국가법령정보센터)과 drop_line에 해당하는 줄을 지우고
    (쪽 번호, 줄) 목록을 돌려준다. 바닥글이 두 줄로 갈라진 경우('…정보센' + '터')도 지운다."""
    out: list[tuple[int, str]] = []
    for page_no, page in enumerate(pages, 1):
        lines = [ln.strip() for ln in page.split("\n")]
        for i, line in enumerate(lines):
            if not line or FOOTER.match(line) or drop_line(line):
                continue
            if line == "터" and (i == 0 or i == len(lines) - 1 or FOOTER.match(lines[i - 1] + "터")):
                continue
            out.append((page_no, line))
    return out


def join_lines(lines: list[str], starts_block) -> str:
    """PDF 줄바꿈을 문장으로 잇는다. starts_block(line)이 참인 줄은 새 줄로 시작한다."""
    out = ""
    for line in lines:
        if not out:
            out = line
        elif starts_block(line):
            out += "\n" + line
        elif out.endswith("-") and line[:1].isalpha():
            out += line                       # 줄 끝 하이픈: part-\ntime → part-time
        else:
            out += " " + line
    return out
