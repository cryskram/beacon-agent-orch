"""Prometheus metrics: hand-written text exposition (version 0.0.4), no prometheus_client.

Monitor state comes from the DB, HTTP counters live in this process' memory.
"""
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CheckResult, Incident, Monitor

router = APIRouter(tags=["metrics"])

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"

# shortcut: process-local counters (per worker, lost on restart) - use a shared store for multi-worker deployments.
_REQUESTS: dict[tuple[str, str], int] = defaultdict(int)
_DURATION_SUM: dict[tuple[str, str], float] = defaultdict(float)
_DURATION_COUNT: dict[tuple[str, str], int] = defaultdict(int)


def _escape_label(value) -> str:
    """Prometheus label value escaping: backslash, double quote, newline."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _escape_help(text: str) -> str:
    """Prometheus HELP escaping: backslash and newline (quotes are literal in HELP)."""
    return text.replace("\\", "\\\\").replace("\n", "\\n")


def _labels(**values) -> str:
    return "{" + ",".join(f'{key}="{_escape_label(value)}"' for key, value in values.items()) + "}"


def _num(value) -> str:
    return str(value) if isinstance(value, int) else repr(float(value))


def _help(name: str, text: str) -> str:
    return f"# HELP {name} {_escape_help(text)}"


def _type(name: str, kind: str) -> str:
    return f"# TYPE {name} {kind}"


def _latest_ok_latency(db: Session) -> dict[int, float | None]:
    """latency_ms of the latest successful check per monitor (None when that check had no latency)."""
    ranked = (
        select(
            CheckResult.monitor_id,
            CheckResult.latency_ms,
            func.row_number()
            .over(partition_by=CheckResult.monitor_id, order_by=(CheckResult.ts.desc(), CheckResult.id.desc()))
            .label("rn"),
        )
        .where(CheckResult.ok.is_(True))
        .subquery()
    )
    rows = db.execute(select(ranked.c.monitor_id, ranked.c.latency_ms).where(ranked.c.rn == 1)).all()
    return dict(rows)


def _render(db: Session) -> str:
    lines: list[str] = []

    monitors = list(db.scalars(select(Monitor).order_by(Monitor.id)).all())
    latencies = _latest_ok_latency(db)
    monitor_labels = {m.id: _labels(id=m.id, name=m.name, type=m.type) for m in monitors}

    lines.append(_help("beacon_monitor_up", "1 when the monitor is up, 0 when it is down (unknown monitors are omitted)."))
    lines.append(_type("beacon_monitor_up", "gauge"))
    for monitor in monitors:
        if monitor.status not in ("up", "down"):
            continue
        lines.append(f"beacon_monitor_up{monitor_labels[monitor.id]} {1 if monitor.status == 'up' else 0}")

    lines.append(_help("beacon_monitor_latency_ms", "Latency of the latest successful check, in milliseconds."))
    lines.append(_type("beacon_monitor_latency_ms", "gauge"))
    for monitor in monitors:
        latency = latencies.get(monitor.id)
        if latency is None:
            continue
        lines.append(f"beacon_monitor_latency_ms{monitor_labels[monitor.id]} {_num(latency)}")

    lines.append(_help("beacon_monitor_last_check_timestamp_seconds", "Unix timestamp of the monitor's last check."))
    lines.append(_type("beacon_monitor_last_check_timestamp_seconds", "gauge"))
    for monitor in monitors:
        if monitor.last_checked_at is None:
            continue
        lines.append(
            f"beacon_monitor_last_check_timestamp_seconds{monitor_labels[monitor.id]} "
            f"{_num(monitor.last_checked_at.timestamp())}"
        )

    open_incidents = db.scalar(select(func.count()).select_from(Incident).where(Incident.resolved_at.is_(None)))
    lines.append(_help("beacon_open_incidents", "Number of incidents that are still open."))
    lines.append(_type("beacon_open_incidents", "gauge"))
    lines.append(f"beacon_open_incidents {open_incidents or 0}")

    lines.append(_help("beacon_monitors_total", "Number of monitors."))
    lines.append(_type("beacon_monitors_total", "gauge"))
    lines.append(f"beacon_monitors_total {len(monitors)}")

    lines.append(_help("beacon_http_requests_total", "HTTP requests handled by this process, by method and status."))
    lines.append(_type("beacon_http_requests_total", "counter"))
    keys = sorted(set(_REQUESTS) | set(_DURATION_SUM) | set(_DURATION_COUNT))
    http_labels = {key: _labels(method=key[0], status=key[1]) for key in keys}
    for key in keys:
        lines.append(f"beacon_http_requests_total{http_labels[key]} {_REQUESTS[key]}")

    lines.append(_help("beacon_http_request_duration_seconds", "Time spent handling HTTP requests, by method and status."))
    lines.append(_type("beacon_http_request_duration_seconds", "summary"))
    for key in keys:
        lines.append(f"beacon_http_request_duration_seconds_sum{http_labels[key]} {_num(_DURATION_SUM[key])}")
    for key in keys:
        lines.append(f"beacon_http_request_duration_seconds_count{http_labels[key]} {_DURATION_COUNT[key]}")

    return "\n".join(lines) + "\n"


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    return Response(content=_render(db), media_type=CONTENT_TYPE)


def install(app):
    @app.middleware("http")
    async def count_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        key = (request.method, str(response.status_code))
        _REQUESTS[key] += 1
        _DURATION_SUM[key] += elapsed
        _DURATION_COUNT[key] += 1
        return response
