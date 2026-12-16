"""Data retention: hourly prune of old check results and resolved incidents."""
import logging
import os
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..jobs import job
from ..models import CheckResult, Incident

log = logging.getLogger("beacon.retention")
router = APIRouter(tags=["retention"])


def _days(name: str, default: int) -> int:
    # Read at call time so tests/deployments can change env without restarting imports.
    return int(os.getenv(name, str(default)))


def retention_days() -> int:
    return _days("RETENTION_DAYS", 30)


def incident_retention_days() -> int:
    return _days("INCIDENT_RETENTION_DAYS", 365)


def prune(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Delete expired check results and resolved incidents (bulk DELETE). Caller commits."""
    now = now or utcnow()
    check_cutoff = now - timedelta(days=retention_days())
    incident_cutoff = now - timedelta(days=incident_retention_days())
    results = db.execute(delete(CheckResult).where(CheckResult.ts < check_cutoff)).rowcount or 0
    incidents = db.execute(
        delete(Incident).where(Incident.resolved_at.is_not(None), Incident.resolved_at < incident_cutoff)
    ).rowcount or 0
    log.info("retention pruned %d check results, %d resolved incidents", results, incidents)
    return {"check_results": results, "incidents": incidents}


@job(every_s=3600)
def prune_job(db: Session) -> None:
    prune(db)


@router.get("/retention")
def get_retention(db: Session = Depends(get_db)):
    return {
        "retention_days": retention_days(),
        "incident_retention_days": incident_retention_days(),
        "check_results": db.scalar(select(func.count()).select_from(CheckResult)) or 0,
        "oldest_check_ts": db.scalar(select(func.min(CheckResult.ts))),
    }


@router.post("/retention/run")
def run_retention(db: Session = Depends(get_db)):
    deleted = prune(db)
    db.commit()
    return deleted
