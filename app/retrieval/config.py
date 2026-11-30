"""검색 설정. 키와 주소는 저장소 루트의 .env에서만 읽는다 (커밋 금지).

.env
    API_KEY=...                                    게이트웨이 키
    BASE_URL=https://api.baze.co/v1/gateway        (생략 시 이 값)
    EMBED_MODEL=text-embedding-3-small             (생략 시 이 값)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
# 배포(버셀)에서는 release와 인덱스를 비공개 저장소에서 받아 WORKBUDDY_DATA_DIR(예: /tmp/wb-data)에 둔다
_RUNTIME_DATA = Path(os.environ["WORKBUDDY_DATA_DIR"]) if os.getenv("WORKBUDDY_DATA_DIR") else DATA
RELEASES = _RUNTIME_DATA / "processed" / "releases"
INDEX = _RUNTIME_DATA / "index"
EVAL = DATA / "eval"
POLICY_PATH = DATA / "reference" / "scope_policy.json"

DEFAULT_BASE_URL = "https://api.baze.co/v1/gateway"
DEFAULT_EMBED_MODEL = "text-embedding-3-small"


@dataclass(frozen=True)
class Settings:
    api_key: str | None
    base_url: str
    embed_model: str
    embed_path: str = "/embeddings/"     # 게이트웨이 문서의 경로 (끝 / 포함)
    timeout: float = 60.0


def load_settings(env_file: Path | None = None) -> Settings:
    try:
        from dotenv import load_dotenv
        load_dotenv(env_file or ROOT / ".env", override=False)
    except ImportError:          # python-dotenv가 없으면 환경 변수만 본다
        pass
    return Settings(
        api_key=(os.getenv("API_KEY") or "").strip() or None,
        base_url=(os.getenv("BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/"),
        embed_model=(os.getenv("EMBED_MODEL") or DEFAULT_EMBED_MODEL).strip(),
        embed_path=(os.getenv("EMBED_PATH") or "/embeddings/").strip(),
    )


def load_policy(path: Path | None = None) -> dict:
    return json.loads((path or POLICY_PATH).read_text(encoding="utf-8"))


def model_slug(model: str) -> str:
    """인덱스 폴더 이름용: 'text-embedding-3-small' → 'text-embedding-3-small', 'a/b' → 'a_b'"""
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in model)
