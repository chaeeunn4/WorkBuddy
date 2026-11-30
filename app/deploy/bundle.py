"""배포용 검색 데이터 묶음: 만들기(pack, 내 PC) / 받기(ensure_data, 서버 시작 때).

묶음 = 현재 release(문서·청크) + 그 release의 인덱스(선택한 임베딩 모델 하나)
    processed/releases/CURRENT
    processed/releases/<release>/{manifest.json, chunks.jsonl, documents.jsonl}
    index/<release>/<model>/**

가이드북 본문이 들어 있어 공개 저장소(GitHub)에 올리지 않는다. Hugging Face 비공개 Dataset에 두고,
서버는 HF_TOKEN으로 받아 WORKBUDDY_DATA_DIR(/tmp/wb-data)에 푼다.
"""

from __future__ import annotations

import hashlib
import io
import os
import threading
import zipfile
from pathlib import Path
from typing import Callable

from app.retrieval.config import DATA, model_slug

BUNDLE_NAME = "workbuddy-data.zip"
RELEASE_FILES = ("manifest.json", "chunks.jsonl", "documents.jsonl")
_lock = threading.Lock()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pack(model: str, out: Path, data_root: Path | None = None) -> dict:
    root = data_root or DATA
    releases = root / "processed" / "releases"
    rid = (releases / "CURRENT").read_text(encoding="utf-8").strip()
    idx = root / "index" / rid / model_slug(model)
    if not (idx / "index_manifest.json").exists():
        raise FileNotFoundError(f"인덱스가 없습니다: {idx} (EMBED_MODEL이 맞는지 확인)")
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("processed/releases/CURRENT", rid + "\n")
        for name in RELEASE_FILES:
            z.write(releases / rid / name, f"processed/releases/{rid}/{name}")
        for f in sorted(idx.rglob("*")):
            if f.is_file():
                z.write(f, f"index/{rid}/{model_slug(model)}/{f.relative_to(idx).as_posix()}")
    data = buf.getvalue()
    out.write_bytes(data)
    return {"path": str(out), "release": rid, "model": model, "bytes": len(data), "sha256": sha256(data)}


def extract(data: bytes, dest: Path) -> None:
    """경로 탈출(../, 절대 경로)을 막고 푼다."""
    dest.mkdir(parents=True, exist_ok=True)
    base = dest.resolve()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            target = (dest / info.filename).resolve()
            if base not in target.parents and target != base:
                raise ValueError(f"묶음에 잘못된 경로가 있습니다: {info.filename}")
        z.extractall(dest)


def hf_download(repo: str, filename: str, token: str | None, revision: str = "main") -> bytes:
    import httpx

    url = f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{filename}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    r = httpx.get(url, headers=headers, follow_redirects=True, timeout=120.0)
    if r.status_code != 200:
        raise RuntimeError(f"데이터 묶음을 받지 못했습니다 (HTTP {r.status_code}). WORKBUDDY_DATA_REPO와 HF_TOKEN을 확인하세요.")
    return r.content


def ensure_data(download: Callable[..., bytes] = hf_download) -> str:
    """WORKBUDDY_DATA_DIR에 데이터가 없으면 받아서 푼다. 로컬 개발(환경변수 없음)에서는 아무것도 안 한다."""
    target = os.getenv("WORKBUDDY_DATA_DIR")
    repo = os.getenv("WORKBUDDY_DATA_REPO")
    if not target or not repo:
        return "local"
    dest = Path(target)
    with _lock:
        if (dest / "processed" / "releases" / "CURRENT").exists():
            return "cached"
        data = download(repo, os.getenv("WORKBUDDY_DATA_FILE") or BUNDLE_NAME, os.getenv("HF_TOKEN"),
                        os.getenv("WORKBUDDY_DATA_REVISION") or "main")
        want = (os.getenv("WORKBUDDY_DATA_SHA256") or "").strip().lower()
        if want and sha256(data) != want:
            raise RuntimeError("데이터 묶음의 sha256이 WORKBUDDY_DATA_SHA256과 다릅니다.")
        extract(data, dest)
        return "downloaded"
