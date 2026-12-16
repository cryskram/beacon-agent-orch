"""Audit log for mutating API requests."""
# pyright: reportMissingImports=false
import logging
import os
import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, delete, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, SessionLocal, UTCDateTime, get_db, utcnow
from ..jobs import job

log = logging.getLogger("beacon.audit")
router = APIRouter(tags=["audit"])


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(2000))
    status_code: Mapped[int]
    actor: Mapped[str | None] = mapped_column(String(200), nullable=True)
    client_ip: Mapped[str] = mapped_column(String(255))
    duration_ms: Mapped[float]


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ts: datetime
    method: str
    path: str
    status_code: int
    actor: str | None
    client_ip: str
    duration_ms: float


def _should_log(request: Request) -> bool:
    return (
        request.method in {"POST", "PUT", "PATCH", "DELETE"}
        and request.url.path.startswith("/api/")
        and not request.url.path.startswith("/api/push/")
    )


def _record(request: Request, response, started: float) -> None:
    entry = AuditLog(
        ts=utcnow(),
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        actor=getattr(request.state, "api_key_name", None),
        client_ip=request.client.host if request.client else "",
        duration_ms=(time.perf_counter() - started) * 1000,
    )
    try:
        with SessionLocal() as db:
            db.add(entry)
            db.commit()
    except Exception:
        log.exception("failed to write audit log")


def install(app):
    @app.middleware("http")
    async def audit_requests(request: Request, call_next):
        if not _should_log(request):
            return await call_next(request)
        started = time.perf_counter()
        response = await call_next(request)
        _record(request, response, started)
        return response


@router.get("/audit", response_model=list[AuditLogOut])
def list_audit(
    limit: int = Query(100, ge=1, le=1000),
    method: str | None = None,
    path_prefix: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(AuditLog)
    if method:
        stmt = stmt.where(AuditLog.method == method.upper())
    if path_prefix:
        stmt = stmt.where(AuditLog.path.startswith(path_prefix))
    stmt = stmt.order_by(AuditLog.ts.desc(), AuditLog.id.desc()).limit(limit)
    return db.scalars(stmt).all()


def retention_days() -> int:
    try:
        return int(os.getenv("AUDIT_RETENTION_DAYS", "90"))
    except ValueError:
        return 90


def prune(db: Session, now: datetime | None = None) -> int:
    cutoff = (now or utcnow()) - timedelta(days=retention_days())
    return db.execute(delete(AuditLog).where(AuditLog.ts < cutoff)).rowcount or 0


@job(every_s=86400)
def prune_job(db: Session) -> None:
    prune(db)
