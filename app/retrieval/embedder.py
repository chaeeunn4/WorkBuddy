"""문장 → 벡터.

GatewayEmbedder  게이트웨이의 OpenAI 형식 /embeddings/ 호출 (배치, 재시도, 사용량 집계)
HashEmbedder     네트워크 없이 쓰는 단어 해시 벡터. 테스트와 파이프라인 점검용이며 성능 비교 대상이 아니다.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

from app.retrieval.config import Settings


class Embedder(Protocol):
    model: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class EmbeddingError(RuntimeError):
    pass


@dataclass
class GatewayEmbedder:
    settings: Settings
    model: str = ""
    batch_size: int = 64
    max_retries: int = 4
    usage_tokens: int = field(default=0, init=False)
    calls: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.model = self.model or self.settings.embed_model
        if not self.settings.api_key:
            raise EmbeddingError(".env에 API_KEY가 없습니다.")

    @property
    def url(self) -> str:
        return self.settings.base_url + self.settings.embed_path

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            out += self._post(texts[i:i + self.batch_size])
        return out

    def _post(self, batch: list[str]) -> list[list[float]]:
        import httpx

        headers = {"Authorization": f"Bearer {self.settings.api_key}"}
        body = {"model": self.model, "input": batch}
        for attempt in range(self.max_retries):
            try:
                r = httpx.post(self.url, json=body, headers=headers, timeout=self.settings.timeout,
                               follow_redirects=True)
            except httpx.TransportError as e:
                if attempt == self.max_retries - 1:
                    raise EmbeddingError(f"연결 실패: {e}") from e
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                time.sleep(2 ** attempt)
                continue
            if r.status_code != 200:
                raise EmbeddingError(f"{r.status_code} {self.url}: {r.text[:300]}")
            data = r.json()
            self.calls += 1
            self.usage_tokens += int((data.get("usage") or {}).get("total_tokens")
                                     or (data.get("usage") or {}).get("prompt_tokens") or 0)
            rows = sorted(data["data"], key=lambda d: d.get("index", 0))
            if len(rows) != len(batch):
                raise EmbeddingError(f"요청 {len(batch)}개, 응답 {len(rows)}개")
            return [row["embedding"] for row in rows]
        raise EmbeddingError("재시도 초과")


_word = re.compile(r"[a-z0-9]+")


@dataclass
class HashEmbedder:
    """소문자 단어를 해시해 고정 길이 벡터로 만든다 (단어가 겹칠수록 가깝다)."""
    model: str = "hash-test"
    dims: int = 256

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            v = [0.0] * self.dims
            for word in _word.findall(text.lower()):
                h = int(hashlib.md5(word.encode()).hexdigest(), 16)
                v[h % self.dims] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vectors.append([x / norm for x in v])
        return vectors
