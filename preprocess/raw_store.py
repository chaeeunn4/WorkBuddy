"""원본 PDF 스냅샷 저장소.

data/raw/<source>/<snapshot_id>/
    original.pdf
    manifest.json   원래 파일 이름, 해시, 등록 시각

원칙
- 등록한 원본은 고치지 않는다. 새 판을 받으면 새 스냅샷으로 등록한다.
- 같은 파일(해시 동일)을 다시 등록하면 새로 만들지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from preprocess import settings

KST = timezone(timedelta(hours=9))
FILE_NAME = "original.pdf"


def now_kst() -> datetime:
    return datetime.now(KST)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass(frozen=True)
class Snapshot:
    source: str
    snapshot_id: str
    root: Path

    @property
    def path(self) -> Path:
        return self.root / self.source / self.snapshot_id

    @property
    def pdf(self) -> Path:
        return self.path / FILE_NAME

    @property
    def manifest(self) -> dict:
        return json.loads((self.path / "manifest.json").read_text(encoding="utf-8"))

    def verify(self) -> bool:
        return self.pdf.exists() and sha256_file(self.pdf) == self.manifest["sha256"]


def list_snapshots(source: str, root: Path | None = None) -> list[Snapshot]:
    root = root or settings.RAW
    base = root / source
    if not base.exists():
        return []
    return [Snapshot(source, p.name, root) for p in sorted(base.iterdir())
            if (p / "manifest.json").exists()]


def latest(source: str, root: Path | None = None) -> Snapshot | None:
    snaps = list_snapshots(source, root)
    return snaps[-1] if snaps else None


def register(source: str, pdf_path: Path, root: Path | None = None,
             snapshot_id: str | None = None) -> tuple[Snapshot, bool]:
    """(스냅샷, 새로 만들었는지)를 돌려준다."""
    pdf_path = Path(pdf_path)
    with pdf_path.open("rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError(f"PDF 파일이 아닙니다: {pdf_path}")
    digest = sha256_file(pdf_path)
    for snap in list_snapshots(source, root):
        if snap.manifest["sha256"] == digest:
            return snap, False

    root = root or settings.RAW
    sid = snapshot_id or now_kst().strftime("%Y%m%d-%H%M%S")
    snap = Snapshot(source, sid, root)
    snap.path.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(pdf_path, snap.pdf)
    (snap.path / "manifest.json").write_text(json.dumps({
        "source": source,
        "snapshot_id": sid,
        "original_name": pdf_path.name,
        "sha256": digest,
        "bytes": snap.pdf.stat().st_size,
        "registered_at": now_kst().isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    return snap, True
