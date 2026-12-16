from beacon.checks import CHECKS, CheckOutcome, register
from beacon.events import _subs, subscribe
from beacon.models import Monitor
from beacon.worker import run_due_checks


def test_healthz(client):
    assert client.get("/api/healthz").json() == {"status": "ok"}


def test_worker_records_and_emits(db):
    seen = []
    register("fake")(lambda m: CheckOutcome(ok=False, error="boom"))
    sub = subscribe("check.completed")(lambda **kw: seen.append(kw["previous_status"]))
    try:
        db.add(Monitor(name="x", type="fake", target="t"))
        db.commit()
        assert run_due_checks(db) == 1
        db.commit()
        m = db.query(Monitor).one()
        assert m.status == "down" and m.last_checked_at.tzinfo is not None
        assert seen[-1] == "unknown"
        assert run_due_checks(db) == 0  # not due again yet
    finally:
        CHECKS.pop("fake")
        _subs["check.completed"].remove(sub)
