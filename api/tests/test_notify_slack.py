import json

import httpx
import pytest

from beacon.notify import NOTIFIERS
from beacon.notify.slack import send_slack

WEBHOOK = "https://hooks.slack.com/services/T000/B000/XXX"


def _message(event, cause: str | None = "timeout after 10s",
             started_at: str | None = "2024-05-01T10:00:00+00:00", resolved_at: str | None = None):
    state = "DOWN" if event == "incident.opened" else "RECOVERED"
    return {
        "event": event,
        "monitor": {"id": 1, "name": "api", "type": "http", "target": "https://api.example.com/health"},
        "incident": {"id": 7, "started_at": started_at, "resolved_at": resolved_at, "cause": cause},
        "text": f"[{state}] api (https://api.example.com/health)",
    }


def _capture(status_code=200):
    captured = {}

    def handler(request):
        captured["request"] = request
        return httpx.Response(status_code, json={"ok": True})

    return captured, httpx.MockTransport(handler)


def _send(message, status_code=200, **config):
    captured, transport = _capture(status_code)
    send_slack({"webhook_url": WEBHOOK, **config}, message, transport=transport)
    return captured["request"]


def test_registered():
    assert NOTIFIERS["slack"] is send_slack


def test_opened_payload():
    request = _send(_message("incident.opened"))
    assert str(request.url) == WEBHOOK
    body = json.loads(request.content)
    assert body["text"] == "[DOWN] api (https://api.example.com/health)"
    header, section, context = body["blocks"]
    assert header["type"] == "header" and ":red_circle:" in header["text"]["text"]
    assert section["type"] == "section"
    assert "api" in section["text"]["text"]
    assert "https://api.example.com/health" in section["text"]["text"]
    assert "timeout after 10s" in section["text"]["text"]
    assert context["type"] == "context"
    assert "2024-05-01T10:00:00+00:00" in context["elements"][0]["text"]
    assert "Resolved" not in context["elements"][0]["text"]


def test_resolved_payload():
    request = _send(_message("incident.resolved", resolved_at="2024-05-01T10:05:00+00:00"))
    body = json.loads(request.content)
    header, section, context = body["blocks"]
    assert ":large_green_circle:" in header["text"]["text"]
    assert "2024-05-01T10:00:00+00:00" in context["elements"][0]["text"]
    assert "2024-05-01T10:05:00+00:00" in context["elements"][0]["text"]


def test_test_event_payload():
    request = _send(_message("test", cause=None, started_at=None))
    body = json.loads(request.content)
    header, section, context = body["blocks"]
    assert ":information_source:" in header["text"]["text"]
    assert "Cause" not in section["text"]["text"]
    assert context["elements"][0]["text"] == ""
    assert [b["type"] for b in body["blocks"]] == ["header", "section", "context"]


def test_optional_channel_and_username():
    body = json.loads(_send(_message("incident.opened")).content)
    assert "channel" not in body and "username" not in body
    body = json.loads(_send(_message("incident.opened"), channel="#ops", username="Beacon").content)
    assert body["channel"] == "#ops" and body["username"] == "Beacon"


def test_500_raises():
    with pytest.raises(httpx.HTTPStatusError):
        _send(_message("incident.opened"), status_code=500)
