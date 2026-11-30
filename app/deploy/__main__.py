"""python -m app.deploy pack [--model M] [--out dist/workbuddy-data.zip]

배포용 검색 데이터 묶음을 만든다. 만든 파일은 Hugging Face 비공개 Dataset에 올린다 (docs/deploy.md).
출력되는 sha256은 버셀 환경변수 WORKBUDDY_DATA_SHA256에 넣는다.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.deploy.bundle import BUNDLE_NAME, pack
from app.retrieval.config import ROOT, load_settings


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m app.deploy")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("pack")
    s.add_argument("--model", default=None, help="임베딩 모델 (기본: .env의 EMBED_MODEL)")
    s.add_argument("--out", default=str(ROOT / "dist" / BUNDLE_NAME))
    a = p.parse_args(argv)
    info = pack(a.model or load_settings().embed_model, Path(a.out))
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print("\n→ 이 파일을 Hugging Face 비공개 Dataset에 올리고, sha256을 버셀 WORKBUDDY_DATA_SHA256에 넣으세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
