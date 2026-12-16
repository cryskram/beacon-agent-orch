"""Readiness probe, request IDs, and one JSON access-log line per request."""
import json
import logging
import re
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..db import SessionLocal, utcnow

router = APIRouter(tags=["observability"])

_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SKIP_ACCESS_LOG = {"/api/healthz", "/api/readyz"}
log = logging.getLogger("beacon.access")


@router.get("/readyz")
def readyz():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception as e:
        return JSONResponse(status_code=503, content={"status": "not_ready", "db": f"{type(e).__name__}: {e}"})
    return {"status": "ready", "db": "ok"}


def install(app):
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id

        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id

        if request.url.path not in _SKIP_ACCESS_LOG:
            log.info(json.dumps({
                "ts": utcnow().isoformat(),
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 3),
                "client": request.client.host if request.client else None,
            }))
        return response
