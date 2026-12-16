"""Check results listing + CSV/JSON export of results and incidents."""
import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..models import CheckResult, Incident, Monitor

router = APIRouter(tags=["export"])

_RESULT_FIELDS = ["ts", "monitor_id", "monitor_name", "ok", "latency_ms", "status_code", "error"]
_INCIDENT_FIELDS = ["id", "monitor_id", "monitor_name", "started_at", "resolved_at",
                    "duration_s", "cause", "acknowledged"]


@router.get("/monitors/{monitor_id}/results")
def list_results(monitor_id: int, limit: int = Query(50, ge=1, le=1000),
                 db: Session = Depends(get_db)):
    if db.get(Monitor, monitor_id) is None:
        raise HTTPException(404, "monitor not found")
    results = db.scalars(
        select(CheckResult).where(CheckResult.monitor_id == monitor_id)
        .order_by(CheckResult.ts.desc(), CheckResult.id.desc()).limit(limit)
    ).all()
    return [{"id": r.id, "ts": r.ts, "ok": r.ok, "latency_ms": r.latency_ms,
             "status_code": r.status_code, "error": r.error} for r in results]


def _csv_stream(header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    yield buf.getvalue()
    for row in rows:
        buf.seek(0)
        buf.truncate()
        writer.writerow(row)
        yield buf.getvalue()


def _result_rows(q, db: Session):
    for r, name in db.execute(q).yield_per(500):
        yield [r.ts.isoformat(), r.monitor_id, name, r.ok, r.latency_ms, r.status_code, r.error]


def _incident_rows(q, db: Session):
    for inc, name in db.execute(q).yield_per(500):
        end = inc.resolved_at or utcnow()
        yield [inc.id, inc.monitor_id, name, inc.started_at.isoformat(),
               inc.resolved_at.isoformat() if inc.resolved_at else None,
               (end - inc.started_at).total_seconds(), inc.cause, inc.acknowledged]


def _export_response(rows, fields: list[str], fmt: str, filename: str):
    if fmt == "json":
        return JSONResponse([dict(zip(fields, row, strict=True)) for row in rows])
    return StreamingResponse(_csv_stream(fields, rows), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/export/results")
def export_results(monitor_id: int | None = None, since: datetime | None = None,
                    until: datetime | None = None,
                    format: str = Query("csv", pattern="^(csv|json)$"),
                    db: Session = Depends(get_db)):
    q = select(CheckResult, Monitor.name).join(Monitor, CheckResult.monitor_id == Monitor.id)
    if monitor_id is not None:
        q = q.where(CheckResult.monitor_id == monitor_id)
    if since is not None:
        q = q.where(CheckResult.ts >= since)
    if until is not None:
        q = q.where(CheckResult.ts <= until)
    q = q.order_by(CheckResult.ts.desc(), CheckResult.id.desc())
    return _export_response(_result_rows(q, db), _RESULT_FIELDS, format, "results.csv")


@router.get("/export/incidents")
def export_incidents(format: str = Query("csv", pattern="^(csv|json)$"),
                     db: Session = Depends(get_db)):
    q = (select(Incident, Monitor.name).join(Monitor, Incident.monitor_id == Monitor.id)
         .order_by(Incident.started_at.desc(), Incident.id.desc()))
    return _export_response(_incident_rows(q, db), _INCIDENT_FIELDS, format, "incidents.csv")
