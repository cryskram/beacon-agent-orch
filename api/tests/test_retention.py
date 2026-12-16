"""Tests for data retention: pruning, env overrides and the /retention endpoints."""
from datetime import timedelta

from sqlalchemy import select

from beacon.db import utcnow
from beacon.features.retention import prune
from beacon.models import CheckResult, Incident, Monitor


def _monitor(db) -> Monitor:
    monitor = Monitor(name="m", type="http", target="https://example.test")
    db.add(monitor)
    db.flush()
    return monitor


def _result(db, monitor_id: int, ts) -> None:
    db.add(CheckResult(monitor_id=monitor_id, ts=ts, ok=True))


def _incident(db, monitor_id: int, started_at, resolved_at=None) -> None:
    db.add(Incident(monitor_id=monitor_id, started_at=started_at, resolved_at=resolved_at))


def test_prune_boundaries(db):
    now = utcnow()
    monitor = _monitor(db)
    keep_ts = now - timedelta(days=30)  # exactly at the cutoff survives
    _result(db, monitor.id, keep_ts)
    _result(db, monitor.id, keep_ts - timedelta(seconds=1))  # just older -> deleted
    resolved_keep = now - timedelta(days=365)
    _incident(db, monitor.id, resolved_keep - timedelta(days=1), resolved_keep)
    _incident(db, monitor.id, resolved_keep - timedelta(days=2), resolved_keep - timedelta(seconds=1))
    db.commit()

    counts = prune(db, now=now)
    db.commit()

    assert counts == {"check_results": 1, "incidents": 1}
    remaining_ts = sorted(db.scalars(select(CheckResult.ts)).all())
    assert remaining_ts == [keep_ts]
    remaining_incidents = db.scalars(select(Incident)).all()
    assert len(remaining_incidents) == 1
    assert remaining_incidents[0].resolved_at == resolved_keep


def test_open_incidents_survive(db):
    now = utcnow()
    monitor = _monitor(db)
    old = now - timedelta(days=2000)
    _incident(db, monitor.id, old)  # open: resolved_at is NULL
    db.commit()

    counts = prune(db, now=now)
    db.commit()

    assert counts == {"check_results": 0, "incidents": 0}
    assert len(db.scalars(select(Incident)).all()) == 1


def test_env_overrides(db, monkeypatch):
    monkeypatch.setenv("RETENTION_DAYS", "1")
    monkeypatch.setenv("INCIDENT_RETENTION_DAYS", "2")
    now = utcnow()
    monitor = _monitor(db)
    _result(db, monitor.id, now - timedelta(days=2))
    _result(db, monitor.id, now - timedelta(hours=12))
    _incident(db, monitor.id, now - timedelta(days=5), now - timedelta(days=3))
    _incident(db, monitor.id, now - timedelta(days=3), now - timedelta(days=1))
    db.commit()

    counts = prune(db, now=now)
    db.commit()

    assert counts == {"check_results": 1, "incidents": 1}
    assert len(db.scalars(select(CheckResult)).all()) == 1
    assert len(db.scalars(select(Incident)).all()) == 1


def test_get_retention_endpoint(client, db):
    now = utcnow()
    monitor = _monitor(db)
    older = now - timedelta(days=3)
    _result(db, monitor.id, older)
    _result(db, monitor.id, now)
    db.commit()

    body = client.get("/api/retention").json()
    assert body["retention_days"] == 30
    assert body["incident_retention_days"] == 365
    assert body["check_results"] == 2
    assert body["oldest_check_ts"].startswith(older.isoformat()[:19])


def test_run_endpoint_deletes_and_commits(client, db, monkeypatch):
    monkeypatch.setenv("RETENTION_DAYS", "7")
    monitor = _monitor(db)
    _result(db, monitor.id, utcnow() - timedelta(days=10))
    _result(db, monitor.id, utcnow())
    db.commit()

    response = client.post("/api/retention/run")
    assert response.status_code == 200
    assert response.json() == {"check_results": 1, "incidents": 0}
    assert len(db.scalars(select(CheckResult)).all()) == 1
