"""조문 단위 파싱 결과."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Paragraph:
    no: str | None          # 항 번호 "1", "2" ... (항이 없으면 None)
    text: str               # 호(1., 2.)는 줄바꿈으로 구분


@dataclass
class Article:
    no: str                 # "55", "43-6" (한국어 제43조의6도 "43-6")
    title: str
    chapter_no: str | None  # "4", "6-2"
    chapter_title: str | None
    paragraphs: list[Paragraph]
    notes: list[str] = field(default_factory=list)       # 개정 표기, 시행일 안내 등 (본문에서 뗀 것)
    amended_dates: list[str] = field(default_factory=list)  # 개정·신설 표기의 날짜 (YYYY-MM-DD)
    deleted: bool = False
    pending_effective: str | None = None   # 한국어: 시행 예정 판이면 시행일
    pending_partial: str | None = None     # 한국어 현행 판 안에 일부 항·호만 시행 예정인 경우 그 시행일
    page: int | None = None                # 조문이 시작하는 쪽 (1부터)

    @property
    def text(self) -> str:
        parts = []
        for p in self.paragraphs:
            parts.append(f"({p.no}) {p.text}" if p.no and not p.text.startswith("(") else p.text)
        return "\n".join(parts)


@dataclass
class Statute:
    lang: str                       # en / ko
    title: str
    enforcement_date: str | None    # 이 PDF 판의 시행일 (YYYY-MM-DD)
    number: str | None              # 법령 번호 (Act No.21373 / 법률 제21533호)
    articles: list[Article]         # 현행 판 (시행 예정 판 제외)
    pending: list[Article] = field(default_factory=list)  # 한국어 PDF의 시행 예정 판
    warnings: list[str] = field(default_factory=list)

    def by_no(self) -> dict[str, Article]:
        return {a.no: a for a in self.articles}
