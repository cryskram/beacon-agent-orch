import csv
from datetime import datetime, timedelta, timezone

import pytest

from beacon.models import CheckResult, Incident, Monitor

pytestmark = pytest.mark.usefixtures("client")


def _seed(db):
    m = Monitor(name="web", type="http", target="https://x.example")
    db.add(m)
    db.flush()
    t0 = datetime(2024, 1, 1, tzinfo=timezone.utc)
    rows = [
        CheckResult(monitor_id=m.id, ts=t0, ok=True, latency_ms=12.5, status_code=200, error=None),
        CheckResult(monitor_id=m.id, ts=t0 + timedelta(minutes=1), ok=False, latency_ms=None,
                    status_code=None, error="conn refused, host down"),
        CheckResult(monitor_id=m.id, ts=t0 + timedelta(minutes=2), ok=True, latency_ms=9.0,
                    status_code=200, error=None),
    ]
    db.add_all(rows)
    db.add(Incident(monitor_id=m.id, started_at=t0 + timedelta(minutes=1),
                    resolved_at=t0 + timedelta(minutes=2), cause="conn refused, host down"))
    db.add(Incident(monitor_id=m.id, started_at=t0 + timedelta(minutes=10),
                    resolved_at=None, cause=None, acknowledged=True))
    db.commit()
    return m, t0


def test_results_listing_newest_first(db, client):
    m, _ = _seed(db)
    r = client.get(f"/api/monitors/{m.id}/results")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 3
    assert [row["id"] for row in body] == sorted([row["id"] for row in body], reverse=True)
    assert body[0]["ts"].endswith("+00:00")
    assert set(body[0]) == {"id", "ts", "ok", "latency_ms", "status_code", "error"}


def test_results_listing_limit_and_404(db, client):
    m, _ = _seed(db)
    assert len(client.get(f"/api/monitors/{m.id}/results?limit=2").json()) == 2
    assert client.get("/api/monitors/999/results").status_code == 404
    assert client.get(f"/api/monitors/{m.id}/results?limit=1001").status_code == 422
    assert client.get(f"/api/monitors/{m.id}/results?limit=0").status_code == 422


def test_export_results_csv(db, client):
    m, _ = _seed(db)
    r = client.get("/api/export/results")
    assert r.status_code == 200
    assert "attachment; filename=\"results.csv\"" in r.headers["content-disposition"]
    rows = list(csv.reader(r.text.splitlines()))
    assert rows[0] == ["ts", "monitor_id", "monitor_name", "ok", "latency_ms", "status_code", "error"]
    assert len(rows) == 4
    assert rows[1][2] == "web"
    # comma + space in error must survive as one quoted field (rows[2]: newest-first failed row)
    assert rows[2][6] == "conn refused, host down"


def test_export_results_filters(db, client):
    m, t0 = _seed(db)
    r = client.get("/api/export/results", params={
        "monitor_id": m.id, "format": "json",
        "since": t0.isoformat(), "until": (t0 + timedelta(minutes=1)).isoformat()})
    body = r.json()
    assert len(body) == 2
    assert all(row["monitor_id"] == m.id for row in body)
    assert "conn refused, host down" in body[0]["error"]

    r = client.get("/api/export/results", params={"since": (t0 + timedelta(minutes=2)).isoformat()})
    rows = list(csv.reader(r.text.splitlines()))
    assert len(rows) == 2  # header + one row


def test_export_results_422(db, client):
    _seed(db)
    assert client.get("/api/export/results?format=xml").status_code == 422
    assert client.get("/api/export/results?since=not-a-date").status_code == 422


def test_export_incidents_csv_and_json(db, client):
    m, _ = _seed(db)
    r = client.get("/api/export/incidents")
    assert r.status_code == 200
    assert "attachment; filename=\"incidents.csv\"" in r.headers["content-disposition"]
    rows = list(csv.reader(r.text.splitlines()))
    assert rows[0] == ["id", "monitor_id", "monitor_name", "started_at", "resolved_at",
                       "duration_s", "cause", "acknowledged"]
    assert len(rows) == 3
    assert rows[1][2] == "web" and rows[1][4] == "" and rows[1][7] == "True"  # open, acked
    assert rows[2][5] == "60.0"  # resolved incident duration

    body = client.get("/api/export/incidents?format=json").json()
    assert len(body) == 2
    assert set(body[0]) == {"id", "monitor_id", "monitor_name", "started_at", "resolved_at",
                            "duration_s", "cause", "acknowledged"}
    assert body[0]["acknowledged"] is True  # newest first: open+acked incident
    assert client.get("/api/export/incidents?format=pdf").status_code == 422


def test_export_empty_db(client):
    assert client.get("/api/export/results").text.count("\n") == 1  # header only
    assert client.get("/api/export/results?format=json").json() == []
    assert len(list(csv.reader(client.get("/api/export/incidents").text.splitlines()))) == 1
