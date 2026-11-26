"""경로 설정."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
REFERENCE = DATA / "reference"

CORPUS_PATH = REFERENCE / "corpus.json"
TOPICS_PATH = REFERENCE / "statute_topics.json"
RATES_PATH = REFERENCE / "rates.json"
