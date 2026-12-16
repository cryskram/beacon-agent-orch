# pyright: reportMissingImports=false
"""Tests for the mutating API audit log."""
from datetime import timedelta

from sqlalchemy import select

from beacon.db import utcnow
from beacon.features.audit import AuditLog, prune


def test_mutating_api_request_is_logged(client, db):
    response = client.post("/api/healthz")

    assert response.status_code == 405
    rows = db.scalars(select(AuditLog)).all()
    assert len(rows) == 1
    assert rows[0].method == "POST"
    assert rows[0].path == "/api/healthz"
    assert rows[0].status_code == 405
    assert rows[0].duration_ms >= 0


def test_logging_failure_does_not_break_request(client, monkeypatch):
    def fail_session():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("beacon.features.audit.SessionLocal", fail_session)

    assert client.post("/api/healthz").status_code == 405


def test_actor_is_copied_from_api_key_state(client, db, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    created = client.post("/api/api-keys", json={"name": "deploy"}).json()
    response = client.post(
        "/api/monitors",
        json={"name": "site", "type": "http", "target": "https://example.com"},
        headers={"X-API-Key": created["key"]},
    )

    assert response.status_code == 201
    row = db.scalar(select(AuditLog).where(AuditLog.path == "/api/monitors"))
    assert row.actor == "deploy"


def test_push_requests_are_excluded(client, db):
    response = client.post("/api/push/not-a-token")

    assert response.status_code == 404
    assert db.scalars(select(AuditLog)).all() == []


def test_audit_filters_and_newest_first(client, db):
    now = utcnow()
    db.add_all([
        AuditLog(ts=now - timedelta(seconds=2), method="POST", path="/api/monitors", status_code=201,
                 actor="deploy", client_ip="127.0.0.1", duration_ms=2.0),
        AuditLog(ts=now - timedelta(seconds=1), method="DELETE", path="/api/monitors/1", status_code=204,
                 actor=None, client_ip="127.0.0.2", duration_ms=3.0),
        AuditLog(ts=now, method="POST", path="/api/channels", status_code=201,
                 actor="ops", client_ip="127.0.0.3", duration_ms=4.0),
    ])
    db.commit()

    response = client.get("/api/audit?path_prefix=/api/monitors&limit=1")

    assert response.status_code == 200
    assert response.json()[0]["path"] == "/api/monitors/1"
    assert client.get("/api/audit?method=post&path_prefix=/api/channels").json()[0]["actor"] == "ops"


def test_audit_retention_uses_env_and_deletes_older_rows(db, monkeypatch):
    monkeypatch.setenv("AUDIT_RETENTION_DAYS", "7")
    now = utcnow()
    db.add_all([
        AuditLog(ts=now - timedelta(days=7), method="POST", path="/api/keep", status_code=200,
                 client_ip="127.0.0.1", duration_ms=1.0),
        AuditLog(ts=now - timedelta(days=7, seconds=1), method="POST", path="/api/delete", status_code=200,
                 client_ip="127.0.0.1", duration_ms=1.0),
    ])
    db.commit()

    deleted = prune(db, now=now)
    db.commit()

    assert deleted == 1
    assert [row.path for row in db.scalars(select(AuditLog)).all()] == ["/api/keep"]
