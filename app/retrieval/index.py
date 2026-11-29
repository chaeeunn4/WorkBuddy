"""release의 청크를 임베딩해 Chroma에 저장한다. 인덱스는 (release, 임베딩 모델)마다 따로 만든다.

    data/index/<release_id>/<model>/
        chroma/                 Chroma 영구 저장소 (컬렉션 'chunks', 코사인 거리)
        index_manifest.json     release, 모델, 차원, 청크 수, chunks.jsonl 해시, 토큰 사용량

release가 바뀌면 새 인덱스를 만든다. 열 때 chunks.jsonl 해시가 다르면 거부한다(다른 데이터를 검색하지 않게).
"""

from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from app.retrieval.config import INDEX, model_slug
from app.retrieval.embedder import Embedder
from app.retrieval.release_store import Release

COLLECTION = "chunks"
META_KEYS = ("doc_key", "topic", "status", "corpus", "kind")


@dataclass
class Index:
    path: Path
    manifest: dict
    collection: object          # chromadb Collection


def index_dir(release_id: str, model: str, root: Path | None = None) -> Path:
    return (root or INDEX) / release_id / model_slug(model)


def _client(path: Path):
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(path=str(path / "chroma"), settings=Settings(anonymized_telemetry=False))


def estimate_tokens(release: Release) -> int:
    """영어 기준 대략 4글자 = 1토큰."""
    return sum(len(c["text"]) for c in release.chunks.values()) // 4


def build(release: Release, embedder: Embedder, root: Path | None = None, rebuild: bool = False,
          progress=None) -> Index:
    path = index_dir(release.release_id, embedder.model, root)
    if (path / "index_manifest.json").exists() and not rebuild:
        return open_index(release, embedder.model, root)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)

    ids = list(release.chunks)
    texts = [release.chunks[i]["text"] for i in ids]
    started = time.time()
    vectors: list[list[float]] = []
    step = 64
    for i in range(0, len(texts), step):
        vectors += embedder.embed(texts[i:i + step])
        if progress:
            progress(min(i + step, len(texts)), len(texts))

    collection = _client(path).get_or_create_collection(
        COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}})
    metas = [{k: str(release.chunks[i].get(k) or "") for k in META_KEYS} for i in ids]
    for i in range(0, len(ids), 500):
        collection.add(ids=ids[i:i + 500], embeddings=vectors[i:i + 500], metadatas=metas[i:i + 500])

    manifest = {
        "release_id": release.release_id,
        "model": embedder.model,
        "dims": len(vectors[0]) if vectors else 0,
        "chunks": len(ids),
        "chunks_sha256": release.chunks_sha256,
        "seconds": round(time.time() - started, 1),
        "usage_tokens": getattr(embedder, "usage_tokens", 0),
        "estimated_tokens": estimate_tokens(release),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (path / "index_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return Index(path, manifest, collection)


def open_index(release: Release, model: str, root: Path | None = None) -> Index:
    path = index_dir(release.release_id, model, root)
    mpath = path / "index_manifest.json"
    if not mpath.exists():
        raise FileNotFoundError(f"인덱스가 없습니다: {path} (python -m app.retrieval index --model {model})")
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    if manifest["chunks_sha256"] != release.chunks_sha256:
        raise ValueError(f"인덱스가 다른 청크로 만들어졌습니다: {path}. --rebuild로 다시 만드세요.")
    collection = _client(path).get_collection(COLLECTION)
    return Index(path, manifest, collection)


def list_indexes(release_id: str, root: Path | None = None) -> list[dict]:
    base = (root or INDEX) / release_id
    if not base.exists():
        return []
    return [json.loads((p / "index_manifest.json").read_text(encoding="utf-8"))
            for p in sorted(base.iterdir()) if (p / "index_manifest.json").exists()]
