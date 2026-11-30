"""파이프라인 Reply → API JSON. 화면에 필요한 것만 내보낸다 (모델 원문·토큰·유사도 점수는 빼고)."""

from __future__ import annotations

from decimal import Decimal


def _num(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def answer_parts(ans, route: str | None, phrases: dict) -> dict:
    """화면이 상자별로 그릴 수 있게 최종 답변을 나눈다 (generate.finalize와 같은 규칙)."""
    if ans is None:
        return {"answer": "", "notice": None, "general_label": None, "general_info": None, "contact": None,
                "guide": None}
    low = bool(ans.low_evidence)
    contacts = phrases.get("contacts", {})
    return {
        "answer": ans.answer,
        "notice": phrases.get("insufficient") if low else None,
        "general_label": phrases.get("general_info_label") if low and ans.general_info else None,
        "general_info": ans.general_info if low and ans.general_info else None,
        "contact": contacts.get(route, contacts.get("LABOR_QA")) if low else None,
        "guide": phrases.get("eligibility_guide") if ans.eligibility_question and ans.eligible != "no" else None,
    }


def reply_json(reply, phrases: dict) -> dict:
    out: dict = {"kind": reply.kind, "route": reply.route, "text": reply.text,
                 "understood_as": getattr(reply, "understood_as", None)}
    if reply.kind == "choices":
        names = phrases.get("route_options", {})
        out["options"] = [{"route": r, "label": names.get(r, r)} for r in reply.options]
        out["note"] = reply.note
    if reply.kind == "answer":
        out["sources"] = [{"n": s.n, "label": s.label, "title": s.title, "text": s.text, "korean": s.korean,
                           "as_of": s.as_of} for s in reply.sources]
        ans = reply.answer
        out["low_evidence"] = bool(ans and ans.low_evidence)
        out["cited"] = list(ans.used_sources) if ans else []
        out["sources_note"] = phrases.get("sources_note")
        out["parts"] = answer_parts(ans, reply.route, phrases)
    if reply.kind in ("confirm", "calc"):
        out["slots"] = reply.slots
    if reply.kind == "confirm":
        out["form"] = reply.form
    if reply.kind == "calc" and reply.calc is not None:
        r = reply.calc
        out["result"] = {"decision": r.decision.value, "amount": r.amount, "paid_hours": _num(r.paid_hours),
                         "hourly_wage": r.hourly_wage, "minimum_wage": r.minimum_wage,
                         "condition_ids": r.condition_ids, "warning_ids": r.warning_ids,
                         "missing_fields": r.missing_fields, "errors": r.errors,
                         "legal_basis": r.legal_basis, "as_of": r.as_of}
    return out
