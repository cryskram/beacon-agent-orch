"""Monitors CRUD API. The core resource everything else uses."""
import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Monitor

router = APIRouter(tags=["monitors"])

MonitorType = Literal["http", "tcp", "dns", "ssl", "push"]


def validate_target(type_: str, target: str) -> str:
    """Validate `target` for the given monitor type. Returns the normalized target."""
    target = (target or "").strip()
    if type_ == "http":
        if not target.startswith(("http://", "https://")):
            raise ValueError("http target must start with http:// or https://")
    elif type_ == "tcp":
        host, sep, port = target.rpartition(":")
        if not sep or not host:
            raise ValueError("tcp target must be host:port")
        try:
            port_num = int(port)
        except ValueError:
            raise ValueError("tcp port must be a number") from None
        if not 1 <= port_num <= 65535:
            raise ValueError("tcp port must be 1-65535")
    elif type_ == "ssl":
        if not target:
            raise ValueError("ssl target must be host or host:port")
        if ":" in target:
            host, _, port = target.rpartition(":")
            try:
                port_num = int(port)
            except ValueError:
                raise ValueError("ssl port must be a number") from None
            if not host or not 1 <= port_num <= 65535:
                raise ValueError("ssl port must be 1-65535")
    elif type_ == "dns":
        if not target:
            raise ValueError("dns target must be a hostname")
    elif type_ == "push":
        return target or "push"
    return target


class MonitorCreate(BaseModel):
    name: str
    type: MonitorType
    target: str = ""
    interval_s: int = Field(default=60, ge=10)
    timeout_s: float = Field(default=10.0, gt=0, le=60)
    enabled: bool = True
    config: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_target(self):
        self.target = validate_target(self.type, self.target)
        return self


class MonitorUpdate(BaseModel):
    name: str | None = None
    type: MonitorType | None = None
    target: str | None = None
    interval_s: int | None = Field(default=None, ge=10)
    timeout_s: float | None = Field(default=None, gt=0, le=60)
    enabled: bool | None = None
    config: dict | None = None


class MonitorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    target: str
    interval_s: int
    timeout_s: float
    enabled: bool
    config: dict
    status: str
    last_checked_at: datetime | None
    created_at: datetime


def _finalize_push(monitor: Monitor) -> None:
    """Generate a push token and default grace_s for push monitors."""
    if monitor.type == "push":
        config = dict(monitor.config or {})
        if not config.get("token"):
            config["token"] = secrets.token_urlsafe(16)
        config.setdefault("grace_s", 60)
        monitor.config = config


def _get_or_404(db: Session, monitor_id: int) -> Monitor:
    monitor = db.get(Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="monitor not found")
    return monitor


@router.get("/monitors", response_model=list[MonitorOut])
def list_monitors(
    enabled: bool | None = None,
    type: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Monitor).order_by(Monitor.id)
    if enabled is not None:
        stmt = stmt.where(Monitor.enabled.is_(enabled))
    if type is not None:
        stmt = stmt.where(Monitor.type == type)
    return db.scalars(stmt).all()


@router.post("/monitors", response_model=MonitorOut, status_code=201)
def create_monitor(payload: MonitorCreate, db: Session = Depends(get_db)):
    monitor = Monitor(**payload.model_dump())
    _finalize_push(monitor)
    db.add(monitor)
    db.commit()
    db.refresh(monitor)
    return monitor


@router.get("/monitors/{monitor_id}", response_model=MonitorOut)
def get_monitor(monitor_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, monitor_id)


@router.patch("/monitors/{monitor_id}", response_model=MonitorOut)
def update_monitor(monitor_id: int, payload: MonitorUpdate, db: Session = Depends(get_db)):
    monitor = _get_or_404(db, monitor_id)
    data = payload.model_dump(exclude_unset=True)
    effective_type = data.get("type", monitor.type)
    if "target" in data:
        try:
            data["target"] = validate_target(effective_type, data["target"])
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    for field, value in data.items():
        setattr(monitor, field, value)
    _finalize_push(monitor)
    db.commit()
    db.refresh(monitor)
    return monitor


@router.delete("/monitors/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: int, db: Session = Depends(get_db)):
    monitor = _get_or_404(db, monitor_id)
    db.delete(monitor)
    db.commit()


@router.post("/monitors/{monitor_id}/pause", response_model=MonitorOut)
def pause_monitor(monitor_id: int, db: Session = Depends(get_db)):
    monitor = _get_or_404(db, monitor_id)
    monitor.enabled = False
    db.commit()
    db.refresh(monitor)
    return monitor


@router.post("/monitors/{monitor_id}/resume", response_model=MonitorOut)
def resume_monitor(monitor_id: int, db: Session = Depends(get_db)):
    monitor = _get_or_404(db, monitor_id)
    monitor.enabled = True
    db.commit()
    db.refresh(monitor)
    return monitor
