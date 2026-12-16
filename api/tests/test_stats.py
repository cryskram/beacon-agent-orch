from datetime import datetime, timedelta, timezone

import pytest

from beacon.features import stats
from beacon.models import CheckResult, Incident, Monitor


def _monitor(db, status="unknown"):
    monitor = Monitor(name="test", type="http", target="https://example.test", status=status)
    db.add(monitor)
    db.flush()
    return monitor


def _check(db, monitor, ts, ok, latency_ms=None):
    db.add(CheckResult(monitor_id=monitor.id, ts=ts, ok=ok, latency_ms=latency_ms))


def test_monitor_stats_window_counts_and_nearest_rank_percentiles(client, db, monkeypatch):
    now = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(stats, "utcnow", lambda: now)
    monitor = _monitor(db)
    for hours, latency in enumerate((10, 20, 30, 40), start=1):
        _check(db, monitor, now - timedelta(hours=hours), True, latency)
    _check(db, monitor, now - timedelta(hours=5), False, 100)
    _check(db, monitor, now - timedelta(hours=25), True, 50)
    _check(db, monitor, now + timedelta(seconds=1), True, 60)
    db.commit()

    response = client.get(f"/api/monitors/{monitor.id}/stats")

    assert response.status_code == 200
    assert response.json() == {
        "window": "24h",
        "checks": 5,
        "up_checks": 4,
        "uptime_pct": 80.0,
        "latency_ms": {"avg": 25.0, "p50": 20.0, "p95": 40.0, "p99": 40.0, "min": 10.0, "max": 40.0},
    }


def test_monitor_stats_returns_nulls_without_checks(client, db, monkeypatch):
    monkeypatch.setattr(stats, "utcnow", lambda: datetime(2025, 1, 31, tzinfo=timezone.utc))
    monitor = _monitor(db)
    db.commit()

    response = client.get(f"/api/monitors/{monitor.id}/stats?window=30d")

    assert response.status_code == 200
    assert response.json() == {
        "window": "30d",
        "checks": 0,
        "up_checks": 0,
        "uptime_pct": None,
        "latency_ms": {"avg": None, "p50": None, "p95": None, "p99": None, "min": None, "max": None},
    }


def test_monitor_history_even_buckets_and_empty_bucket_nulls(client, db, monkeypatch):
    now = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
    start = now - timedelta(hours=24)
    monkeypatch.setattr(stats, "utcnow", lambda: now)
    monitor = _monitor(db)
    _check(db, monitor, start, True, 10)
    _check(db, monitor, start + timedelta(hours=6), False, 50)
    _check(db, monitor, now, True, 30)
    _check(db, monitor, start - timedelta(seconds=1), True, 99)
    db.commit()

    response = client.get(f"/api/monitors/{monitor.id}/history?window=24h&buckets=4")

    assert response.status_code == 200
    assert response.json() == [
        {"start": start.isoformat(), "checks": 1, "uptime_pct": 100.0, "avg_latency_ms": 10.0},
        {"start": (start + timedelta(hours=6)).isoformat(), "checks": 1, "uptime_pct": 0.0, "avg_latency_ms": None},
        {"start": (start + timedelta(hours=12)).isoformat(), "checks": 0, "uptime_pct": None, "avg_latency_ms": None},
        {"start": (start + timedelta(hours=18)).isoformat(), "checks": 1, "uptime_pct": 100.0, "avg_latency_ms": 30.0},
    ]


def test_stats_summary_aggregates_monitors_incidents_and_recent_checks(client, db, monkeypatch):
    now = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(stats, "utcnow", lambda: now)
    up = _monitor(db, "up")
    down = _monitor(db, "down")
    unknown = _monitor(db)
    _check(db, up, now - timedelta(hours=1), True, 5)
    _check(db, down, now - timedelta(hours=2), False, 8)
    _check(db, unknown, now - timedelta(hours=3), True, 12)
    _check(db, unknown, now - timedelta(hours=25), False, 99)
    db.add(Incident(monitor_id=down.id, started_at=now - timedelta(hours=1)))
    db.add(Incident(monitor_id=up.id, started_at=now - timedelta(days=2), resolved_at=now - timedelta(days=1)))
    db.commit()

    response = client.get("/api/stats/summary")

    assert response.status_code == 200
    assert response.json() == {
        "monitors": 3,
        "up": 1,
        "down": 1,
        "unknown": 1,
        "open_incidents": 1,
        "uptime_pct_24h": 66.67,
    }


@pytest.mark.parametrize("path", ["/api/monitors/999/stats", "/api/monitors/999/history"])
def test_monitor_stats_endpoints_return_404(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/api/monitors/1/stats?window=12h", "/api/monitors/1/history?window=12h"])
def test_stats_endpoints_reject_bad_windows(client, path):
    assert client.get(path).status_code == 422


@pytest.mark.parametrize("buckets", [0, 501])
def test_history_rejects_bucket_counts_outside_range(client, buckets):
    assert client.get(f"/api/monitors/1/history?buckets={buckets}").status_code == 422
