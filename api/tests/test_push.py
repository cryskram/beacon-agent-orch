from datetime import timedelta

from beacon.db import utcnow
from beacon.features.push import overdue_push_sweep
from beacon.models import CheckResult, Monitor


def _push(db, token="tok1", paused=False, interval_s=60, grace_s=30, created_ago_s=0):
    m = Monitor(name="cron", type="push", target="push", interval_s=interval_s, enabled=not paused,
                config={"token": token, "grace_s": grace_s}, created_at=utcnow() - timedelta(seconds=created_ago_s))
    db.add(m)
    db.commit()
    return m.id


def test_push_up_and_down_with_message(client, db):
    mid = _push(db)
    r = client.get("/api/push/tok1")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "monitor_id": mid}
    r = client.post("/api/push/tok1", params={"status": "down", "msg": "backup failed"})
    assert r.status_code == 200
    db.expire_all()
    m = db.get(Monitor, mid)
    assert m.status == "down"
    assert m.last_checked_at is not None
    res = db.query(CheckResult).filter_by(monitor_id=mid).order_by(CheckResult.id).all()
    assert [(x.ok, x.error) for x in res] == [(True, None), (False, "backup failed")]


def test_unknown_token_404(client):
    assert client.get("/api/push/nope").status_code == 404


def test_paused_monitor_404(client, db):
    _push(db, token="paused", paused=True)
    assert client.get("/api/push/paused").status_code == 404


def test_overdue_sweep_flips_down_once(db):
    mid = _push(db, interval_s=60, grace_s=30, created_ago_s=200)
    overdue_push_sweep(db)
    db.commit()
    overdue_push_sweep(db)
    db.commit()
    db.expire_all()
    assert db.get(Monitor, mid).status == "down"
    res = db.query(CheckResult).filter_by(monitor_id=mid).all()
    assert len(res) == 1
    assert res[0].ok is False
    assert res[0].error.startswith("no heartbeat for ")


def test_sweep_ignores_fresh_monitor(db):
    mid = _push(db, interval_s=60, grace_s=30, created_ago_s=10)
    overdue_push_sweep(db)
    db.commit()
    db.expire_all()
    assert db.get(Monitor, mid).status == "unknown"
    assert db.query(CheckResult).filter_by(monitor_id=mid).count() == 0


def test_later_push_recovers_down_monitor(client, db):
    mid = _push(db, interval_s=60, grace_s=30, created_ago_s=200)
    overdue_push_sweep(db)
    db.commit()
    assert client.post("/api/push/tok1").status_code == 200
    db.expire_all()
    assert db.get(Monitor, mid).status == "up"
