"""영문 조문과 한국어 현행 조문을 번호로 연결하고 status를 정한다.

status
    ok               영문 조문이 한국어 현행과 같은 시점
    stale            한국어 현행 조문에 영문판 시행일 이후의 개정 표기가 있음 → 한국어 원문으로 답변
    amended_pending  현행은 같지만 시행 예정 개정이 있음 → 현행으로 답하고 시행일을 덧붙임
    unverified       대조할 한국어 원문이 없음
    unmatched        한국어 원문에 같은 번호의 조문이 없음 (사람 확인)
    deleted          삭제된 조문 (검색 제외)
"""

from __future__ import annotations

from preprocess.statutes.models import Article, Statute


def decide(en: Article, en_enforcement: str | None, ko: Statute | None) -> tuple[str, dict]:
    if en.deleted:
        return "deleted", {}
    if ko is None:
        return "unverified", {"reason": "한국어 원문 미등록"}
    ko_art = ko.by_no().get(en.no)
    pending = next((p for p in ko.pending if p.no == en.no), None)
    if ko_art is None:
        return "unmatched", {"reason": f"한국어 원문에 제{en.no}조 없음"}
    detail: dict = {"ko_amended_dates": ko_art.amended_dates}
    if ko_art.deleted:
        return "stale", {**detail, "reason": "한국어 현행에서 삭제된 조문"}
    newer = [d for d in ko_art.amended_dates if en_enforcement and d > en_enforcement]
    pending_date = pending.pending_effective if pending else ko_art.pending_partial
    if pending_date:
        detail["pending_effective"] = pending_date
        detail["pending_scope"] = "article" if pending else "partial"
    if newer:
        return "stale", {**detail, "reason": f"영문판({en_enforcement}) 이후 개정: {newer}"}
    if pending_date:
        scope = "" if pending else " (일부 항·호)"
        return "amended_pending", {**detail, "reason": f"{pending_date} 시행 예정 개정 있음{scope}"}
    return "ok", detail
