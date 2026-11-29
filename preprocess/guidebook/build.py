"""가이드북 쪽 텍스트 → 소절 단위 문서 (영어 본문 + 한국어 짝).

규칙
- 목차가 섹션 지도다. 소절 '(n)'이 문서 1개가 된다. 소절이 없는 절은 절이 문서가 된다.
- 장 시작~첫 절, 절 시작~첫 소절 사이 쪽은 만화 도입부라 제외한다.
- 목차에 없는 장 끝의 사례('Financial Wisdom…')와 요약('Wrap-up')은 별도 문서로 만든다.
- 빈 쪽, 본문 중간의 전화번호 표 쪽은 제외한다(연락처가 오래됐을 수 있음).
- References(부록)는 본문과 따로 references.py가 표 행 단위 문서로 만든다(guidebook_references.json).
  본문이 부록을 가리키면 see_also로 연결한다.
- 큰 글자 줄(제목)은 본문과 한 문장으로 잇지 않는다. 그림은 읽지 않고 figures에 쪽과 출처만 남긴다.
- 한 쪽에서 여러 소절이 시작하면 본문의 '(n)' 제목 줄에서 나눈다. 한국어도 같은 번호로 나눈다.

data/processed/guidebook/
    documents.jsonl   검색 대상 문서
    report.json / report.md
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from preprocess import raw_store, settings, sources
from preprocess.guidebook import layout, references, toc as tocmod
from preprocess.guidebook.layout import PageText
from preprocess.guidebook.textutil import find_heading, join_lines, strip_side_tab

OUT_DIR = settings.PROCESSED / "guidebook"
TOPICS_PATH = settings.REFERENCE / "guidebook_topics.json"
REFERENCES_PATH = settings.REFERENCE / "guidebook_references.json"
# 목차에 없는 장 끝 문서: 영어 제목 → (태그, 문서 제목, 한국어 제목)
SPECIAL = {"Financial Wisdom to Learn from Actual Cases": ("cases", "Financial Wisdom from Actual Cases",
                                                           "사례로 배우는 금융지혜"),
           "Wrap-up": ("wrapup", "Wrap-up", "정리하기")}
PHONE = re.compile(r"\b\d{2,4}-\d{3,4}(?:-\d{4})?\b")
CONTACT_MIN_PHONES = 6          # 연락처 표: 전화번호 6개 이상이면서
CONTACT_PER_100_CHARS = 1.0     # 100자당 1개 이상
MIN_CHARS = 20
SOURCE_LINE = re.compile(r"^Source\s*:\s*(.+)$", re.M)
IMAGE_HEAVY_RATIO = 0.30        # 점검 목록: 그림이 30% 이상인데
IMAGE_HEAVY_MAX_CHARS = 400     # 영어 글이 400자 미만인 쪽 (이미지에만 정보가 있을 수 있음)


@dataclass
class Unit:
    key: str
    kind: str                       # subsection | section | cases | wrapup | intro
    chapter: int
    title: str
    breadcrumb: list[str]
    number: int | None              # 본문 제목 줄 '(n)'
    start: int
    pages: list[int] = field(default_factory=list)
    en: list[str] = field(default_factory=list)
    ko: list[str] = field(default_factory=list)
    first_pos: int = 0              # 시작 쪽 안에서의 위치 (읽는 순서 정렬용)


def _line_start(text: str, prefix: str) -> int | None:
    pos = 0
    for line in text.split("\n"):
        if line.strip().startswith(prefix):
            return pos + (len(line) - len(line.lstrip()))
        pos += len(line) + 1
    return None


def _special(page: PageText) -> tuple[str, str, str] | None:
    for prefix, value in SPECIAL.items():
        if _line_start(page.en, prefix) is not None:
            return value
    return None


def _is_contact_table(page: PageText) -> bool:
    text = page.en + "\n" + page.ko
    phones = len(PHONE.findall(text))
    return phones >= CONTACT_MIN_PHONES and phones / max(len(text), 1) * 100 >= CONTACT_PER_100_CHARS


def plan_units(toc: tocmod.Toc, pages: dict[int, PageText]) -> tuple[list[Unit], dict]:
    """목차 항목과 특수 쪽을 쪽 순서대로 펼쳐 문서 단위를 만든다."""
    chapters = {e.chapter: e for e in toc.chapters()}
    sections = {(e.chapter, e.section): e for e in toc.entries if e.level == "section"}
    has_sub = {(e.chapter, e.section) for e in toc.entries if e.level == "subsection"}
    units: list[Unit] = []
    events: list[tuple[int, int, str, object]] = []  # (쪽, 순서, 종류, 대상)
    for order, e in enumerate(toc.entries):
        events.append((e.page, order, e.level, e))
    first = min((e.page for e in toc.entries), default=1)
    last = (toc.references_page or max(pages) + 1) - 1
    for number in range(first, last + 1):
        page = pages.get(number)
        special = _special(page) if page else None
        if special:
            events.append((number, 10_000, "special", special))
    events.sort(key=lambda x: (x[0], x[1]))

    chapter = 0
    counts: Counter = Counter()
    for page_no, _, kind, obj in events:
        if kind == "chapter":
            chapter = obj.chapter
            units.append(Unit(f"{chapter}-intro", "intro", chapter, obj.title, [obj.title], None, page_no))
            continue
        if kind == "special" and units and units[-1].kind == obj[0] and units[-1].chapter == chapter:
            continue                                  # 같은 사례·요약이 다음 쪽으로 이어짐
        ch_title = chapters[chapter].title if chapter in chapters else ""
        if kind == "section":
            if (obj.chapter, obj.section) in has_sub:
                units.append(Unit(f"{obj.chapter}-{obj.section}", "intro", chapter, obj.title,
                                  [ch_title, obj.title], None, page_no))
            else:
                units.append(Unit(obj.key, "section", chapter, obj.title, [ch_title, obj.title],
                                  obj.section, page_no))
        elif kind == "subsection":
            sec = sections.get((obj.chapter, obj.section))
            units.append(Unit(obj.key, "subsection", chapter, obj.title,
                              [ch_title, sec.title if sec else "", obj.title], obj.subsection, page_no))
        else:
            tag, title, _ = obj
            counts[(chapter, tag)] += 1
            n = counts[(chapter, tag)]
            key = f"{chapter}-{tag}" + (f"-{n}" if n > 1 else "")
            units.append(Unit(key, tag, chapter, title, [ch_title, title], None, page_no))
    return units, {"first": first, "last": last}


def _figures(pages: dict[int, PageText], numbers: list[int]) -> list[dict]:
    out = []
    for n in numbers:
        p = pages[n]
        if p.figures:
            m = SOURCE_LINE.search(p.en)
            out.append({"page": n, "count": p.figures, "source": m.group(1).strip() if m else None})
    return out


def assemble(pages: list[PageText], topics: dict, as_of: str | None,
             ref_config: dict | None = None) -> tuple[list[dict], dict]:
    ref_config = ref_config or {}
    pages = [PageText(p.number, strip_side_tab(p.en), strip_side_tab(p.ko), p.headings, p.figures,
                      p.figure_ratio) for p in pages]
    by_no = {p.number: p for p in pages}
    toc = tocmod.parse(tocmod.toc_pages([p.en for p in pages]))
    units, span = plan_units(toc, by_no)

    excluded: dict[int, str] = {}
    for p in pages:
        if p.number < span["first"]:
            excluded[p.number] = "front_matter"
        elif p.number > span["last"]:
            excluded[p.number] = "references_or_back_matter"
        elif len(p.en.strip()) < MIN_CHARS and len(p.ko.strip()) < MIN_CHARS:
            excluded[p.number] = "blank"
        elif _is_contact_table(p):
            excluded[p.number] = "contact_table"

    warnings: list[str] = []
    starts: dict[int, list[Unit]] = {}
    for u in units:
        starts.setdefault(u.start, []).append(u)

    current: Unit | None = None
    for number in range(span["first"], span["last"] + 1):
        page = by_no.get(number)
        new = starts.get(number, [])
        if page is None or number in excluded:
            current = new[-1] if new else current
            continue
        owners: list[tuple[Unit, int, int]] = []   # (단위, 영어 시작, 한국어 시작)
        for u in new:
            if u.kind in ("cases", "wrapup"):
                en_title, ko_title = next((k, v[2]) for k, v in SPECIAL.items() if v[0] == u.kind)
                ko_at = _line_start(page.ko, ko_title)
                owners.append((u, _line_start(page.en, en_title) or 0, 0 if ko_at is None else ko_at))
                continue
            if u.kind == "intro":
                continue
            en_at = find_heading(page.en, u.number, u.title) if u.number else 0
            ko_at = find_heading(page.ko, u.number) if u.number else 0
            if en_at is None:
                warnings.append(f"p.{number} {u.key}: 영어 제목 줄을 찾지 못해 이 쪽은 앞 문서에 붙임")
                continue
            if ko_at is None:
                warnings.append(f"p.{number} {u.key}: 한국어 제목 줄을 찾지 못함(이 쪽의 한국어는 앞 문서에 둠)")
                ko_at = len(page.ko)
            owners.append((u, en_at, ko_at))

        owners.sort(key=lambda o: o[1])
        if not owners:
            if current is None or current.kind == "intro" or (new and new[-1].kind == "intro"):
                excluded[number] = "intro"
                current = new[-1] if new else current
                continue
            owners = [(current, 0, 0)]
        else:
            en0, ko0 = owners[0][1], owners[0][2]
            if (en0 > 0 or ko0 > 0) and current is not None and current.kind != "intro":
                owners.insert(0, (current, 0, 0))
            else:
                owners[0] = (owners[0][0], 0, 0)          # 제목 앞 글(절 제목 등)은 첫 소절에 붙임

        for i, (u, en_at, ko_at) in enumerate(owners):
            en_end = owners[i + 1][1] if i + 1 < len(owners) else len(page.en)
            ko_end = owners[i + 1][2] if i + 1 < len(owners) else len(page.ko)
            if i + 1 < len(owners) and owners[i + 1][2] < ko_at:
                ko_end = ko_at                              # 한국어 위치가 뒤집히면 이 단위 몫은 비움
            if not u.pages:
                u.first_pos = en_at
            u.en.append(page.en[en_at:en_end])
            u.ko.append(page.ko[ko_at:ko_end])
            if number not in u.pages:
                u.pages.append(number)
        current = owners[-1][0]

    docs: list[dict] = []
    for u in sorted((u for u in units if u.pages), key=lambda u: (u.pages[0], u.first_pos)):
        if u.kind == "intro":
            continue
        heads = [h for n in u.pages for h in by_no[n].headings]
        en = join_lines("\n".join(u.en), "en", heads)
        ko = join_lines("\n".join(u.ko), "ko", heads)
        if not en.strip():
            warnings.append(f"{u.key}: 영어 본문이 비어 있음 (문서 제외)")
            continue
        if not ko.strip():
            warnings.append(f"{u.key}: 한국어 짝이 비어 있음")
        section_key = f"{u.chapter}-{u.key.split('-')[1]}" if u.kind in ("subsection", "section") else None
        topic = topics.get("sections", {}).get(section_key) or \
            topics.get("chapters", {}).get(str(u.chapter), "other")
        docs.append({
            "doc_key": f"GUIDE:{u.key}",
            "source": "guidebook",
            "lang": "en",
            "role": "search",
            "topic": topic,
            "status": "ok",
            "kind": u.kind,
            "title": u.title,
            "breadcrumb": u.breadcrumb,
            "text": en,
            "location": {"pages": u.pages},
            "as_of": as_of,
            "group": None,
            "see_also": [],
            "notes": [],
            "figures": _figures(by_no, u.pages),
            "pair": {"lang": "ko", "text": ko},
        })

    links = references.link(docs, ref_config)
    ref_docs, ref_report = references.build_docs(by_no, ref_config, as_of)
    docs += ref_docs
    image_heavy = [p.number for p in pages
                   if p.figure_ratio >= IMAGE_HEAVY_RATIO and len(p.en.strip()) < IMAGE_HEAVY_MAX_CHARS
                   and span["first"] <= p.number <= span["last"] and p.number not in excluded]

    reasons = Counter(excluded.values())
    report = {
        "toc": {"chapters": len(toc.chapters()), "entries": len(toc.entries),
                "references_page": toc.references_page},
        "documents": len(docs),
        "by_kind": dict(Counter(d["kind"] for d in docs)),
        "by_topic": dict(Counter(d["topic"] for d in docs)),
        "pages_included": sorted({p for d in docs if d["kind"] != "reference"
                                  for p in d["location"]["pages"]}),
        "references": ref_report,
        "links": links,
        "figure_pages": sum(1 for d in docs for _ in d["figures"]),
        "image_heavy_pages": image_heavy,
        "pages_excluded": {reason: sorted(p for p, r in excluded.items() if r == reason)
                           for reason in reasons},
        "ko_ratio_low": [d["doc_key"] for d in docs if d["kind"] != "reference"
                         and len(d["pair"]["text"]) < 0.2 * len(d["text"])],
        "hyphen_residue": sum(len(re.findall(r"[a-z]- [a-z]", d["text"])) for d in docs),
        "warnings": warnings,
    }
    return docs, report


def build(raw_root: Path | None = None, out_dir: Path | None = None) -> dict:
    cfg = sources.get("guidebook")
    snap = raw_store.latest("guidebook", raw_root)
    if snap is None:
        raise SystemExit("guidebook이 등록되지 않았습니다. python -m preprocess register guidebook <PDF>")
    if not snap.verify():
        raise SystemExit(f"guidebook 원본 해시가 맞지 않습니다 ({snap.path}). 다시 등록하세요.")
    topics = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    ref_config = json.loads(REFERENCES_PATH.read_text(encoding="utf-8"))
    docs, report = assemble(layout.extract(snap.pdf), topics, cfg.get("as_of"), ref_config)
    report = {"generated_at": raw_store.now_kst().isoformat(timespec="seconds"),
              "input": {"snapshot_id": snap.snapshot_id, "sha256": snap.manifest["sha256"],
                        "original_name": snap.manifest["original_name"]}, **report}
    out_dir = out_dir or OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "documents.jsonl").open("w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    (out_dir / "report.md").write_text(render_markdown(report, docs), encoding="utf-8")
    return report


def render_markdown(report: dict, docs: list[dict]) -> str:
    lines = ["# 가이드북 전처리 보고서", "",
             f"- 목차: 장 {report['toc']['chapters']}개, 항목 {report['toc']['entries']}개, "
             f"References {report['toc']['references_page']}쪽부터는 부록 규칙으로 처리",
             f"- 문서 {report['documents']}개 {report['by_kind']}",
             f"- topic {report['by_topic']}",
             f"- 하이픈 잔여 {report['hyphen_residue']}건", "",
             "## 제외한 쪽", ""]
    for reason, pages in report["pages_excluded"].items():
        lines.append(f"- {reason}: {pages}")
    lines += ["", "## 부록(References)", ""]
    for number, r in report["references"].items():
        if r["included"]:
            lines.append(f"- 참고자료 {number} (p.{r['pages'][0]}-{r['pages'][-1]}): 문서 "
                         f"{len(r['entities'])}개 {r['entities']}")
            if r["skipped_lines"]:
                lines.append(f"  - 기관명 앞이라 버린 줄: {r['skipped_lines']}")
        else:
            lines.append(f"- 참고자료 {number} (p.{r['pages'][0]}-{r['pages'][-1]}): 제외 - {r['reason']}")
    lines += ["", "## 본문 → 부록 연결", "", "| 본문 | 가리키는 참고자료 | see_also | notes |",
              "| --- | --- | --- | --- |"]
    by_key = {d["doc_key"]: d for d in docs}
    for key, numbers in report["links"].items():
        d = by_key[key]
        lines.append(f"| {key} | {', '.join(numbers)} | {', '.join(d['see_also']) or '-'} | "
                     f"{len(d['notes'])} |")
    lines += ["", "## 그림", "",
              f"- 그림이 있는 쪽(문서 기준) {report['figure_pages']}개. 그림 안의 글자는 읽지 않는다.",
              f"- 직접 확인할 쪽(그림 {int(IMAGE_HEAVY_RATIO * 100)}% 이상, 영어 {IMAGE_HEAVY_MAX_CHARS}자 미만): "
              f"{report['image_heavy_pages']}"]
    lines += ["", "## 문서", "", "| doc_key | 제목 | topic | status | 쪽 | 영어 | 한국어 | see_also | 그림 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for d in docs:
        pages = d["location"]["pages"]
        span = f"{pages[0]}-{pages[-1]}" if len(pages) > 1 else str(pages[0])
        lines.append(f"| {d['doc_key']} | {d['title']} | {d['topic']} | {d['status']} | {span} | "
                     f"{len(d['text'])} | {len(d['pair']['text'])} | {', '.join(d['see_also']) or ''} | "
                     f"{len(d['figures']) or ''} |")
    if report["warnings"]:
        lines += ["", "## 경고", ""] + [f"- {w}" for w in report["warnings"]]
    return "\n".join(lines) + "\n"
