from datetime import datetime, timedelta, timezone

from beacon.db import utcnow
from beacon.features.maintenance import (
    MaintenanceWindow,
    in_maintenance,
    suppress_maintenance,
)
from beacon.models import Monitor
from beacon.notify import SUPPRESSORS


def _monitor(db, name="m"):
    m = Monitor(name=name, type="http", target="https://example.com")
    db.add(m)
    db.commit()
    return m


def _payload(**overrides):
    now = utcnow()
    data = {
        "starts_at": (now - timedelta(hours=1)).isoformat(),
        "ends_at": (now + timedelta(hours=1)).isoformat(),
        "reason": "planned deploy",
    }
    data.update(overrides)
    return data


def test_crud(client, db):
    r = client.post("/api/maintenance", json=_payload())
    assert r.status_code == 201
    w = r.json()
    assert w["monitor_id"] is None and w["reason"] == "planned deploy"
    assert w["starts_at"] and w["ends_at"] and w["created_at"]

    assert client.get("/api/maintenance").json() == [w]
    assert client.get(f"/api/maintenance/{w['id']}").json() == w
    assert client.delete(f"/api/maintenance/{w['id']}").status_code == 204
    assert client.get(f"/api/maintenance/{w['id']}").status_code == 404
    assert client.delete(f"/api/maintenance/{w['id']}").status_code == 404
    assert client.get("/api/maintenance").json() == []


def test_validation_and_missing_monitor(client):
    now = utcnow().isoformat()
    assert client.post("/api/maintenance", json=_payload(starts_at=now, ends_at=now)).status_code == 422
    assert client.post("/api/maintenance", json=_payload(
        starts_at=now, ends_at=(utcnow() - timedelta(minutes=1)).isoformat()
    )).status_code == 422
    assert client.post("/api/maintenance", json={"ends_at": now}).status_code == 422
    assert client.post("/api/maintenance", json=_payload(monitor_id=99999)).status_code == 404
    assert client.get("/api/maintenance/99999").status_code == 404


def test_active_filter(client):
    now = utcnow()
    active = client.post("/api/maintenance", json=_payload(reason="active")).json()
    past = client.post("/api/maintenance", json=_payload(
        reason="past",
        starts_at=(now - timedelta(hours=3)).isoformat(),
        ends_at=(now - timedelta(hours=2)).isoformat(),
    )).json()
    future = client.post("/api/maintenance", json=_payload(
        reason="future",
        starts_at=(now + timedelta(hours=2)).isoformat(),
        ends_at=(now + timedelta(hours=3)).isoformat(),
    )).json()

    assert [w["id"] for w in client.get("/api/maintenance", params={"active": "true"}).json()] == [active["id"]]
    assert [w["id"] for w in client.get("/api/maintenance", params={"active": "false"}).json()] == [past["id"], future["id"]]
    assert len(client.get("/api/maintenance").json()) == 3


def test_offset_datetimes_normalized(client, db):
    now = utcnow()
    offset = timezone(timedelta(hours=5, minutes=30))
    r = client.post("/api/maintenance", json={
        "starts_at": (now - timedelta(hours=1)).astimezone(offset).isoformat(),
        "ends_at": (now + timedelta(hours=1)).astimezone(offset).isoformat(),
    })
    assert r.status_code == 201
    assert client.get("/api/maintenance", params={"active": "true"}).json()[0]["id"] == r.json()["id"]
    m = _monitor(db)
    assert in_maintenance(db, m.id) is True


def test_global_vs_per_monitor(db):
    m1, m2 = _monitor(db, "one"), _monitor(db, "two")
    now = utcnow()
    db.add_all([
        MaintenanceWindow(monitor_id=m1.id, starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1)),
    ])
    db.commit()
    assert in_maintenance(db, m1.id, now) is True
    assert in_maintenance(db, m2.id, now) is False

    db.add(MaintenanceWindow(starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1)))
    db.commit()
    assert in_maintenance(db, m2.id, now) is True


def test_boundaries_and_default_now(db):
    m = _monitor(db)
    start = datetime(2024, 1, 1, 12, 0, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    db.add(MaintenanceWindow(monitor_id=m.id, starts_at=start, ends_at=end))
    db.commit()
    for at, expected in [
        (start - timedelta(microseconds=1), False),
        (start, True),
        (start + timedelta(minutes=30), True),
        (end - timedelta(microseconds=1), True),
        (end, False),
        (end + timedelta(seconds=1), False),
    ]:
        assert in_maintenance(db, m.id, at) is expected
    assert in_maintenance(db, m.id) is False  # default `at` is now

    db.add(MaintenanceWindow(starts_at=utcnow() - timedelta(minutes=5), ends_at=utcnow() + timedelta(minutes=5)))
    db.commit()
    assert in_maintenance(db, m.id) is True


def test_suppressor_registered_and_returns(db):
    assert suppress_maintenance in SUPPRESSORS
    m = _monitor(db)
    assert suppress_maintenance(db, m) is False
    db.add(MaintenanceWindow(starts_at=utcnow() - timedelta(minutes=5), ends_at=utcnow() + timedelta(minutes=5)))
    db.commit()
    assert suppress_maintenance(db, m) is True


def test_window_cascades_with_monitor(client, db):
    m = _monitor(db)
    w = client.post("/api/maintenance", json=_payload(monitor_id=m.id)).json()
    assert w["monitor_id"] == m.id
    assert client.delete(f"/api/monitors/{m.id}").status_code == 204
    assert client.get(f"/api/maintenance/{w['id']}").status_code == 404
