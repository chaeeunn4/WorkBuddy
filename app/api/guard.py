"""공개 배포용 보호: 접속 코드 + IP별 요청 수 제한 (크레딧 보호). 저장 없이 메모리에서만 센다.

환경변수 (없으면 끔 → 로컬 개발은 그대로)
    ACCESS_CODE=...        화면에서 한 번 입력하는 코드. 요청 헤더 X-Access-Code로 확인
    RATE_PER_MINUTE=10     IP 하나당 분당 /api/chat·/api/calc 요청 수
    RATE_PER_DAY=150       IP 하나당 하루 요청 수

버셀은 요청이 몰리면 인스턴스를 여러 개 띄우므로 제한은 인스턴스마다 따로 센다 (대략적인 상한).
IP는 기록하지 않고, 센 뒤 기간이 지나면 버린다.
"""

from __future__ import annotations

import hmac
import os
import threading
import time
from collections import deque

from fastapi import HTTPException, Request


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


def check_code(given: str | None) -> bool:
    want = os.getenv("ACCESS_CODE") or ""
    if not want:
        return True
    return hmac.compare_digest((given or "").strip().encode(), want.strip().encode())


class RateLimiter:
    def __init__(self, per_minute: int | None = None, per_day: int | None = None, clock=time.monotonic):
        self.per_minute = per_minute if per_minute is not None else int(os.getenv("RATE_PER_MINUTE") or 0)
        self.per_day = per_day if per_day is not None else int(os.getenv("RATE_PER_DAY") or 0)
        self.clock = clock
        self.hits: dict[str, deque] = {}
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if not self.per_minute and not self.per_day:
            return True
        now = self.clock()
        with self.lock:
            q = self.hits.setdefault(key, deque())
            while q and now - q[0] > 86400:
                q.popleft()
            last_minute = sum(1 for t in q if now - t <= 60)
            if (self.per_minute and last_minute >= self.per_minute) or (self.per_day and len(q) >= self.per_day):
                return False
            q.append(now)
            if len(self.hits) > 10000:          # 오래된 IP 정리 (메모리 보호)
                for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 86400]:
                    del self.hits[k]
            return True


def guard(limiter: RateLimiter):
    """/api/chat·/api/calc에 붙이는 의존성. 코드가 틀리면 401, 너무 잦으면 429 (화면이 error_code로 문구를 고름)."""
    def dep(request: Request):
        if not check_code(request.headers.get("x-access-code")):
            raise HTTPException(status_code=401, detail={"error_code": "access"})
        if not limiter.allow(client_ip(request)):
            raise HTTPException(status_code=429, detail={"error_code": "rate_limited"})
    return dep
