import io
import json
import zipfile

import pytest

from app.api.guard import RateLimiter, check_code
from app.deploy.bundle import ensure_data, extract, pack, sha256


# ── 데이터 묶음 ──────────────────────────────

def make_data(root, rid="R1", model="gemini-embedding-2"):
    rel = root / "processed" / "releases"
    (rel / rid).mkdir(parents=True)
    (rel / "CURRENT").write_text(rid)
    for n in ("manifest.json", "chunks.jsonl", "documents.jsonl"):
        (rel / rid / n).write_text("{}\n")
    (rel / rid / "report.md").write_text("not shipped")
    idx = root / "index" / rid / model / "chroma"
    idx.mkdir(parents=True)
    (idx / "chroma.sqlite3").write_bytes(b"db")
    (idx.parent / "index_manifest.json").write_text("{}")
    (root / "raw").mkdir()
    (root / "raw" / "guide.pdf").write_bytes(b"secret")
    return model


def test_pack_contains_only_release_and_one_index(tmp_path):
    model = make_data(tmp_path / "data")
    info = pack(model, tmp_path / "out.zip", data_root=tmp_path / "data")
    names = zipfile.ZipFile(tmp_path / "out.zip").namelist()
    assert "processed/releases/CURRENT" in names and "processed/releases/R1/chunks.jsonl" in names
    assert "index/R1/gemini-embedding-2/chroma/chroma.sqlite3" in names
    assert not any("raw" in n or "report.md" in n for n in names)
    assert info["sha256"] == sha256((tmp_path / "out.zip").read_bytes())


def test_pack_requires_index(tmp_path):
    make_data(tmp_path / "data")
    with pytest.raises(FileNotFoundError):
        pack("other-model", tmp_path / "out.zip", data_root=tmp_path / "data")


def test_extract_blocks_path_traversal(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        extract(buf.getvalue(), tmp_path / "dest")
    assert not (tmp_path / "evil.txt").exists()


def test_ensure_data_downloads_once_and_checks_hash(tmp_path, monkeypatch):
    model = make_data(tmp_path / "data")
    pack(model, tmp_path / "b.zip", data_root=tmp_path / "data")
    blob = (tmp_path / "b.zip").read_bytes()
    calls = []

    def dl(repo, name, token, rev):
        calls.append((repo, name, token, rev))
        return blob

    monkeypatch.setenv("WORKBUDDY_DATA_DIR", str(tmp_path / "rt"))
    monkeypatch.setenv("WORKBUDDY_DATA_REPO", "me/workbuddy-data")
    monkeypatch.setenv("HF_TOKEN", "hf_x")
    monkeypatch.setenv("WORKBUDDY_DATA_SHA256", sha256(blob))
    assert ensure_data(dl) == "downloaded"
    assert (tmp_path / "rt" / "processed" / "releases" / "CURRENT").read_text().strip() == "R1"
    assert ensure_data(dl) == "cached" and len(calls) == 1
    assert calls[0] == ("me/workbuddy-data", "workbuddy-data.zip", "hf_x", "main")
    monkeypatch.setenv("WORKBUDDY_DATA_DIR", str(tmp_path / "rt2"))
    monkeypatch.setenv("WORKBUDDY_DATA_SHA256", "0" * 64)
    with pytest.raises(RuntimeError):
        ensure_data(dl)


def test_ensure_data_skips_locally(monkeypatch):
    monkeypatch.delenv("WORKBUDDY_DATA_DIR", raising=False)
    monkeypatch.delenv("WORKBUDDY_DATA_REPO", raising=False)
    assert ensure_data(lambda *a: pytest.fail("should not download")) == "local"


# ── 접속 코드·요청 수 제한 ─────────────────────

def test_check_code(monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    assert check_code(None)
    monkeypatch.setenv("ACCESS_CODE", "blue-42")
    assert check_code(" blue-42 ") and not check_code("blue") and not check_code(None)


def test_rate_limiter_minute_and_day():
    t = [0.0]
    rl = RateLimiter(per_minute=2, per_day=3, clock=lambda: t[0])
    assert rl.allow("a") and rl.allow("a") and not rl.allow("a")
    assert rl.allow("b")
    t[0] = 61
    assert rl.allow("a") and not rl.allow("a")          # 하루 3회 다 씀
    t[0] = 86400 + 62
    assert rl.allow("a")
    assert RateLimiter(per_minute=0, per_day=0).allow("x")


def test_api_access_code_and_rate_limit(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.main import create_app
    from tests.test_api import FakePipeline

    monkeypatch.setenv("ACCESS_CODE", "blue-42")
    monkeypatch.setenv("RATE_PER_MINUTE", "2")
    monkeypatch.setenv("RATE_PER_DAY", "100")
    c = TestClient(create_app(FakePipeline), raise_server_exceptions=False)
    assert c.get("/api/health").json()["access_required"] is True
    assert c.get("/api/docs").status_code == 404                    # 공개 배포에서는 API 문서 숨김
    r = c.post("/api/chat", json={"message": "holiday?"})
    assert r.status_code == 401 and r.json()["detail"]["error_code"] == "access"
    assert c.post("/api/auth", json={"code": "nope"}).status_code == 401
    assert c.post("/api/auth", json={"code": "blue-42"}).json() == {"ok": True}
    h = {"X-Access-Code": "blue-42", "X-Forwarded-For": "1.2.3.4"}
    assert c.post("/api/chat", json={"message": "holiday?"}, headers=h).status_code == 200
    assert c.post("/api/chat", json={"message": "holiday?"}, headers=h).status_code == 200
    r = c.post("/api/chat", json={"message": "holiday?"}, headers=h)
    assert r.status_code == 429 and r.json()["detail"]["error_code"] == "rate_limited"
    h2 = {"X-Access-Code": "blue-42", "X-Forwarded-For": "5.6.7.8"}
    assert c.post("/api/chat", json={"message": "holiday?"}, headers=h2).status_code == 200


def test_vercel_config_is_valid():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    cfg = json.loads((root / "vercel.json").read_text(encoding="utf-8"))
    assert cfg["rewrites"][0]["destination"] == "/api/index"
    ignore = (root / ".vercelignore").read_text(encoding="utf-8")
    for must in ("data/raw/", "data/processed/", "data/index/", ".env", "_pdfs/"):
        assert must in ignore
