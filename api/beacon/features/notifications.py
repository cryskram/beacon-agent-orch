"""Notification channels CRUD, test/delivery endpoints, and incident event dispatcher."""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import ForeignKey, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, UTCDateTime, get_db, utcnow
from ..events import subscribe
from ..models import NotificationChannel
from ..notify import NOTIFIERS, SUPPRESSORS, build_message

log = logging.getLogger("beacon.notifications")
router = APIRouter(tags=["notifications"])


class NotificationLog(Base):
    __tablename__ = "notification_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="CASCADE"), index=True
    )
    event: Mapped[str] = mapped_column(String(50))
    ok: Mapped[bool]
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


def validate_channel(type_: str, config: dict) -> None:
    if type_ not in NOTIFIERS:
        raise ValueError(f"unknown channel type: {type_}")
    if not isinstance(config, dict):
        raise ValueError("config must be an object")
    if type_ == "webhook":
        url = config.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise ValueError("webhook channel requires config.url starting with http:// or https://")
    elif type_ == "slack":
        webhook_url = config.get("webhook_url")
        if not isinstance(webhook_url, str) or not webhook_url.strip():
            raise ValueError("slack channel requires config.webhook_url")
    elif type_ == "email":
        to = config.get("to")
        if not isinstance(to, str) or "@" not in to:
            raise ValueError("email channel requires config.to containing '@'")


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: str
    config: dict = Field(default_factory=dict)
    enabled: bool = True

    @model_validator(mode="after")
    def _validate(self):
        validate_channel(self.type, self.config)
        return self


class ChannelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = None
    config: dict | None = None
    enabled: bool | None = None


class ChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    config: dict
    enabled: bool
    created_at: datetime


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: int
    event: str
    ok: bool
    error: str | None = None
    ts: datetime


def _get_or_404(db: Session, channel_id: int) -> NotificationChannel:
    channel = db.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="channel not found")
    return channel


def _deliver_one(db: Session, channel: NotificationChannel, event: str, message: dict) -> NotificationLog:
    ok = True
    error: str | None = None
    notifier = NOTIFIERS.get(channel.type)
    if notifier is None:
        ok = False
        error = f"unknown notifier: {channel.type}"
    else:
        try:
            notifier(channel.config or {}, message)
        except Exception as exc:
            ok = False
            error = f"{type(exc).__name__}: {exc}"
    entry = NotificationLog(
        channel_id=channel.id,
        event=event,
        ok=ok,
        error=error,
    )
    db.add(entry)
    db.flush()
    return entry


def _dispatch_incident(event: str, db: Session, monitor, incident) -> None:
    try:
        for sup in list(SUPPRESSORS):
            try:
                if sup(db, monitor):
                    return
            except Exception:
                log.exception("suppressor %s failed", getattr(sup, "__name__", sup))

        channels = db.scalars(
            select(NotificationChannel)
            .where(NotificationChannel.enabled.is_(True))
            .order_by(NotificationChannel.id)
        ).all()
        if not channels:
            return
        message = build_message(event, monitor, incident)
        for channel in channels:
            _deliver_one(db, channel, event, message)
    except Exception:
        log.exception("notification dispatch failed for %s", event)


@subscribe("incident.opened")
def _on_incident_opened(db, monitor, incident, **_):
    _dispatch_incident("incident.opened", db, monitor, incident)


@subscribe("incident.resolved")
def _on_incident_resolved(db, monitor, incident, **_):
    _dispatch_incident("incident.resolved", db, monitor, incident)


@router.get("/channels", response_model=list[ChannelOut])
def list_channels(
    enabled: bool | None = None,
    type: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(NotificationChannel).order_by(NotificationChannel.id)
    if enabled is not None:
        stmt = stmt.where(NotificationChannel.enabled.is_(enabled))
    if type is not None:
        stmt = stmt.where(NotificationChannel.type == type)
    return db.scalars(stmt).all()


@router.post("/channels", response_model=ChannelOut, status_code=201)
def create_channel(payload: ChannelCreate, db: Session = Depends(get_db)):
    channel = NotificationChannel(**payload.model_dump())
    db.add(channel)
    db.commit()
    db.refresh(channel)
    return channel


@router.get("/channels/{channel_id}", response_model=ChannelOut)
def get_channel(channel_id: int, db: Session = Depends(get_db)):
    return _get_or_404(db, channel_id)


@router.patch("/channels/{channel_id}", response_model=ChannelOut)
def update_channel(channel_id: int, payload: ChannelUpdate, db: Session = Depends(get_db)):
    channel = _get_or_404(db, channel_id)
    data = payload.model_dump(exclude_unset=True)
    effective_type = data.get("type", channel.type)
    effective_config = data.get("config", channel.config)
    try:
        validate_channel(effective_type, effective_config)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    for field, value in data.items():
        setattr(channel, field, value)
    db.commit()
    db.refresh(channel)
    return channel


@router.delete("/channels/{channel_id}", status_code=204)
def delete_channel(channel_id: int, db: Session = Depends(get_db)):
    channel = _get_or_404(db, channel_id)
    db.delete(channel)
    db.commit()


@router.post("/channels/{channel_id}/test")
def test_channel(channel_id: int, db: Session = Depends(get_db)):
    channel = _get_or_404(db, channel_id)
    message = {
        "event": "test",
        "monitor": {"id": 0, "name": "test", "type": "http", "target": "https://example.com"},
        "incident": {
            "id": 0,
            "started_at": utcnow().isoformat(),
            "resolved_at": None,
            "cause": "test notification",
        },
        "text": f"[TEST] {channel.name}",
    }
    entry = _deliver_one(db, channel, "test", message)
    db.commit()
    return {"ok": entry.ok, "error": entry.error}


@router.get("/channels/{channel_id}/deliveries", response_model=list[DeliveryOut])
def list_deliveries(channel_id: int, db: Session = Depends(get_db)):
    _get_or_404(db, channel_id)
    stmt = (
        select(NotificationLog)
        .where(NotificationLog.channel_id == channel_id)
        .order_by(NotificationLog.ts.desc(), NotificationLog.id.desc())
        .limit(50)
    )
    return db.scalars(stmt).all()
