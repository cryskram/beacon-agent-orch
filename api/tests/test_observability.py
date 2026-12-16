"""Tests for readiness, request IDs and the JSON access log."""
import json
import logging
import re
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from beacon.features import observability


def test_readyz_ok(client):
    response = client.get("/api/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "db": "ok"}


def test_readyz_503_on_db_failure(client, monkeypatch):
    def broken_session():
        raise RuntimeError("db is down")

    monkeypatch.setattr(observability, "SessionLocal", broken_session)

    response = client.get("/api/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "db": "RuntimeError: db is down"}


def test_request_id_passthrough(client):
    rid = "trace.abc-123_X9"

    response = client.get("/api/healthz", headers={"X-Request-ID": rid})

    assert response.status_code == 200
    assert response.headers["x-request-id"] == rid


def test_request_id_generated_when_absent(client):
    response = client.get("/api/healthz")

    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["x-request-id"])


def test_request_id_invalid_is_replaced(client):
    for bad in ("", "has spaces", "bad;id", "x" * 65):
        response = client.get("/api/healthz", headers={"X-Request-ID": bad})
        generated = response.headers["x-request-id"]
        assert generated != bad
        assert re.fullmatch(r"[0-9a-f]{32}", generated)


def test_request_id_stored_on_request_state():
    app = FastAPI()
    observability.install(app)

    @app.get("/echo")
    def echo(request: Request):
        return {"request_id": request.state.request_id}

    with TestClient(app) as c:
        assert c.get("/echo", headers={"X-Request-ID": "given-1"}).json() == {"request_id": "given-1"}
        generated = c.get("/echo").json()["request_id"]

    assert re.fullmatch(r"[0-9a-f]{32}", generated)


def test_access_log_emits_one_json_line_excluding_probes(client, caplog):
    with caplog.at_level(logging.INFO, logger="beacon.access"):
        client.get("/api/healthz")
        client.get("/api/readyz")
        response = client.get("/api/monitors", headers={"X-Request-ID": "req-42"})
        client.get("/api/no-such-route")

    lines = [record.message for record in caplog.records if record.name == "beacon.access"]
    assert len(lines) == 2

    entry = json.loads(lines[0])
    assert set(entry) == {"ts", "request_id", "method", "path", "status", "duration_ms", "client"}
    assert entry["request_id"] == "req-42" == response.headers["x-request-id"]
    assert entry["method"] == "GET"
    assert entry["path"] == "/api/monitors"
    assert entry["status"] == 200
    assert isinstance(entry["duration_ms"], (int, float)) and entry["duration_ms"] >= 0
    assert entry["client"] == "testclient"
    assert datetime.fromisoformat(entry["ts"]).tzinfo is not None

    missing = json.loads(lines[1])
    assert missing["path"] == "/api/no-such-route"
    assert missing["status"] == 404
