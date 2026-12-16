"""Public status page API: GET /status (read-only, no auth)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..models import CheckResult, Incident, Monitor

try:
    from . import maintenance
except ImportError:
    maintenance = None

router = APIRouter(tags=["statuspage"])

DAYS = 90


class DayOut(BaseModel):
    date: str
    uptime_pct: float | None


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    monitor_id: int
    monitor_name: str
    started_at: datetime
    resolved_at: datetime | None = None
    cause: str | None = None
    duration_s: float


def _uptime(up: int, total: int) -> float | None:
    return round(up * 100 / total, 2) if total else None


def _incident_out(inc: Incident, monitor_name: str, now: datetime) -> IncidentOut:
    end = inc.resolved_at or now
    return IncidentOut(id=inc.id, monitor_id=inc.monitor_id, monitor_name=monitor_name,
                       started_at=inc.started_at, resolved_at=inc.resolved_at, cause=inc.cause,
                       duration_s=(end - inc.started_at).total_seconds())


@router.get("/status")
def status(db: Session = Depends(get_db)):
    now = utcnow()
    day0 = (now - timedelta(days=DAYS - 1)).date()
    start = datetime(day0.year, day0.month, day0.day, tzinfo=timezone.utc)
    cut24 = now - timedelta(hours=24)

    monitors = [m for m in db.scalars(
        select(Monitor).where(Monitor.enabled.is_(True)).order_by(Monitor.id)
    ).all() if (m.config or {}).get("public", True)]
    names = {m.id: m.name for m in monitors}
    ids = list(names)

    # One query for every public monitor: bucket by UTC date in Python.
    buckets = {m.id: [[0, 0] for _ in range(DAYS)] for m in monitors}
    totals = {m.id: [0, 0, 0, 0] for m in monitors}  # up_24h, n_24h, up_90d, n_90d
    if ids:
        rows = db.execute(
            select(CheckResult.monitor_id, CheckResult.ts, CheckResult.ok).where(
                CheckResult.ts >= start, CheckResult.ts <= now, CheckResult.monitor_id.in_(ids)
            )
        ).all()
        for monitor_id, ts, ok in rows:
            bucket = buckets.get(monitor_id)
            if bucket is None:
                continue
            index = (ts.date() - day0).days
            if 0 <= index < DAYS:
                cell = bucket[index]
                cell[0] += 1
                cell[1] += 1 if ok else 0
            t = totals[monitor_id]
            if ts >= cut24:
                t[0] += 1 if ok else 0
                t[1] += 1
            t[2] += 1 if ok else 0
            t[3] += 1

    down = sum(1 for m in monitors if m.status == "down")
    if down == 0 or not monitors:
        overall = "operational"
    elif down * 2 >= len(monitors):
        overall = "major_outage"
    else:
        overall = "degraded"

    out_monitors = []
    for m in monitors:
        up24, n24, up90, n90 = totals[m.id]
        item = {
            "id": m.id,
            "name": m.name,
            "type": m.type,
            "status": m.status,
            "uptime_24h": _uptime(up24, n24),
            "uptime_90d": _uptime(up90, n90),
            "days": [
                DayOut(date=(day0 + timedelta(days=i)).isoformat(),
                       uptime_pct=_uptime(cell[1], cell[0])).model_dump()
                for i, cell in enumerate(buckets[m.id])
            ],
        }
        if maintenance is not None:
            item["in_maintenance"] = bool(maintenance.in_maintenance(db, m.id))
        out_monitors.append(item)

    open_incidents = db.scalars(
        select(Incident).where(Incident.resolved_at.is_(None), Incident.monitor_id.in_(ids))
        .order_by(Incident.started_at.desc(), Incident.id.desc())
    ).all()
    recent_incidents = db.scalars(
        select(Incident).where(Incident.resolved_at.is_not(None),
                               Incident.resolved_at >= now - timedelta(days=7),
                               Incident.monitor_id.in_(ids))
        .order_by(Incident.resolved_at.desc(), Incident.id.desc()).limit(10)
    ).all()

    return {
        "overall": overall,
        "updated_at": now.isoformat(),
        "monitors": out_monitors,
        "open_incidents": [_incident_out(i, names[i.monitor_id], now).model_dump() for i in open_incidents],
        "recent_incidents": [_incident_out(i, names[i.monitor_id], now).model_dump() for i in recent_incidents],
    }
