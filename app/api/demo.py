"""화면 확인용 데모 파이프라인. LLM·검색을 부르지 않아 크레딧이 들지 않는다.

    python -m app.api --demo   → http://127.0.0.1:8000

메시지의 단어로 응답 종류를 고른다 (실제 라우터가 아님):
  sue / visa / lawyer        → 범위 밖
  boss / less money          → 선택지
  fee / close                → 근거 부족 답변
  how much / calculate / won → 계산 확인 화면 (정규식으로 값 추출, 계산은 실제 계산기)
  error                      → 서버 오류
  그 밖                      → 근로 답변 + 출처 2개
"""

from __future__ import annotations

import os
import re
import time
from decimal import Decimal

from app.answer.generate import Answer, load_phrases
from app.answer.pipeline import Pipeline, Reply
from app.answer.sources import Source
from app.calc import slots as S
from app.calc.reply import confirm_form

INDUSTRY = {"factory": "manufacturing", "construction": "construction", "restaurant": "service",
            "farm": "agriculture", "fishing": "fishery", "store": "service", "cleaning": "service"}

SOURCES = [
    Source(1, "LSA:55", "Labor Standards Act Art. 55", "Holidays",
           "(1) An employer shall allow a worker at least one paid holiday on average per week as prescribed by "
           "Presidential Decree.\n(2) An employer shall guarantee paid holidays under the Regulations on Public "
           "Holidays of Government Offices to workers.",
           "① 사용자는 근로자에게 1주에 평균 1회 이상의 유급휴일을 보장하여야 한다.\n② 사용자는 근로자에게 대통령령으로 정하는 휴일을 유급으로 "
           "보장하여야 한다.", "2026-08-20", "answer_en", "search", 0.82),
    Source(2, "LSA_DECREE:30", "Enforcement Decree of the Labor Standards Act Art. 30", "Weekly paid holiday",
           "(1) The paid holiday under Article 55 (1) of the Act shall be given to a worker who has worked all "
           "contractual working days in a week.", "① 법 제55조제1항에 따른 유급휴일은 1주 동안의 소정근로일을 개근한 자에게 주어야 한다.",
           "2026-08-20", "answer_en", "search", 0.78),
]


def _rx_extract(text: str) -> dict:
    t = text.lower().replace(",", "")
    v: dict = {}
    if m := re.search(r"(\d{4,6})\s*(?:won|krw)", t):
        v["hourly_wage"] = int(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*hours?\s*(?:a|per)\s*week", t):
        v["weekly_hours"] = Decimal(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*hours?\s*(?:a|per|each)\s*day", t):
        v["hours_per_day"] = Decimal(m.group(1))
    if m := re.search(r"(\d)\s*days?\s*(?:a|per)\s*week", t):
        v["days_per_week"] = Decimal(m.group(1))
    if "weekly_hours" not in v and "hours_per_day" in v and "days_per_week" in v:
        v["weekly_hours"] = v["hours_per_day"] * v["days_per_week"]
    for k, ind in INDUSTRY.items():
        if k in t:
            v["industry"] = ind
            break
    if re.search(r"never absent|not absent|no absence|every day", t):
        v["absent_this_week"] = False
    elif "absent" in t or "missed" in t:
        v["absent_this_week"] = True
    return v


class DemoPipeline(Pipeline):
    def __init__(self):            # 라우터·검색 없이
        self.phrases = load_phrases()

    def ask(self, question, slots=None, route=None, history=None):
        reply = self._demo(question, slots, route, history)
        if history and re.search(r"\bit\b", question, re.I):      # 데모용 바꿔 쓰기 (실제는 condense.py, LLM)
            reply.understood_as = re.sub(r"\bit\b", "weekly holiday allowance", question, flags=re.I)
        return reply

    def _demo(self, question, slots, route, history):
        time.sleep(float(os.getenv("WORKBUDDY_DEMO_DELAY", "0.8")))   # 기다림 화면 확인용
        q = question.lower()
        if re.search(r"\b(sue|visa|lawyer)\b", q):
            return Reply("out", route="OUT_OF_SCOPE", text=self.phrases["out_of_scope"])
        if "error" in q:
            raise RuntimeError("demo error")
        if route is None and ("boss" in q or "less money" in q):
            return Reply("choices", text=self.phrases["choices"], options=["CALC", "LABOR_QA", "FINANCE_QA"],
                         note="Legal disputes: 1350 (Ministry of Employment and Labor). Visa, stay or changing "
                              "your workplace: 1577-0071 (Foreign Workforce Counseling Center).")
        if route == "CALC" or (route is None and re.search(r"how much|calculate|\bwon\b", q)):
            merged = S.merge(slots, _rx_extract(question))
            form = confirm_form(merged)
            return Reply("confirm", route="CALC", text=form["intro"], slots=merged, form=form)
        if route == "FINANCE_QA" or (route is None and re.search(r"\bfee\b|close", q)):
            ans = Answer(model="demo", status="ok", answer="", low_evidence=True,
                         general_info="Banks set their own fees and rules for closing an account. Ask at your "
                                      "bank before you close it.")
            return Reply("answer", route="FINANCE_QA", text="", answer=ans, sources=[])
        eligibility = "do i get" in q or "can i get" in q
        ans = Answer(model="demo", status="ok", used_sources=[1, 2], eligibility_question=eligibility,
                     answer="Yes. If your contract says 15 hours or more a week, and you work all your workdays "
                            "that week, you get one paid day off (weekly holiday allowance) [1][2]. For 20 hours a "
                            "week, it is paid as 4 hours of wages [2].")
        return Reply("answer", route=route or "LABOR_QA", text=ans.answer, answer=ans, sources=SOURCES)
