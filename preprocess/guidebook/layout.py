"""PDF 쪽을 글꼴로 영어·한국어 텍스트로 나눈다.

이 PDF는 쪽마다 레이아웃(2단, 문단 교차, 만화)이 달라 위치로는 언어를 나눌 수 없다.
대신 영어는 라틴 글꼴(MyriadPro, Univers, Helvetica 등), 한국어는 한글 글꼴(SDGothic 계열 등)로
조판되어 있어 글꼴로 나누면 깨끗하게 분리된다. 쪽 번호(DINPro)는 버린다.

함께 뽑는 것
- 제목 줄: 글자 대부분이 본문(10.3pt)보다 크거나(소절 제목 12~13pt, 소제목 11pt) 굵은 글꼴인 줄과
  그 모양(style: 'h13', 'h11', 'b' …). 제목이 본문과 한 문장으로 붙지 않게, 모양이 다른 제목끼리도
  붙지 않게 쓴다.
- 그림: 쪽 면적의 3% 이상인 이미지 개수와 면적 비율. 이미지 안의 글자는 읽지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

EN_FONTS = ("Myriad", "Univers", "Helvetica", "TimesNewRoman")
DROP_FONTS = ("DINPro",)
HEADING_SIZE = 10.9         # 본문 10.3pt, 소제목 11pt, 소절 제목 12~13pt
BOLD = ("Bold", "Bd", "Semibold")
FIGURE_MIN_AREA = 0.03      # 쪽 면적 대비


@dataclass
class PageText:
    number: int     # PDF 쪽 번호 (1부터, 인쇄된 쪽 번호와 같음)
    en: str
    ko: str
    headings: tuple[tuple[str, str], ...] = ()   # (제목 줄, 모양) 영어·한국어 모두
    figures: int = 0                    # 큰 이미지 개수
    figure_ratio: float = 0.0           # 큰 이미지가 차지하는 쪽 면적 비율


def font_lang(fontname: str) -> str | None:
    if any(f in fontname for f in DROP_FONTS):
        return None
    return "en" if any(f in fontname for f in EN_FONTS) else "ko"


def line_style(chars: list[dict]) -> str | None:
    """줄의 글자 과반이 큰 글자면 'h<크기>', 굵은 글꼴이면 'b', 아니면 None(본문).
    장식 첫 글자 하나만 큰 줄은 본문이다."""
    chars = [c for c in chars if c["text"].strip()]
    if not chars:
        return None
    big = [c for c in chars if c["size"] >= HEADING_SIZE]
    if len(big) * 2 > len(chars):
        return f"h{round(max(c['size'] for c in big))}"
    if sum(any(b in c.get("fontname", "") for b in BOLD) for c in chars) * 2 > len(chars):
        return "b"
    return None


def _figures(page) -> tuple[int, float]:
    area = float(page.width * page.height) or 1.0
    sizes = [(im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) / area for im in page.images]
    big = [s for s in sizes if s >= FIGURE_MIN_AREA]
    return len(big), round(min(sum(big), 1.0), 2)


def extract(pdf_path: Path) -> list[PageText]:
    import pdfplumber

    def keep(lang: str):
        def test(obj) -> bool:
            if obj.get("object_type") != "char":
                return True
            return font_lang(obj.get("fontname", "")) == lang
        return test

    pages: list[PageText] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for number, raw in enumerate(pdf.pages, 1):
            page = raw.dedupe_chars()
            texts, headings = {}, []
            for lang in ("en", "ko"):
                part = page.filter(keep(lang))
                texts[lang] = part.extract_text() or ""
                for line in part.extract_text_lines():
                    style = line_style(line["chars"])
                    if style and line["text"].strip():
                        headings.append((line["text"].strip(), style))
            count, ratio = _figures(raw)
            pages.append(PageText(number, texts["en"], texts["ko"], tuple(headings), count, ratio))
    return pages
