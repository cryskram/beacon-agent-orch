"""Tags for grouping monitors."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import ForeignKey, String, UniqueConstraint, case, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..db import Base, get_db
from ..models import Monitor

router = APIRouter(tags=["tags"])

TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")


class MonitorTag(Base):
    __tablename__ = "monitor_tags"
    __table_args__ = (UniqueConstraint("monitor_id", "tag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    monitor_id: Mapped[int] = mapped_column(
        ForeignKey("monitors.id", ondelete="CASCADE"), index=True
    )
    tag: Mapped[str] = mapped_column(String(50))


class TagsPayload(BaseModel):
    tags: list[str]

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, tags: list[str]) -> list[str]:
        normalized = set()
        for tag in tags:
            value = tag.strip().lower()
            if not TAG_RE.fullmatch(value):
                raise ValueError("tag must match ^[a-z0-9][a-z0-9_-]{0,49}$")
            normalized.add(value)
        return sorted(normalized)


class TagSummaryOut(BaseModel):
    tag: str
    count: int
    up: int
    down: int


class TagMonitorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: str
    target: str
    status: str


class TagsOut(BaseModel):
    tags: list[str]


def _monitor_or_404(db: Session, monitor_id: int) -> Monitor:
    monitor = db.get(Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="monitor not found")
    return monitor


@router.get("/tags", response_model=list[TagSummaryOut])
def list_tags(db: Session = Depends(get_db)):
    stmt = (
        select(
            MonitorTag.tag,
            func.count(MonitorTag.monitor_id).label("count"),
            func.coalesce(
                func.sum(case((Monitor.status == "up", 1), else_=0)), 0
            ).label("up"),
            func.coalesce(
                func.sum(case((Monitor.status == "down", 1), else_=0)), 0
            ).label("down"),
        )
        .join(Monitor, Monitor.id == MonitorTag.monitor_id)
        .group_by(MonitorTag.tag)
        .order_by(MonitorTag.tag)
    )
    return [dict(row) for row in db.execute(stmt).mappings().all()]


@router.get("/tags/{tag}/monitors", response_model=list[TagMonitorOut])
def monitors_for_tag(tag: str, db: Session = Depends(get_db)):
    stmt = (
        select(Monitor)
        .join(MonitorTag, MonitorTag.monitor_id == Monitor.id)
        .where(MonitorTag.tag == tag.strip().lower())
        .order_by(Monitor.id)
    )
    return db.scalars(stmt).all()


@router.get("/monitors/{monitor_id}/tags", response_model=TagsOut)
def get_monitor_tags(monitor_id: int, db: Session = Depends(get_db)):
    _monitor_or_404(db, monitor_id)
    tags = db.scalars(
        select(MonitorTag.tag)
        .where(MonitorTag.monitor_id == monitor_id)
        .order_by(MonitorTag.tag)
    ).all()
    return {"tags": tags}


@router.put("/monitors/{monitor_id}/tags", response_model=TagsOut)
def replace_monitor_tags(
    monitor_id: int, payload: TagsPayload, db: Session = Depends(get_db)
):
    _monitor_or_404(db, monitor_id)
    db.execute(delete(MonitorTag).where(MonitorTag.monitor_id == monitor_id))
    db.add_all([MonitorTag(monitor_id=monitor_id, tag=tag) for tag in payload.tags])
    db.commit()
    return {"tags": payload.tags}
