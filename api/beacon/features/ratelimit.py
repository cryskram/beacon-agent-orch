"""In-memory token-bucket rate limiting for /api/ requests, keyed per client."""
import math
import os
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse

# shortcut: per-process memory, use Redis if API is scaled out

_EXEMPT = ("/api/healthz", "/api/readyz", "/api/push/")
_IDLE_S = 600  # drop buckets idle longer than 10 min
_MAX_BUCKETS = 10_000  # prune idle buckets once the dict grows past this

_lock = threading.Lock()
_buckets: dict[str, tuple[float, float]] = {}  # client key -> (tokens left, last refill timestamp)


def _now() -> float:
    return time.monotonic()


def _limit() -> int:
    try:
        return int(os.getenv("RATE_LIMIT_PER_MIN", "600"))
    except ValueError:
        return 600


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Rightmost hop is the one our nginx appended; earlier hops are client-controlled.
        # shortcut: a client hitting the API port directly can still spoof it; firewall :8000 in prod.
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else ""


def _take(key: str, limit: int) -> tuple[bool, float]:
    """Consume one token for key; refill is limit tokens per 60 s. Returns (allowed, tokens left)."""
    now = _now()
    with _lock:
        tokens, last = _buckets.get(key, (float(limit), now))
        tokens = min(limit, tokens + (now - last) * limit / 60.0)
        allowed = tokens >= 1
        if allowed:
            tokens -= 1
        _buckets[key] = (tokens, now)
        if len(_buckets) > _MAX_BUCKETS:
            for k, (_, ts) in list(_buckets.items()):
                if now - ts > _IDLE_S:
                    del _buckets[k]
    return allowed, tokens


def install(app):
    @app.middleware("http")
    async def rate_limit(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        limit = _limit()  # read at request time; "0" disables
        if limit <= 0 or path.startswith(_EXEMPT):
            return await call_next(request)

        allowed, tokens = _take(_client_key(request), limit)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded"},
                headers={
                    "Retry-After": str(math.ceil((1 - tokens) * 60 / limit)),
                    "X-RateLimit-Remaining": "0",
                },
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(int(tokens))
        return response
