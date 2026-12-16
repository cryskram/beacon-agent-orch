"""Push (heartbeat) monitors: cron jobs call Beacon; a periodic sweep flags the ones that went silent."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..checks import CheckOutcome
from ..db import get_db, utcnow
from ..jobs import job
from ..models import Monitor
from ..worker import record_result

router = APIRouter(tags=["push"])


def _push_monitors(db: Session) -> list[Monitor]:
    return list(db.scalars(select(Monitor).where(Monitor.type == "push", Monitor.enabled.is_(True))).all())


@router.api_route("/push/{token}", methods=["GET", "POST"])
def heartbeat(token: str, status: Literal["up", "down"] = "up", msg: str | None = None, db: Session = Depends(get_db)):
    monitor = next((m for m in _push_monitors(db) if (m.config or {}).get("token") == token), None)
    if monitor is None:
        raise HTTPException(404, "unknown push token")
    record_result(db, monitor, CheckOutcome(ok=status != "down", error=msg if status == "down" else None))
    db.commit()
    return {"ok": True, "monitor_id": monitor.id}


@job(every_s=15)
def overdue_push_sweep(db: Session) -> None:
    """Mark push monitors down when no heartbeat arrived within interval_s + grace_s. Worker commits."""
    now = utcnow()
    for m in _push_monitors(db):
        if m.status == "down":
            continue
        reference = m.last_checked_at or m.created_at
        limit = m.interval_s + (m.config or {}).get("grace_s", 60)
        silent_s = (now - reference).total_seconds()
        if silent_s > limit:
            record_result(db, m, CheckOutcome(ok=False, error=f"no heartbeat for {int(silent_s)}s"), now)
