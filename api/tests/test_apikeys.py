import hashlib

import pytest

from beacon.features.apikeys import APIKey
from beacon.models import Monitor


@pytest.fixture(autouse=True)
def _auth_disabled(monkeypatch):
    monkeypatch.delenv("BEACON_REQUIRE_AUTH", raising=False)


def _create_key(client, name="primary", key=None):
    headers = {"X-API-Key": key} if key else {}
    return client.post("/api/api-keys", json={"name": name}, headers=headers)


def _monitor_payload():
    return {"name": "site", "type": "http", "target": "https://example.com"}


def test_create_list_and_revoke(client, db):
    created = _create_key(client)
    assert created.status_code == 201
    body = created.json()
    assert set(body) == {"id", "name", "key"}
    assert body["name"] == "primary"
    assert body["key"].startswith("bk_")

    listed = client.get("/api/api-keys")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["prefix"] == body["key"][:8]
    assert listed.json()[0]["revoked"] is False

    assert client.delete(f"/api/api-keys/{body['id']}").status_code == 204
    assert client.delete("/api/api-keys/9999").status_code == 404
    db.expire_all()
    assert db.get(APIKey, body["id"]).revoked is True


def test_secret_and_hash_are_never_listed(client):
    key = _create_key(client).json()["key"]
    response = client.get("/api/api-keys")
    assert set(response.json()[0]) == {"id", "name", "prefix", "created_at", "last_used_at", "revoked"}
    assert key not in response.text
    assert hashlib.sha256(key.encode()).hexdigest() not in response.text


def test_auth_is_off_by_default(client):
    response = client.post("/api/monitors", json=_monitor_payload())
    assert response.status_code == 201


def test_auth_rejects_missing_and_bad_keys(client, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    _create_key(client)

    for method in ("POST", "PUT", "PATCH", "DELETE"):
        response = client.request(method, "/api/monitors", json={})
        assert response.status_code == 401
        assert "detail" in response.json()
    assert client.post(
        "/api/monitors", json=_monitor_payload(), headers={"X-API-Key": "bk_wrong"}
    ).status_code == 401


def test_auth_accepts_valid_key_and_updates_last_used(client, db, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    created = _create_key(client).json()
    monitor = Monitor(name="site", type="http", target="https://example.com")
    db.add(monitor)
    db.commit()

    response = client.post(f"/api/monitors/{monitor.id}/pause", headers={"X-API-Key": created["key"]})
    assert response.status_code == 200
    db.expire_all()
    assert db.get(APIKey, created["id"]).last_used_at is not None


def test_auth_rejects_revoked_key(client, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    created = _create_key(client).json()
    headers = {"X-API-Key": created["key"]}
    assert client.delete(f"/api/api-keys/{created['id']}", headers=headers).status_code == 204

    response = client.post("/api/monitors", json=_monitor_payload(), headers=headers)
    assert response.status_code == 401


def test_push_is_exempt(client, db, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    _create_key(client)
    db.add(Monitor(name="cron", type="push", target="push", config={"token": "tok1", "grace_s": 60}))
    db.commit()

    response = client.post("/api/push/tok1")
    assert response.status_code == 200


def test_plain_gets_open_but_sensitive_reads_need_key(client, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    key = _create_key(client).json()["key"]

    assert client.get("/api/monitors").status_code == 200
    for path in ("/api/api-keys", "/api/config/export", "/api/channels", "/api/audit"):
        assert client.get(path).status_code == 401, path
    assert client.get("/api/api-keys", headers={"X-API-Key": key}).status_code == 200


def test_first_key_bootstrap_only(client, monkeypatch):
    monkeypatch.setenv("BEACON_REQUIRE_AUTH", "true")
    first = _create_key(client)
    assert first.status_code == 201

    assert _create_key(client, name="second").status_code == 401
    second = _create_key(client, name="second", key=first.json()["key"])
    assert second.status_code == 201

    assert client.delete(
        f"/api/api-keys/{first.json()['id']}", headers={"X-API-Key": first.json()["key"]}
    ).status_code == 204
    assert client.delete(
        f"/api/api-keys/{second.json()['id']}", headers={"X-API-Key": second.json()["key"]}
    ).status_code == 204
    assert _create_key(client, name="third").status_code == 401
