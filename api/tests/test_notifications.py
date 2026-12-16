import hashlib
import hmac
import json

import httpx
import pytest

from beacon.events import emit
from beacon.features.notifications import NotificationLog
from beacon.models import Incident, Monitor
from beacon.notify import NOTIFIERS, SUPPRESSORS
from beacon.notify.webhook import send_webhook


@pytest.fixture
def fake_notifier():
    calls: list[tuple[dict, dict]] = []

    def _send(config: dict, message: dict) -> None:
        if config.get("fail"):
            raise RuntimeError("simulated delivery failure")
        calls.append((config, message))

    NOTIFIERS["fake"] = _send
    try:
        yield calls
    finally:
        NOTIFIERS.pop("fake", None)


def test_channels_crud_and_validation(client, fake_notifier):
    # Unknown notifier type -> 422
    r = client.post("/api/channels", json={"name": "bad", "type": "nonexistent", "config": {}})
    assert r.status_code == 422

    # Webhook requires http(s) url -> 422
    r = client.post("/api/channels", json={"name": "wh", "type": "webhook", "config": {"url": "ftp://example.com"}})
    assert r.status_code == 422
    r = client.post("/api/channels", json={"name": "wh", "type": "webhook", "config": {}})
    assert r.status_code == 422

    # Slack validation (ensure slack key registered in NOTIFIERS at request time)
    had_slack = "slack" in NOTIFIERS
    prev_slack = NOTIFIERS.get("slack")
    NOTIFIERS.setdefault("slack", lambda cfg, msg: None)
    try:
        r = client.post("/api/channels", json={"name": "sl", "type": "slack", "config": {}})
        assert r.status_code == 422
        r = client.post(
            "/api/channels",
            json={"name": "sl", "type": "slack", "config": {"webhook_url": "https://hooks.slack.com/services/T/B/X"}},
        )
        assert r.status_code == 201
    finally:
        if not had_slack:
            NOTIFIERS.pop("slack", None)
        elif prev_slack is not None:
            NOTIFIERS["slack"] = prev_slack

    # Email validation (ensure email key registered in NOTIFIERS at request time)
    had_email = "email" in NOTIFIERS
    prev_email = NOTIFIERS.get("email")
    NOTIFIERS.setdefault("email", lambda cfg, msg: None)
    try:
        r = client.post("/api/channels", json={"name": "em", "type": "email", "config": {"to": "not-an-email"}})
        assert r.status_code == 422
        r = client.post("/api/channels", json={"name": "em", "type": "email", "config": {"to": "ops@example.com"}})
        assert r.status_code == 201
    finally:
        if not had_email:
            NOTIFIERS.pop("email", None)
        elif prev_email is not None:
            NOTIFIERS["email"] = prev_email

    # Create valid webhook channel
    r = client.post(
        "/api/channels",
        json={"name": "Pager", "type": "webhook", "config": {"url": "https://example.com/hook"}},
    )
    assert r.status_code == 201
    ch = r.json()
    cid = ch["id"]
    assert ch["name"] == "Pager"
    assert ch["enabled"] is True

    # Get & list
    assert client.get(f"/api/channels/{cid}").status_code == 200
    assert client.get("/api/channels/99999").status_code == 404
    all_channels = client.get("/api/channels").json()
    assert any(c["id"] == cid for c in all_channels)

    # Patch validation & update
    r = client.patch(f"/api/channels/{cid}", json={"config": {"url": "invalid"}})
    assert r.status_code == 422
    r = client.patch(f"/api/channels/{cid}", json={"name": "PagerDuty", "enabled": False})
    assert r.status_code == 200
    assert r.json()["name"] == "PagerDuty"
    assert r.json()["enabled"] is False

    # Delete
    assert client.delete(f"/api/channels/{cid}").status_code == 204
    assert client.get(f"/api/channels/{cid}").status_code == 404


def test_test_endpoint_and_deliveries(client, fake_notifier):
    r = client.post("/api/channels", json={"name": "FakeOK", "type": "fake", "config": {"tag": "v1"}})
    assert r.status_code == 201
    cid = r.json()["id"]

    res = client.post(f"/api/channels/{cid}/test")
    assert res.status_code == 200
    assert res.json() == {"ok": True, "error": None}
    assert len(fake_notifier) == 1
    assert fake_notifier[0][1]["event"] == "test"

    # Patch to fail and test again
    client.patch(f"/api/channels/{cid}", json={"config": {"fail": True}})
    res2 = client.post(f"/api/channels/{cid}/test")
    assert res2.status_code == 200
    body2 = res2.json()
    assert body2["ok"] is False
    assert "simulated delivery failure" in body2["error"]

    deliveries = client.get(f"/api/channels/{cid}/deliveries").json()
    assert len(deliveries) == 2
    assert deliveries[0]["ok"] is False
    assert deliveries[1]["ok"] is True


def test_dispatch_on_emit_and_failure_logged(client, db, fake_notifier):
    c_ok = client.post("/api/channels", json={"name": "ok-ch", "type": "fake", "config": {"id": 1}}).json()
    c_fail = client.post("/api/channels", json={"name": "fail-ch", "type": "fake", "config": {"fail": True}}).json()
    client.post("/api/channels", json={"name": "disabled-ch", "type": "fake", "config": {"id": 3}, "enabled": False})

    mon = Monitor(name="API", type="http", target="https://example.com")
    db.add(mon)
    db.flush()
    inc = Incident(monitor_id=mon.id, cause="500 Internal Server Error")
    db.add(inc)
    db.flush()

    emit("incident.opened", db=db, monitor=mon, incident=inc)
    emit("incident.resolved", db=db, monitor=mon, incident=inc)
    db.commit()

    # Only enabled non-failing channel succeeded (once for opened, once for resolved)
    assert len(fake_notifier) == 2
    assert fake_notifier[0][1]["event"] == "incident.opened"
    assert fake_notifier[1][1]["event"] == "incident.resolved"

    ok_deliv = client.get(f"/api/channels/{c_ok['id']}/deliveries").json()
    assert len(ok_deliv) == 2
    assert all(d["ok"] is True and d["error"] is None for d in ok_deliv)

    fail_deliv = client.get(f"/api/channels/{c_fail['id']}/deliveries").json()
    assert len(fail_deliv) == 2
    assert all(d["ok"] is False and "simulated delivery failure" in d["error"] for d in fail_deliv)

    # Deleting channel cascades notification_log rows
    client.delete(f"/api/channels/{c_ok['id']}")
    remaining = db.query(NotificationLog).filter_by(channel_id=c_ok["id"]).all()
    assert remaining == []


def test_suppressor_skips_dispatch(client, db, fake_notifier):
    ch = client.post("/api/channels", json={"name": "ok-ch", "type": "fake", "config": {}}).json()
    mon = Monitor(name="Suppressed API", type="http", target="https://example.com")
    db.add(mon)
    db.flush()
    inc = Incident(monitor_id=mon.id, cause="maintenance")
    db.add(inc)
    db.flush()

    def _suppress_all(_db, _monitor) -> bool:
        return True

    SUPPRESSORS.append(_suppress_all)
    try:
        emit("incident.opened", db=db, monitor=mon, incident=inc)
        db.commit()
    finally:
        SUPPRESSORS.remove(_suppress_all)

    assert fake_notifier == []
    assert client.get(f"/api/channels/{ch['id']}/deliveries").json() == []


def test_webhook_notifier_signature_and_status():
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.url.path == "/fail":
            return httpx.Response(502, text="bad gateway")
        return httpx.Response(200, json={"received": True})

    transport = httpx.MockTransport(handler)
    message = {"event": "incident.opened", "text": "[DOWN] Web (https://example.com)"}
    secret = "top-secret-key"

    send_webhook(
        {"url": "https://hooks.example.com/notify", "secret": secret},
        message,
        transport=transport,
    )
    assert len(captured) == 1
    req = captured[0]
    assert json.loads(req.content.decode("utf-8")) == message
    expected_sig = "sha256=" + hmac.new(secret.encode("utf-8"), req.content, hashlib.sha256).hexdigest()
    assert req.headers["X-Beacon-Signature"] == expected_sig

    # Without secret, header is absent
    send_webhook(
        {"url": "https://hooks.example.com/notify"},
        message,
        transport=transport,
    )
    assert "X-Beacon-Signature" not in captured[1].headers

    # Non-2xx raises HTTPStatusError
    with pytest.raises(httpx.HTTPStatusError):
        send_webhook(
            {"url": "https://hooks.example.com/fail"},
            message,
            transport=transport,
        )
