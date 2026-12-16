"""Shields-style SVG badges for READMEs: uptime and status per monitor."""
from datetime import timedelta
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..models import CheckResult, Monitor

router = APIRouter(tags=["badges"])

Window = Literal["24h", "7d", "30d"]
WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}
FONT = "Verdana,Geneva,DejaVu Sans,sans-serif"


def _color(value: str) -> str:
    return {"green": "#4c1", "yellow": "#dfb317", "red": "#e05d44", "grey": "#9f9f9f"}[value]


def _uptime_color(pct: float) -> str:
    if pct >= 99:
        return _color("green")
    if pct >= 95:
        return _color("yellow")
    return _color("red")


def _width(text: str) -> int:
    # approximate: ~7px per character plus padding
    return 7 * len(text) + 20


QUOTES = {'"': "&quot;", "'": "&#39;"}


def _svg(label: str, value: str, fill: str) -> str:
    label, value = escape(label, QUOTES), escape(value, QUOTES)
    lw, vw = _width(label), _width(value)
    total = lw + vw
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img">'
        f'<rect width="{lw}" height="20" fill="#555"/>'
        f'<rect x="{lw}" width="{vw}" height="20" fill="{fill}"/>'
        f'<text x="{lw // 2}" y="14" text-anchor="middle" font-family="{FONT}" font-size="11" fill="#fff">{label}</text>'
        f'<text x="{lw + vw // 2}" y="14" text-anchor="middle" font-family="{FONT}" font-size="11" fill="#fff">{value}</text>'
        f"</svg>"
    )


def _badge_response(label: str, value: str, fill: str) -> Response:
    return Response(
        content=_svg(label, value, fill),
        media_type="image/svg+xml",
        headers={"Cache-Control": "max-age=60"},
    )


def _uptime_pct(db: Session, monitor_id: int, window: Window) -> float | None:
    since = utcnow() - WINDOWS[window]
    checks, up = db.execute(
        select(func.count(CheckResult.id), func.sum(case((CheckResult.ok.is_(True), 1), else_=0)))
        .where(CheckResult.monitor_id == monitor_id, CheckResult.ts >= since)
    ).one()
    if not checks:
        return None
    return round((up or 0) * 100 / checks, 2)


def _monitor_or_404(db: Session, monitor_id: int) -> Monitor:
    monitor = db.get(Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return monitor


@router.get("/monitors/{monitor_id}/badge.svg")
def uptime_badge(
    monitor_id: int,
    window: Window = "24h",
    label: str = "uptime",
    db: Session = Depends(get_db),
):
    _monitor_or_404(db, monitor_id)
    pct = _uptime_pct(db, monitor_id, window)
    if pct is None:
        return _badge_response(label, "n/a", _color("grey"))
    return _badge_response(label, f"{pct:.2f}%", _uptime_color(pct))


@router.get("/monitors/{monitor_id}/status.svg")
def status_badge(monitor_id: int, label: str = "status", db: Session = Depends(get_db)):
    monitor = _monitor_or_404(db, monitor_id)
    color = {"up": _color("green"), "down": _color("red")}.get(monitor.status, _color("grey"))
    return _badge_response(label, monitor.status, color)
