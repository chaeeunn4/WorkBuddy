"""최저임금 고시 PDF에서 금액·기간을 뽑아 data/reference/rates.json과 대조한다."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from preprocess import pdftext, raw_store, settings, sources
from preprocess.statutes.common import iso

NOTICE_NO = re.compile(r"고용노동부\s*고시\s*제\s*(\d{4})\s*[-–—]\s*(\d+)\s*호")
WON = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*원")
PERIOD = re.compile(r"적용\s*기간\s*[:：]?\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.?\s*[~∼-]\s*"
                    r"(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})")
ISSUED = re.compile(r"^\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.\s*$", re.M)


@dataclass
class WageNotice:
    notice_no: str
    issued: str | None
    hourly: int
    start: str
    end: str


def parse(text: str) -> WageNotice:
    no = NOTICE_NO.search(text)
    period = PERIOD.search(text)
    amounts = [int(a.replace(",", "")) for a in WON.findall(text)]
    hourly = next((a for a in amounts if 1_000 <= a < 100_000), None)
    if not (no and period and hourly):
        raise ValueError("고시 번호, 시간급, 적용 기간 중 일부를 찾지 못했습니다.")
    issued = ISSUED.search(text)
    return WageNotice(
        notice_no=f"고용노동부고시 제{no.group(1)}-{no.group(2)}호",
        issued=iso(*issued.groups()) if issued else None,
        hourly=hourly,
        start=iso(*period.groups()[:3]),
        end=iso(*period.groups()[3:]),
    )


def check(apply: bool = False, raw_root: Path | None = None,
          rates_path: Path | None = None, corpus: dict | None = None) -> list[dict]:
    corpus = corpus or sources.load()
    rates_path = rates_path or settings.RATES_PATH
    rates = json.loads(rates_path.read_text(encoding="utf-8"))
    results: list[dict] = []
    for sid, cfg in corpus.items():
        if cfg["kind"] != "wage_notice":
            continue
        snap = raw_store.latest(sid, raw_root)
        if snap is None:
            results.append({"source": sid, "result": "미등록"})
            continue
        notice = parse("\n".join(pdftext.pages(snap.pdf)))
        row = next((r for r in rates["minimum_wage"] if r["start"] == notice.start), None)
        if row is None:
            result = "rates.json에 해당 기간 없음"
        elif row["hourly"] == notice.hourly and row["end"] == notice.end:
            result = "일치"
            if apply:
                row["source"] = f"{notice.notice_no} ({notice.issued})"
                row["verified"] = True
        else:
            result = f"불일치: rates.json {row['hourly']}원 {row['start']}~{row['end']}"
        results.append({"source": sid, **asdict(notice), "result": result})
    if apply:
        rates_path.write_text(json.dumps(rates, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return results
