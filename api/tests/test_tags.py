import pytest
from sqlalchemy.exc import IntegrityError

from beacon.features.tags import MonitorTag
from beacon.models import Monitor


def _create(client, name="api"):
    response = client.post(
        "/api/monitors",
        json={"name": name, "type": "http", "target": "https://example.test"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_list_tags_groups_status_counts(client, db):
    up = _create(client, "up")
    down = _create(client, "down")
    unknown = _create(client, "unknown")
    for monitor_id, status in ((up, "up"), (down, "down"), (unknown, "unknown")):
        monitor = db.get(Monitor, monitor_id)
        monitor.status = status
    db.commit()

    assert client.put(f"/api/monitors/{up}/tags", json={"tags": ["prod", "shared"]}).status_code == 200
    assert client.put(f"/api/monitors/{down}/tags", json={"tags": ["prod"]}).status_code == 200
    assert client.put(f"/api/monitors/{unknown}/tags", json={"tags": ["shared"]}).status_code == 200

    response = client.get("/api/tags")

    assert response.status_code == 200
    assert response.json() == [
        {"tag": "prod", "count": 2, "up": 1, "down": 1},
        {"tag": "shared", "count": 2, "up": 1, "down": 0},
    ]


def test_monitors_for_tag_returns_monitor_fields(client):
    first = _create(client, "first")
    second = _create(client, "second")
    client.put(f"/api/monitors/{first}/tags", json={"tags": ["prod"]})
    client.put(f"/api/monitors/{second}/tags", json={"tags": ["prod", "shared"]})

    response = client.get("/api/tags/PROD/monitors")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": first,
            "name": "first",
            "type": "http",
            "target": "https://example.test",
            "status": "unknown",
        },
        {
            "id": second,
            "name": "second",
            "type": "http",
            "target": "https://example.test",
            "status": "unknown",
        },
    ]


def test_get_and_replace_monitor_tags(client):
    monitor_id = _create(client)

    assert client.get(f"/api/monitors/{monitor_id}/tags").json() == {"tags": []}

    response = client.put(
        f"/api/monitors/{monitor_id}/tags",
        json={"tags": [" Prod ", "PROD", "api_gateway", "db-1"]},
    )
    assert response.status_code == 200
    assert response.json() == {"tags": ["api_gateway", "db-1", "prod"]}
    assert client.get(f"/api/monitors/{monitor_id}/tags").json() == response.json()

    assert client.put(
        f"/api/monitors/{monitor_id}/tags", json={"tags": ["new"]}
    ).json() == {"tags": ["new"]}
    assert client.get("/api/tags/new/monitors").json()[0]["id"] == monitor_id
    assert client.get("/api/tags/prod/monitors").json() == []

    assert client.put(
        f"/api/monitors/{monitor_id}/tags", json={"tags": []}
    ).json() == {"tags": []}
    assert client.get(f"/api/monitors/{monitor_id}/tags").json() == {"tags": []}


@pytest.mark.parametrize(
    "tag",
    ["", "-bad", "_bad", "has space", "a/b", "café", "a" * 51],
)
def test_put_rejects_invalid_tags_without_changing_existing_tags(client, tag):
    monitor_id = _create(client)
    client.put(f"/api/monitors/{monitor_id}/tags", json={"tags": ["keep"]})

    response = client.put(f"/api/monitors/{monitor_id}/tags", json={"tags": [tag]})

    assert response.status_code == 422
    assert client.get(f"/api/monitors/{monitor_id}/tags").json() == {"tags": ["keep"]}


def test_missing_monitor_returns_404(client):
    assert client.get("/api/monitors/999/tags").status_code == 404
    assert client.put("/api/monitors/999/tags", json={"tags": ["prod"]}).status_code == 404


def test_delete_monitor_cascades_tags(client, db):
    monitor_id = _create(client)
    client.put(f"/api/monitors/{monitor_id}/tags", json={"tags": ["prod"]})
    assert db.query(MonitorTag).count() == 1

    assert client.delete(f"/api/monitors/{monitor_id}").status_code == 204

    assert db.query(MonitorTag).count() == 0


def test_monitor_tag_pair_is_unique(db):
    monitor = MonitorTag(monitor_id=_create_db_monitor(db, "unique"), tag="prod")
    db.add(monitor)
    db.flush()
    db.add(MonitorTag(monitor_id=monitor.monitor_id, tag="prod"))

    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def _create_db_monitor(db, name):
    monitor = Monitor(name=name, type="http", target="https://example.test")
    db.add(monitor)
    db.flush()
    return monitor.id
