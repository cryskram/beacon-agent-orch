from datetime import timedelta

import pytest

from beacon.checks import CheckOutcome
from beacon.db import utcnow
from beacon.events import _subs, subscribe
from beacon.models import Incident, Monitor
from beacon.worker import record_result


@pytest.fixture
def events():
    seen = []

    def opened(**kw):
        seen.append(("opened", kw))

    def resolved(**kw):
        seen.append(("resolved", kw))

    subscribe("incident.opened")(opened)
    subscribe("incident.resolved")(resolved)
    yield seen
    _subs["incident.opened"].remove(opened)
    _subs["incident.resolved"].remove(resolved)


def _monitor(db, name="api"):
    m = Monitor(name=name, type="http", target="https://example.com")
    db.add(m)
    db.commit()
    return m


def test_opens_once_resolves_on_recovery(db, events):
    m = _monitor(db)
    record_result(db, m, CheckOutcome(ok=False, error="timeout"))
    db.commit()
    record_result(db, m, CheckOutcome(ok=False, error="timeout again"))
    db.commit()
    inc = db.query(Incident).one()  # repeated failure does not open a second incident
    assert inc.cause == "timeout" and inc.resolved_at is None
    assert [e for e, _ in events] == ["opened"]
    assert events[0][1]["incident"].id == inc.id and events[0][1]["monitor"].id == m.id

    record_result(db, m, CheckOutcome(ok=True))
    db.commit()
    assert inc.resolved_at is not None and inc.resolved_at.tzinfo is not None
    record_result(db, m, CheckOutcome(ok=True))  # staying up emits nothing
    db.commit()
    assert [e for e, _ in events] == ["opened", "resolved"]
    assert events[1][1]["incident"].id == inc.id

    record_result(db, m, CheckOutcome(ok=False))  # next failure opens a fresh incident
    db.commit()
    assert db.query(Incident).count() == 2
    newest = db.query(Incident).order_by(Incident.id.desc()).first()
    assert newest.cause == "check failed" and newest.resolved_at is None
    assert [e for e, _ in events] == ["opened", "resolved", "opened"]


@pytest.fixture
def seeded(db):
    m1, m2 = _monitor(db, "one"), _monitor(db, "two")
    t0 = utcnow() - timedelta(hours=3)
    i1 = Incident(monitor_id=m1.id, started_at=t0, resolved_at=t0 + timedelta(minutes=5), cause="old")
    i2 = Incident(monitor_id=m1.id, started_at=t0 + timedelta(hours=1), cause="still down")
    i3 = Incident(monitor_id=m2.id, started_at=t0 + timedelta(hours=2), cause="other")
    db.add_all([i1, i2, i3])
    db.commit()
    return m1, m2, i1, i2, i3


def test_list_filters_order_and_fields(client, seeded):
    m1, m2, i1, i2, i3 = seeded
    items = client.get("/api/incidents").json()
    assert [i["id"] for i in items] == [i3.id, i2.id, i1.id]  # newest first
    assert items[0]["monitor_name"] == "two" and items[1]["monitor_name"] == "one"
    assert items[2]["duration_s"] == 300.0  # resolved: exact span
    assert items[1]["duration_s"] >= 7200  # open: measured to now
    assert items[1]["resolved_at"] is None

    r = client.get("/api/incidents", params={"monitor_id": m1.id}).json()
    assert [i["id"] for i in r] == [i2.id, i1.id]
    r = client.get("/api/incidents", params={"open": "true"}).json()
    assert [i["id"] for i in r] == [i3.id, i2.id]
    r = client.get("/api/incidents", params={"open": "false"}).json()
    assert [i["id"] for i in r] == [i1.id]
    r = client.get("/api/incidents", params={"limit": 1}).json()
    assert [i["id"] for i in r] == [i3.id]


def test_detail_and_ack(client, seeded):
    _, _, _, i2, _ = seeded
    r = client.get(f"/api/incidents/{i2.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["monitor_name"] == "one" and body["acknowledged"] is False

    r = client.post(f"/api/incidents/{i2.id}/ack")
    assert r.status_code == 200 and r.json()["acknowledged"] is True
    assert client.get(f"/api/incidents/{i2.id}").json()["acknowledged"] is True


def test_404s(client):
    assert client.get("/api/incidents/99999").status_code == 404
    assert client.post("/api/incidents/99999/ack").status_code == 404
