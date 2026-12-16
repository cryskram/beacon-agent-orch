from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from beacon.features import statuspage
from beacon.models import CheckResult, Incident, Monitor

NOW = datetime(2025, 3, 31, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def now(monkeypatch):
    monkeypatch.setattr(statuspage, "utcnow", lambda: NOW)
    return NOW


def _monitor(db, name="m", status="unknown", enabled=True, config=None):
    m = Monitor(name=name, type="http", target="https://example.test", status=status,
                enabled=enabled, config=config)
    db.add(m)
    db.flush()
    return m


def _check(db, monitor, ts, ok):
    db.add(CheckResult(monitor_id=monitor.id, ts=ts, ok=ok))


def _incident(db, monitor, started_at, resolved_at=None):
    db.add(Incident(monitor_id=monitor.id, started_at=started_at, resolved_at=resolved_at,
                    cause="boom"))


def test_status_aggregates_90_days_and_filters_monitors(client, db, now):
    a = _monitor(db, "alpha", "up")
    b = _monitor(db, "beta", "down")
    disabled = _monitor(db, "disabled", "up", enabled=False)
    private = _monitor(db, "private", "up", config={"public": False})

    for ts, ok in [
        (datetime(2025, 3, 31, 10, tzinfo=timezone.utc), True),
        (datetime(2025, 3, 31, 11, tzinfo=timezone.utc), True),
        (datetime(2025, 3, 30, 10, tzinfo=timezone.utc), False),
        (datetime(2025, 3, 30, 13, tzinfo=timezone.utc), False),
        (datetime(2025, 3, 29, 10, tzinfo=timezone.utc), True),
        (datetime(2025, 3, 28, 10, tzinfo=timezone.utc), False),
        (datetime(2025, 1, 1, 0, 30, tzinfo=timezone.utc), True),
        (datetime(2024, 12, 31, 23, tzinfo=timezone.utc), True),  # before the 90-day window
        (datetime(2025, 4, 1, tzinfo=timezone.utc), True),  # in the future
    ]:
        _check(db, a, ts, ok)
    _check(db, disabled, now - timedelta(hours=1), True)
    _check(db, private, now - timedelta(hours=1), True)
    db.commit()

    body = client.get("/api/status").json()

    assert body["overall"] == "major_outage"  # beta down is half of the two public monitors
    assert body["updated_at"] == NOW.isoformat()
    assert [m["id"] for m in body["monitors"]] == [a.id, b.id]

    alpha = body["monitors"][0]
    assert alpha["name"] == "alpha" and alpha["type"] == "http" and alpha["status"] == "up"
    assert alpha["uptime_24h"] == 66.67  # 2 up of 3 checks in the last 24h
    assert alpha["uptime_90d"] == 57.14  # 4 up of 7 checks in the 90-day window
    assert len(alpha["days"]) == 90
    assert alpha["days"][0]["date"] == "2025-01-01"
    assert alpha["days"][-1]["date"] == "2025-03-31"
    assert alpha["days"][0]["uptime_pct"] == 100.0
    assert alpha["days"][1]["uptime_pct"] is None
    assert alpha["days"][86]["uptime_pct"] == 0.0  # 2025-03-28
    assert alpha["days"][87]["uptime_pct"] == 100.0  # 2025-03-29
    assert alpha["days"][88]["uptime_pct"] == 0.0  # 2025-03-30
    assert alpha["days"][89]["uptime_pct"] == 100.0  # 2025-03-31

    beta = body["monitors"][1]
    assert beta["status"] == "down"
    assert beta["uptime_24h"] is None and beta["uptime_90d"] is None
    assert all(d["uptime_pct"] is None for d in beta["days"])


@pytest.mark.parametrize("statuses,expected", [
    (["up", "up", "up"], "operational"),
    (["up", "down", "up"], "degraded"),
    (["down", "down", "up"], "major_outage"),
    (["down"], "major_outage"),
])
def test_overall_status(client, db, now, statuses, expected):
    for status in statuses:
        _monitor(db, status, status)
    db.commit()
    assert client.get("/api/status").json()["overall"] == expected


def test_empty_status_page(client, db, now):
    body = client.get("/api/status").json()
    assert body == {"overall": "operational", "updated_at": NOW.isoformat(),
                    "monitors": [], "open_incidents": [], "recent_incidents": []}


def test_incidents_open_and_recent(client, db, now):
    a = _monitor(db, "alpha", "up")
    b = _monitor(db, "beta", "down")
    _incident(db, a, now - timedelta(hours=2))  # open
    _incident(db, b, now - timedelta(hours=1))  # open
    _incident(db, a, now - timedelta(days=20))  # open, old
    _incident(db, a, now - timedelta(days=3), now - timedelta(days=2))  # recent
    _incident(db, b, now - timedelta(days=5), now - timedelta(days=4))  # recent
    _incident(db, a, now - timedelta(days=20), now - timedelta(days=10))  # too old
    db.commit()

    body = client.get("/api/status").json()

    assert [i["monitor_name"] for i in body["open_incidents"]] == ["beta", "alpha", "alpha"]
    assert all(i["resolved_at"] is None for i in body["open_incidents"])
    assert body["recent_incidents"][0]["monitor_name"] == "alpha"
    assert body["recent_incidents"][0]["duration_s"] == 86400.0
    assert [i["monitor_name"] for i in body["recent_incidents"]] == ["alpha", "beta"]
    assert all(i["resolved_at"] is not None for i in body["recent_incidents"])


def test_recent_incidents_capped_at_ten(client, db, now):
    a = _monitor(db, "alpha", "up")
    for hour in range(12):
        resolved = now - timedelta(hours=hour)
        _incident(db, a, resolved - timedelta(minutes=30), resolved)
    db.commit()
    recent = client.get("/api/status").json()["recent_incidents"]
    assert len(recent) == 10
    assert recent == sorted(recent, key=lambda i: i["resolved_at"], reverse=True)


def test_in_maintenance_key_only_when_module_importable(client, db, now, monkeypatch):
    a = _monitor(db, "alpha", "up")
    _monitor(db, "beta", "down")
    db.commit()

    monkeypatch.setattr(statuspage, "maintenance",
                        SimpleNamespace(in_maintenance=lambda db, monitor_id: monitor_id == a.id))
    body = client.get("/api/status").json()
    assert body["monitors"][0]["in_maintenance"] is True
    assert body["monitors"][1]["in_maintenance"] is False

    monkeypatch.setattr(statuspage, "maintenance", None)
    body = client.get("/api/status").json()
    assert all("in_maintenance" not in m for m in body["monitors"])
