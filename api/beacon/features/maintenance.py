"""Maintenance windows: silence notifications during planned work."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import ForeignKey, and_, or_, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, UTCDateTime, get_db, utcnow
from ..models import Monitor
from ..notify import register_suppressor

router = APIRouter(tags=["maintenance"])


class MaintenanceWindow(Base):
    __tablename__ = "maintenance_windows"
    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[int | None] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), nullable=True, index=True
    )
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    reason: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


def _utc(dt: datetime) -> datetime:
    # UTCDateTime stores UTC wall time, so normalize offsets before binding.
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def in_maintenance(db: Session, monitor_id: int, at: datetime | None = None) -> bool:
    """True when a global or monitor-specific window covers `at` ([starts_at, ends_at))."""
    at = _utc(at or utcnow())
    stmt = select(MaintenanceWindow.id).where(
        MaintenanceWindow.starts_at <= at,
        MaintenanceWindow.ends_at > at,
        or_(MaintenanceWindow.monitor_id.is_(None), MaintenanceWindow.monitor_id == monitor_id),
    )
    return db.scalar(stmt.limit(1)) is not None


@register_suppressor
def suppress_maintenance(db, monitor) -> bool:
    return in_maintenance(db, monitor.id)


class WindowCreate(BaseModel):
    monitor_id: int | None = None
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None

    @model_validator(mode="after")
    def _validate(self):
        self.starts_at = _utc(self.starts_at)
        self.ends_at = _utc(self.ends_at)
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self


class WindowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monitor_id: int | None
    starts_at: datetime
    ends_at: datetime
    reason: str | None
    created_at: datetime


def _get_or_404(db: Session, window_id: int) -> MaintenanceWindow:
    window = db.get(MaintenanceWindow, window_id)
    if window is None:
        raise HTTPException(status_code=404, detail="maintenance window not found")
    return window


@router.get("/maintenance", response_model=list[WindowOut])
def list_windows(active: bool | None = None, db: Session = Depends(get_db)):
    stmt = select(MaintenanceWindow).order_by(MaintenanceWindow.id)
    if active is not None:
        now = utcnow()
        covering = and_(MaintenanceWindow.starts_at <= now, MaintenanceWindow.ends_at > now)
        stmt = stmt.where(covering if active else ~covering)
    return db.scalars(stmt).all()


@router.post("/maintenance", response_model=WindowOut, status_code=201)
def create_window(payload: WindowCreate, db: Session = Depends(get_db)):
    if payload.monitor_id is not None and db.get(Monitor, payload.monitor_id) is None:
        raise HTTPException(status_code=404, detail="monitor not found")
    window = MaintenanceWindow(**payload.model_dump())
    db.add(window)
    db.commit()
    db.refresh(window)
    return window


@router.get("/maintenance/{window_id}", response_model=WindowOut)
def get_window(window_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, window_id)


@router.delete("/maintenance/{window_id}", status_code=204)
def delete_window(window_id: int, db: Session = Depends(get_db)):
    db.delete(_get_or_404(db, window_id))
    db.commit()
