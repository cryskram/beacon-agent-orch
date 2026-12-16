"""Incidents: opened on a failed check, resolved on recovery. List/detail/ack API."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..events import emit, subscribe
from ..models import Incident, Monitor

router = APIRouter(tags=["incidents"])


@subscribe("check.completed")
def _on_check_completed(db, monitor, result, previous_status):
    inc = db.scalars(
        select(Incident).where(Incident.monitor_id == monitor.id, Incident.resolved_at.is_(None))
    ).first()
    if not result.ok and inc is None:
        inc = Incident(monitor_id=monitor.id, cause=result.error or "check failed")
        db.add(inc)
        db.flush()
        emit("incident.opened", db=db, monitor=monitor, incident=inc)
    elif result.ok and inc is not None:
        inc.resolved_at = utcnow()
        db.flush()
        emit("incident.resolved", db=db, monitor=monitor, incident=inc)


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    monitor_id: int
    monitor_name: str
    started_at: datetime
    resolved_at: datetime | None = None
    cause: str | None = None
    acknowledged: bool
    duration_s: float


def _out(inc: Incident, monitor_name: str) -> IncidentOut:
    end = inc.resolved_at or utcnow()
    return IncidentOut(id=inc.id, monitor_id=inc.monitor_id, monitor_name=monitor_name,
                       started_at=inc.started_at, resolved_at=inc.resolved_at, cause=inc.cause,
                       acknowledged=inc.acknowledged, duration_s=(end - inc.started_at).total_seconds())


def _with_name(db: Session, incident_id: int):
    row = db.execute(
        select(Incident, Monitor.name).join(Monitor, Incident.monitor_id == Monitor.id)
        .where(Incident.id == incident_id)
    ).first()
    if row is None:
        raise HTTPException(404, "incident not found")
    return row


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(monitor_id: int | None = None, open: bool | None = None,
                   limit: int = Query(50, ge=1), db: Session = Depends(get_db)):
    q = select(Incident, Monitor.name).join(Monitor, Incident.monitor_id == Monitor.id)
    if monitor_id is not None:
        q = q.where(Incident.monitor_id == monitor_id)
    if open is not None:
        q = q.where(Incident.resolved_at.is_(None) if open else Incident.resolved_at.is_not(None))
    rows = db.execute(q.order_by(Incident.started_at.desc(), Incident.id.desc()).limit(limit)).all()
    return [_out(inc, name) for inc, name in rows]


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    inc, name = _with_name(db, incident_id)
    return _out(inc, name)


@router.post("/incidents/{incident_id}/ack", response_model=IncidentOut)
def ack_incident(incident_id: int, db: Session = Depends(get_db)):
    inc, name = _with_name(db, incident_id)
    inc.acknowledged = True
    db.commit()
    return _out(inc, name)
