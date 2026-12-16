"""Check worker: runs due checks and periodic jobs. `python -m beacon.worker`"""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import select

from .checks import CHECKS, CheckOutcome
from .db import Base, SessionLocal, engine, utcnow
from .events import emit
from .jobs import due_jobs
from .models import CheckResult, Monitor
from .plugins import load_all

log = logging.getLogger("beacon.worker")
TICK_S = float(os.getenv("WORKER_TICK_S", "5"))


def record_result(db, monitor: Monitor, outcome: CheckOutcome, now: datetime | None = None) -> CheckResult:
    """Persist one check outcome, update monitor status, emit check.completed. Caller commits."""
    now = now or utcnow()
    result = CheckResult(monitor_id=monitor.id, ts=now, ok=outcome.ok, latency_ms=outcome.latency_ms,
                         status_code=outcome.status_code, error=outcome.error)
    db.add(result)
    previous = monitor.status
    monitor.status = "up" if outcome.ok else "down"
    monitor.last_checked_at = now
    db.flush()
    emit("check.completed", db=db, monitor=monitor, result=result, previous_status=previous)
    return result


def _safe_run(monitor: Monitor) -> CheckOutcome:
    try:
        return CHECKS[monitor.type](monitor)
    except Exception as e:  # a check must never kill the loop
        return CheckOutcome(ok=False, error=f"{type(e).__name__}: {e}")


def run_due_checks(db, now: datetime | None = None) -> int:
    now = now or utcnow()
    monitors = db.scalars(select(Monitor).where(Monitor.enabled.is_(True))).all()
    due = [m for m in monitors if m.type in CHECKS and
           (m.last_checked_at is None or (now - m.last_checked_at).total_seconds() >= m.interval_s)]
    if not due:
        return 0
    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(_safe_run, due))
    for m, o in zip(due, outcomes, strict=True):
        record_result(db, m, o, now)
    return len(due)


def tick() -> None:
    with SessionLocal() as db:
        run_due_checks(db)
        db.commit()
        for fn in due_jobs():
            try:
                fn(db)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("job %s failed", fn.__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    load_all()
    Base.metadata.create_all(engine)
    log.info("worker started: %d check types %s, tick %.1fs", len(CHECKS), sorted(CHECKS), TICK_S)
    while True:
        try:
            tick()
        except Exception:
            log.exception("tick failed")
        time.sleep(TICK_S)


if __name__ == "__main__":
    main()
