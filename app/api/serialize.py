"""파이프라인 Reply → API JSON. 화면에 필요한 것만 내보낸다 (모델 원문·토큰·유사도 점수는 빼고)."""

from __future__ import annotations

from decimal import Decimal


def _num(v):
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral_value() else float(v)
    return v


def reply_json(reply, phrases: dict) -> dict:
    out: dict = {"kind": reply.kind, "route": reply.route, "text": reply.text}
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
