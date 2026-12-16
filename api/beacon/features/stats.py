from datetime import timedelta
from math import ceil, floor
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..models import CheckResult, Incident, Monitor

router = APIRouter(tags=["stats"])
Window = Literal["24h", "7d", "30d"]
WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}


def _bounds(window: Window, now):
    return now - WINDOWS[window], now


def _check_counts(db: Session, start, end, monitor_id: int | None = None):
    stmt = select(
        func.count(CheckResult.id),
        func.coalesce(func.sum(case((CheckResult.ok.is_(True), 1), else_=0)), 0),
    ).where(CheckResult.ts >= start, CheckResult.ts <= end)
    if monitor_id is not None:
        stmt = stmt.where(CheckResult.monitor_id == monitor_id)
    checks, up_checks = db.execute(stmt).one()
    return checks or 0, up_checks or 0


def _uptime_pct(up_checks: int, checks: int):
    return round(up_checks * 100 / checks, 2) if checks else None


def _nearest_rank(values: list[float], percentile: float):
    return values[ceil(percentile * len(values)) - 1]


def _latency_stats(values: list[float]):
    if not values:
        return dict.fromkeys(("avg", "p50", "p95", "p99", "min", "max"))
    values.sort()
    return {
        "avg": sum(values) / len(values),
        "p50": _nearest_rank(values, 0.50),
        "p95": _nearest_rank(values, 0.95),
        "p99": _nearest_rank(values, 0.99),
        "min": values[0],
        "max": values[-1],
    }


def _monitor_or_404(db: Session, monitor_id: int):
    monitor = db.get(Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return monitor


@router.get("/monitors/{monitor_id}/stats")
def monitor_stats(
    monitor_id: int,
    window: Window = "24h",
    db: Session = Depends(get_db),
):
    _monitor_or_404(db, monitor_id)
    start, end = _bounds(window, utcnow())
    checks, up_checks = _check_counts(db, start, end, monitor_id)
    latencies = [
        value for value in db.scalars(
            select(CheckResult.latency_ms).where(
                CheckResult.monitor_id == monitor_id,
                CheckResult.ts >= start,
                CheckResult.ts <= end,
                CheckResult.ok.is_(True),
                CheckResult.latency_ms.is_not(None),
            )
        ).all()
        if value is not None
    ]
    return {
        "window": window,
        "checks": checks,
        "up_checks": up_checks,
        "uptime_pct": _uptime_pct(up_checks, checks),
        "latency_ms": _latency_stats(latencies),
    }


@router.get("/monitors/{monitor_id}/history")
def monitor_history(
    monitor_id: int,
    window: Window = "24h",
    buckets: int = Query(default=48, ge=1, le=500),
    db: Session = Depends(get_db),
):
    _monitor_or_404(db, monitor_id)
    start, end = _bounds(window, utcnow())
    bucket_seconds = (end - start).total_seconds() / buckets
    rows = db.execute(
        select(CheckResult.ts, CheckResult.ok, CheckResult.latency_ms).where(
            CheckResult.monitor_id == monitor_id,
            CheckResult.ts >= start,
            CheckResult.ts <= end,
        )
    ).all()
    data = [
        {
            "start": (start + (end - start) * (index / buckets)).isoformat(),
            "checks": 0,
            "up_checks": 0,
            "latencies": [],
        }
        for index in range(buckets)
    ]
    for ts, ok, latency_ms in rows:
        index = min(floor((ts - start).total_seconds() / bucket_seconds), buckets - 1)
        bucket = data[index]
        bucket["checks"] += 1
        bucket["up_checks"] += 1 if ok else 0
        if ok and latency_ms is not None:
            bucket["latencies"].append(latency_ms)
    return [
        {
            "start": bucket["start"],
            "checks": bucket["checks"],
            "uptime_pct": _uptime_pct(bucket["up_checks"], bucket["checks"]),
            "avg_latency_ms": sum(bucket["latencies"]) / len(bucket["latencies"]) if bucket["latencies"] else None,
        }
        for bucket in data
    ]


@router.get("/stats/summary")
def stats_summary(db: Session = Depends(get_db)):
    now = utcnow()
    start, end = _bounds("24h", now)
    status_counts = dict(db.execute(select(Monitor.status, func.count()).group_by(Monitor.status)).all())
    checks, up_checks = _check_counts(db, start, end)
    open_incidents = db.scalar(
        select(func.count()).select_from(Incident).where(Incident.resolved_at.is_(None))
    )
    return {
        "monitors": sum(status_counts.values()),
        "up": status_counts.get("up", 0),
        "down": status_counts.get("down", 0),
        "unknown": status_counts.get("unknown", 0),
        "open_incidents": open_incidents or 0,
        "uptime_pct_24h": _uptime_pct(up_checks, checks),
    }
