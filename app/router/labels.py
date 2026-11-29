"""라벨 정의 (data/reference/router_labels.json)와 채팅 LLM 프롬프트."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.retrieval.config import DATA

LABELS_PATH = DATA / "reference" / "router_labels.json"
LABELS = ("CALC", "LABOR_QA", "FINANCE_QA", "OUT_OF_SCOPE")
IN_SCOPE = ("CALC", "LABOR_QA", "FINANCE_QA")
OUT = "OUT_OF_SCOPE"


@dataclass(frozen=True)
class LabelSet:
    version: int
    instructions: str
    labels: dict[str, str]          # 라벨 → 정의 문장 (LABELS 순서)

    def chat_prompt(self) -> str:
        lines = [self.instructions, "", "Routes:"]
        lines += [f"- {k}: {v}" for k, v in self.labels.items()]
        lines += ["", "Reply with JSON only, no other text:",
                  '{"route": "<one route>", "ranking": [all 4 routes, most likely first], '
                  '"confidence": <0 to 1, how sure you are of route>}']
        return "\n".join(lines)


def load_labels(path: Path | None = None) -> LabelSet:
    cfg = json.loads((path or LABELS_PATH).read_text(encoding="utf-8"))
    labels = cfg["labels"]
    if tuple(labels) != LABELS:
        raise ValueError(f"라벨은 {LABELS} 순서여야 합니다: {tuple(labels)}")
    return LabelSet(version=cfg.get("version", 0), instructions=cfg["instructions"], labels=dict(labels))
