"""Tests for YAML config import/export."""
import yaml
from fastapi.testclient import TestClient


def test_export_empty(client: TestClient):
    """Export on empty DB returns empty lists."""
    resp = client.get("/api/config/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/x-yaml")
    data = yaml.safe_load(resp.text)
    assert data == {"monitors": [], "channels": []}


def test_round_trip_unchanged(client: TestClient, db):
    """Export then import results in all unchanged."""
    # Create some monitors and channels
    client.post("/api/monitors", json={
        "name": "web", "type": "http", "target": "https://example.com", "interval_s": 60
    })
    client.post("/api/monitors", json={
        "name": "api", "type": "tcp", "target": "api.example.com:443", "interval_s": 30
    })
    client.post("/api/channels", json={
        "name": "alerts", "type": "webhook", "config": {"url": "https://hooks.example.com/abc"}
    })

    # Export
    export_resp = client.get("/api/config/export")
    assert export_resp.status_code == 200
    exported_yaml = export_resp.text

    # Import the same data
    import_resp = client.post(
        "/api/config/import",
        content=exported_yaml,
        headers={"content-type": "application/x-yaml"},
    )
    assert import_resp.status_code == 200
    result = import_resp.json()

    # All should be unchanged (no creates/updates/deletes)
    assert result["monitors"]["created"] == []
    assert result["monitors"]["updated"] == []
    assert result["monitors"]["deleted"] == []
    assert set(result["monitors"]["unchanged"]) == {"api", "web"}

    assert result["channels"]["created"] == []
    assert result["channels"]["updated"] == []
    assert result["channels"]["deleted"] == []
    assert result["channels"]["unchanged"] == ["alerts"]


def test_import_create(client: TestClient):
    """Import creates new monitors and channels."""
    yaml_data = {
        "monitors": [
            {"name": "new-mon", "type": "http", "target": "https://new.com", "interval_s": 60}
        ],
        "channels": [
            {"name": "new-chan", "type": "webhook", "config": {"url": "https://hook.com/x"}}
        ],
    }
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["monitors"]["created"] == ["new-mon"]
    assert result["channels"]["created"] == ["new-chan"]

    # Verify they exist
    monitors = client.get("/api/monitors").json()
    assert any(m["name"] == "new-mon" for m in monitors)
    channels = client.get("/api/channels").json()
    assert any(c["name"] == "new-chan" for c in channels)


def test_import_update(client: TestClient):
    """Import updates changed fields."""
    # Create initial
    client.post("/api/monitors", json={
        "name": "test", "type": "http", "target": "https://old.com", "interval_s": 60
    })

    # Import with changed target and interval
    yaml_data = {
        "monitors": [
            {"name": "test", "type": "http", "target": "https://new.com", "interval_s": 120}
        ],
        "channels": [],
    }
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["monitors"]["updated"] == ["test"]

    # Verify updated
    monitors = client.get("/api/monitors").json()
    test_mon = next(m for m in monitors if m["name"] == "test")
    assert test_mon["target"] == "https://new.com"
    assert test_mon["interval_s"] == 120


def test_import_prune(client: TestClient):
    """Import with prune=true deletes monitors/channels not in the file."""
    # Create multiple
    client.post("/api/monitors", json={
        "name": "keep", "type": "http", "target": "https://keep.com", "interval_s": 60
    })
    client.post("/api/monitors", json={
        "name": "delete-me", "type": "http", "target": "https://delete.com", "interval_s": 60
    })
    client.post("/api/channels", json={
        "name": "keep-chan", "type": "webhook", "config": {"url": "https://keep.com/h"}
    })
    client.post("/api/channels", json={
        "name": "delete-chan", "type": "webhook", "config": {"url": "https://del.com/h"}
    })

    # Import only keepers with prune
    yaml_data = {
        "monitors": [
            {"name": "keep", "type": "http", "target": "https://keep.com", "interval_s": 60}
        ],
        "channels": [
            {"name": "keep-chan", "type": "webhook", "config": {"url": "https://keep.com/h"}}
        ],
    }
    resp = client.post(
        "/api/config/import?prune=true",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["monitors"]["deleted"] == ["delete-me"]
    assert result["channels"]["deleted"] == ["delete-chan"]

    # Verify deleted
    monitors = client.get("/api/monitors").json()
    assert all(m["name"] != "delete-me" for m in monitors)
    channels = client.get("/api/channels").json()
    assert all(c["name"] != "delete-chan" for c in channels)


def test_import_dry_run(client: TestClient):
    """Dry run computes changes without writing."""
    # Create initial
    client.post("/api/monitors", json={
        "name": "existing", "type": "http", "target": "https://old.com", "interval_s": 60
    })

    # Import with changes and prune, but dry_run
    yaml_data = {
        "monitors": [
            {"name": "existing", "type": "http", "target": "https://new.com", "interval_s": 120},
            {"name": "new", "type": "http", "target": "https://new.com", "interval_s": 60},
        ],
        "channels": [],
    }
    resp = client.post(
        "/api/config/import?dry_run=true&prune=true",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 200
    result = resp.json()

    # Should report changes
    assert result["monitors"]["updated"] == ["existing"]
    assert result["monitors"]["created"] == ["new"]
    # No prune deletions reported (none exist outside the import set)

    # Verify nothing changed in DB
    monitors = client.get("/api/monitors").json()
    assert len(monitors) == 1
    assert monitors[0]["name"] == "existing"
    assert monitors[0]["target"] == "https://old.com"
    assert monitors[0]["interval_s"] == 60


def test_import_bad_yaml(client: TestClient):
    """Invalid YAML returns 422."""
    resp = client.post(
        "/api/config/import",
        content="invalid: yaml: [unclosed",
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 422
    assert "invalid YAML" in resp.json()["detail"]


def test_import_bad_schema(client: TestClient):
    """Invalid schema returns 422."""
    # Missing name
    yaml_data = {"monitors": [{"type": "http", "target": "https://x.com"}], "channels": []}
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 422
    assert "non-empty name" in resp.json()["detail"]

    # Invalid type
    yaml_data = {"monitors": [{"name": "x", "type": "invalid", "target": "https://x.com"}], "channels": []}
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 422
    assert "type must be one of" in resp.json()["detail"]

    # Empty target for non-push
    yaml_data = {"monitors": [{"name": "x", "type": "http", "target": ""}], "channels": []}
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 422
    assert "non-empty" in resp.json()["detail"]

    # interval_s too small
    yaml_data = {"monitors": [{"name": "x", "type": "http", "target": "https://x.com", "interval_s": 5}], "channels": []}
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 422
    assert "interval_s must be an integer >= 10" in resp.json()["detail"]


def test_export_includes_push_token(client: TestClient):
    """Export includes push monitor tokens."""
    # Create push monitor (token auto-generated)
    create_resp = client.post("/api/monitors", json={
        "name": "push-mon", "type": "push", "interval_s": 60
    })
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert "token" in created["config"]

    # Export
    export_resp = client.get("/api/config/export")
    data = yaml.safe_load(export_resp.text)
    push_mon = next(m for m in data["monitors"] if m["name"] == "push-mon")
    assert push_mon["type"] == "push"
    assert push_mon["config"]["token"] == created["config"]["token"]


def test_import_updates_push_monitor(client: TestClient):
    """Import can update push monitor fields."""
    # Create push monitor
    create_resp = client.post("/api/monitors", json={
        "name": "push-mon", "type": "push", "interval_s": 60
    })
    created = create_resp.json()
    token = created["config"]["token"]

    # Import with changed interval
    yaml_data = {
        "monitors": [
            {"name": "push-mon", "type": "push", "target": "push", "interval_s": 120, "config": {"token": token, "grace_s": 90}}
        ],
        "channels": [],
    }
    resp = client.post(
        "/api/config/import",
        content=yaml.dump(yaml_data),
        headers={"content-type": "application/x-yaml"},
    )
    assert resp.status_code == 200
    result = resp.json()
    assert result["monitors"]["updated"] == ["push-mon"]

    # Verify updated, token preserved
    monitors = client.get("/api/monitors").json()
    push_mon = next(m for m in monitors if m["name"] == "push-mon")
    assert push_mon["interval_s"] == 120
    assert push_mon["config"]["token"] == token
    assert push_mon["config"]["grace_s"] == 90
