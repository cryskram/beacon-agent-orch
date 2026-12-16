from beacon.models import CheckResult, Incident


def _create(client, **overrides):
    payload = {"name": "m1", "type": "http", "target": "https://example.com"}
    payload.update(overrides)
    return client.post("/api/monitors", json=payload)


def test_create_returns_all_columns(client):
    r = _create(client)
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "m1"
    assert body["type"] == "http"
    assert body["target"] == "https://example.com"
    assert body["interval_s"] == 60
    assert body["timeout_s"] == 10.0
    assert body["enabled"] is True
    assert body["config"] == {}
    assert body["status"] == "unknown"
    assert body["last_checked_at"] is None
    assert body["created_at"] is not None
    assert "id" in body


def test_create_defaults(client):
    r = _create(client, target="http://x.com", interval_s=15, timeout_s=30)
    assert r.status_code == 201
    body = r.json()
    assert body["interval_s"] == 15
    assert body["timeout_s"] == 30.0
    assert body["enabled"] is True


def test_list_ordered_by_id(client):
    _create(client, name="a", target="https://a.com")
    _create(client, name="b", target="https://b.com")
    r = client.get("/api/monitors")
    assert r.status_code == 200
    assert [m["name"] for m in r.json()] == ["a", "b"]


def test_list_filters(client):
    _create(client, name="a", target="https://a.com")
    _create(client, name="b", type="tcp", target="1.2.3.4:80", enabled=False)
    assert [m["name"] for m in client.get("/api/monitors", params={"type": "tcp"}).json()] == ["b"]
    assert [m["name"] for m in client.get("/api/monitors", params={"enabled": "false"}).json()] == ["b"]
    assert len(client.get("/api/monitors", params={"enabled": "true"}).json()) == 1


def test_get_and_404(client):
    mid = _create(client).json()["id"]
    assert client.get(f"/api/monitors/{mid}").status_code == 200
    assert client.get("/api/monitors/9999").status_code == 404


def test_patch_partial(client):
    mid = _create(client).json()["id"]
    r = client.patch(f"/api/monitors/{mid}", json={"name": "renamed", "timeout_s": 20})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "renamed"
    assert body["timeout_s"] == 20.0
    assert body["target"] == "https://example.com"  # untouched


def test_patch_404(client):
    assert client.patch("/api/monitors/9999", json={"name": "x"}).status_code == 404


def test_delete_and_cascade(client, db):
    mid = _create(client).json()["id"]
    db.add(CheckResult(monitor_id=mid, ok=True))
    db.add(Incident(monitor_id=mid, cause="x"))
    db.commit()
    assert client.delete(f"/api/monitors/{mid}").status_code == 204
    assert client.get(f"/api/monitors/{mid}").status_code == 404
    assert db.query(CheckResult).count() == 0
    assert db.query(Incident).count() == 0


def test_delete_404(client):
    assert client.delete("/api/monitors/9999").status_code == 404


def test_pause_resume(client):
    mid = _create(client).json()["id"]
    assert client.post(f"/api/monitors/{mid}/pause").json()["enabled"] is False
    assert client.post(f"/api/monitors/{mid}/resume").json()["enabled"] is True
    assert client.post("/api/monitors/9999/pause").status_code == 404
    assert client.post("/api/monitors/9999/resume").status_code == 404


def test_validation_http_target(client):
    assert _create(client, target="ftp://x.com").status_code == 422


def test_validation_tcp_target(client):
    assert _create(client, type="tcp", target="no-port").status_code == 422
    assert _create(client, type="tcp", target="host:0").status_code == 422
    assert _create(client, type="tcp", target="host:70000").status_code == 422
    assert _create(client, type="tcp", target="1.2.3.4:443").status_code == 201


def test_validation_ssl_target(client):
    assert _create(client, type="ssl", target="").status_code == 422
    assert _create(client, type="ssl", target="example.com").status_code == 201
    assert _create(client, type="ssl", target="example.com:443").status_code == 201


def test_validation_dns_target(client):
    assert _create(client, type="dns", target="").status_code == 422
    assert _create(client, type="dns", target="example.com").status_code == 201


def test_validation_interval_timeout(client):
    assert _create(client, target="https://x.com", interval_s=5).status_code == 422
    assert _create(client, target="https://x.com", timeout_s=0).status_code == 422
    assert _create(client, target="https://x.com", timeout_s=61).status_code == 422


def test_validation_bad_type(client):
    assert _create(client, type="bogus").status_code == 422


def test_patch_target_validation(client):
    mid = _create(client).json()["id"]
    assert client.patch(f"/api/monitors/{mid}", json={"target": "ftp://x.com"}).status_code == 422


def test_push_token_generation(client):
    r = _create(client, type="push", target="")
    assert r.status_code == 201
    body = r.json()
    assert body["target"] == "push"
    assert body["config"]["grace_s"] == 60
    assert len(body["config"]["token"]) > 0


def test_push_keeps_existing_token(client):
    r = _create(client, type="push", config={"token": "abc", "grace_s": 30})
    assert r.status_code == 201
    assert r.json()["config"] == {"token": "abc", "grace_s": 30}
