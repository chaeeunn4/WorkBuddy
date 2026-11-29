"""검색 결과 → 번호 붙인 출처 목록.

출처 하나 = 답변 본문의 [n] 하나 = 웹 화면 옆 패널의 항목 하나.
모델에 보내는 글(for_prompt)에는 status에 따른 짧은 안내를 붙이지만, 화면에는 status 배지 없이 기준일만 보인다.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

LAW_NAMES = {
    "LSA": "Labor Standards Act",
    "LSA_DECREE": "Enforcement Decree of the Labor Standards Act",
    "MWA": "Minimum Wage Act",
    "FWA": "Act on the Employment of Foreign Workers",
}

# status 정책(action) → 모델에게만 보이는 안내
PROMPT_NOTES = {
    "answer_from_korean_original": "The English text may be outdated. Follow the Korean original below.",
    "answer_en_with_pending_notice": "An amendment to this article has been passed. The text below is the current one.",
    "answer_en_with_unofficial_translation_notice": "Unofficial translation checked against the Korean original.",
}


@dataclass
class Source:
    n: int
    doc_key: str
    label: str                  # 화면·인용 표시 이름 (예: Labor Standards Act Art. 55)
    title: str | None
    text: str                   # 근거로 쓴 영어 글 (검색된 청크 또는 부록 전체)
    korean: str | None          # 한국어 원문 (패널 표시, stale이면 모델에도 보냄)
    as_of: str | None
    action: str
    via: str                    # search | see_also
    score: float | None = None  # 검색 유사도 (see_also는 없음)

    def as_dict(self) -> dict:
        return asdict(self)

    def for_prompt(self) -> str:
        head = f"[{self.n}] {self.label}" + (f" ({self.title})" if self.title and self.title not in self.label else "")
        if self.as_of:
            head += f" - as of {self.as_of}"
        lines = [head]
        if self.action in PROMPT_NOTES:
            lines.append(PROMPT_NOTES[self.action])
        lines.append(self.text.strip())
        if self.action == "answer_from_korean_original" and self.korean:
            lines.append("Korean original (current): " + self.korean.strip())
        return "\n".join(lines)


def label_for(doc: dict) -> str:
    key = doc["doc_key"]
    prefix = key.split(":", 1)[0]
    if prefix in LAW_NAMES:
        return f"{LAW_NAMES[prefix]} Art. {doc.get('article_no') or key.split(':', 1)[1]}"
    if key.startswith("GUIDE:REF-"):
        ref = key.split(":")[1].replace("REF-", "Reference ")
        return f"Financial Guidebook {ref}: {doc.get('title') or key.split(':')[-1]}"
    if prefix == "GUIDE":
        return f"Financial Guidebook {key.split(':', 1)[1]} {doc.get('title') or ''}".strip()
    if prefix == "NOTE":
        return f"Note: {doc.get('title') or key} (unofficial translation)"
    return doc.get("title") or key


def build_sources(retrieval, release) -> list[Source]:
    """Retrieval(app.retrieval.search) → 출처 목록. 순서는 근거 순서(검색 순위, 그다음 see_also)."""
    scores = {h.doc_key: h.score for h in retrieval.ranked}
    out = []
    for i, item in enumerate(retrieval.context, 1):
        doc = release.docs.get(item.doc_key, {"doc_key": item.doc_key})
        pair = doc.get("pair") or {}
        out.append(Source(
            n=i, doc_key=item.doc_key, label=label_for(doc), title=item.title, text=item.text,
            korean=item.korean or pair.get("text"), as_of=item.as_of, action=item.action, via=item.via,
            score=scores.get(item.doc_key) if item.via == "search" else None))
    return out


def top_score(retrieval) -> float | None:
    return retrieval.ranked[0].score if retrieval.ranked else None


def from_dicts(rows: list[dict]) -> list[Source]:
    return [Source(**r) for r in rows]
