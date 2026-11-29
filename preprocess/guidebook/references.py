"""가이드북 부록(References)을 문서로 만들고, 본문과 연결(see_also)한다.

부록은 표라서 소절처럼 문장으로 잇지 않는다. 은행·카드사 하나가 문서 하나가 된다
(예: GUIDE:REF-4:woori-bank). 같은 부록의 문서들은 group(GUIDE:REF-4)으로 묶인다.

본문이 "Reference 4", "참고 자료 4", "p.172"처럼 부록을 가리키면 그 본문 문서의
see_also에 group 키를 적는다. 검색 단계에서 본문 문서가 뽑히면 see_also에 적힌 group의
문서를 유사도 검색 없이 키로 바로 가져와 답변 근거에 함께 넣는다.
문서로 만들지 않은 부록(include=false)을 가리키면 see_also 대신 notes에 안내 문장을 넣는다.
"""

from __future__ import annotations

import re

from preprocess.guidebook.layout import PageText
from preprocess.guidebook.textutil import join_lines, strip_side_tab

REF_EN = re.compile(r"Reference\s*(\d+)", re.I)
REF_KO = re.compile(r"참고\s*자료\s*(\d+)")
PAGE = re.compile(r"p\.\s*(\d{2,3})")
TITLE = re.compile(r"^\d+\.\s")
NEW_ROW = re.compile(r"^(?:\(?\d{2,4}-\d{3,4}|Hot-line)")


def group_key(number: str) -> str:
    return f"GUIDE:REF-{number}"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _ref_of_page(page: int, refs: dict) -> str | None:
    for number, cfg in refs.items():
        first, last = cfg["pages"]
        if first <= page <= last:
            return number
    return None


def find_links(en: str, ko: str, config: dict) -> list[str]:
    """본문이 가리키는 부록 번호 (나온 순서, 중복 없음)."""
    refs = config.get("references", {})
    found: list[str] = []
    for m in REF_EN.finditer(en):
        found.append(m.group(1))
    for m in REF_KO.finditer(ko):
        found.append(m.group(1))
    for m in PAGE.finditer(en + "\n" + ko):
        number = _ref_of_page(int(m.group(1)), refs)
        if number:
            found.append(number)
    for extra in config.get("extra_links", []):
        if re.search(extra["pattern"], en, re.I):
            found.append(extra["ref"])
    out: list[str] = []
    for number in found:
        if number in refs and number not in out:
            out.append(number)
    return out


def _match_entity(line: str, aliases: list[tuple[str, str]]) -> tuple[str, str] | None:
    for alias, name in aliases:
        if line == alias or line.startswith(alias + " "):
            return name, line[len(alias):].strip()
    return None


def parse_table(lines: list[str], cfg: dict) -> tuple[dict[str, list[str]], list[str]]:
    """표 줄 → {기관명: [행, ...]}. 기관명으로 시작하는 줄에서 새 기관, 전화번호나 구분으로
    시작하는 줄에서 새 행, 나머지는 앞 행에 이어 붙인다."""
    aliases = sorted(((a, name) for name, al in cfg["entities"].items() for a in al),
                     key=lambda x: -len(x[0]))
    categories = tuple(cfg.get("categories", []))
    first_cat = cfg.get("first_row_category")
    drop = set(cfg.get("drop_lines", []))
    rows: dict[str, list[str]] = {}
    current: str | None = None
    skipped: list[str] = []
    for line in lines:
        line = line.strip()
        if not line or line in drop or line.startswith("Name of") or TITLE.match(line):
            continue
        hit = _match_entity(line, aliases)
        if hit:
            name, rest = hit
            is_new = name != current
            current = name
            rows.setdefault(name, [])
            if not rest:
                continue
            if is_new and first_cat and categories and not rest.startswith(categories):
                rest = f"{first_cat} {rest}"       # 기관명 줄의 첫 행은 구분 칸이 비어 있음(병합 셀)
            rows[name].append(rest)
            continue
        if current is None:
            skipped.append(line)
            continue
        if NEW_ROW.match(line) or (categories and line.startswith(categories)) or not rows[current]:
            rows[current].append(line)
        else:
            prev = rows[current][-1]
            rows[current][-1] = prev[:-1] + line if prev.endswith("-") and line[:1].islower() \
                else f"{prev} {line}"
    return rows, skipped


def build_docs(pages: dict[int, PageText], config: dict, as_of: str | None) -> tuple[list[dict], dict]:
    docs: list[dict] = []
    report: dict[str, dict] = {}
    for number, cfg in config.get("references", {}).items():
        first, last = cfg["pages"]
        span = [n for n in range(first, last + 1) if n in pages]
        if not cfg.get("include"):
            report[number] = {"included": False, "pages": span, "reason": cfg.get("reason", "")}
            continue
        lines = [ln for n in span for ln in strip_side_tab(pages[n].en).split("\n")]
        rows, skipped = parse_table(lines, cfg)
        ko = join_lines("\n".join(strip_side_tab(pages[n].ko) for n in span), "ko",
                        [h for n in span for h in pages[n].headings])
        for name, entity_rows in rows.items():
            if not entity_rows:
                continue
            text = "\n".join([f"Reference {number}. {cfg['title']}", f"Columns: {cfg['columns']}",
                              name, *entity_rows])
            docs.append({
                "doc_key": f"{group_key(number)}:{slug(name)}",
                "source": "guidebook",
                "lang": "en",
                "role": "search",
                "topic": cfg.get("topic", "other"),
                "status": cfg.get("status", "unverified"),
                "kind": "reference",
                "title": f"Reference {number} - {name}",
                "breadcrumb": ["References", cfg["title"], name],
                "text": text,
                "location": {"pages": span},
                "as_of": as_of,
                "group": group_key(number),
                "see_also": [],
                "notes": [],
                "figures": [],
                "pair": {"lang": "ko", "text": ko, "scope": "reference"},
            })
        report[number] = {"included": True, "pages": span, "entities": [n for n, r in rows.items() if r],
                          "skipped_lines": skipped}
    return docs, report


def link(docs: list[dict], config: dict) -> dict[str, list[str]]:
    """본문 문서에 see_also / notes를 채운다. 반환: {doc_key: [부록 번호, ...]}"""
    refs = config.get("references", {})
    links: dict[str, list[str]] = {}
    for d in docs:
        if d["kind"] == "reference":
            continue
        numbers = find_links(d["text"], d["pair"]["text"], config)
        if not numbers:
            continue
        links[d["doc_key"]] = numbers
        for number in numbers:
            cfg = refs[number]
            if cfg.get("include"):
                d["see_also"].append(group_key(number))
            elif cfg.get("note_en"):
                d["notes"].append(cfg["note_en"])
    return links
