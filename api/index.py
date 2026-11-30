"""버셀 진입점: 모든 요청을 FastAPI 앱 하나로 보낸다 (vercel.json의 rewrites)."""

from app.api.main import app  # noqa: F401
