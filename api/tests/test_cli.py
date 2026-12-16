"""Tests for the beaconctl CLI (api/scripts/beaconctl.py), driven through the FastAPI app."""
import json
import sys
from pathlib import Path

import httpx  # pyright: ignore[reportMissingImports]
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from beacon.db import utcnow  # noqa: E402
from beacon.models import CheckResult, Incident, Monitor  # noqa: E402
from scripts import beaconctl  # noqa: E402


def run(client, capsys, *argv):
    """Run the CLI against the app's TestClient; return (exit code, stdout, stderr)."""
    code = beaconctl.main(list(argv), client=client)
    out, err = capsys.readouterr()
    return code, out, err


def _monitor(client, name="m1", type="http", target="https://example.com"):
    response = client.post("/api/monitors", json={"name": name, "type": type, "target": target})
    assert response.status_code == 201
    return response.json()


def test_ls_table_shows_uptime(client, db, capsys):
    monitor = _monitor(client)
    db.add(CheckResult(monitor_id=monitor["id"], ok=True))
    db.add(CheckResult(monitor_id=monitor["id"], ok=False))
    db.commit()

    code, out, err = run(client, capsys, "ls")

    assert code == 0 and err == ""
    assert "UPTIME 24H" in out
    assert "m1" in out and "https://example.com" in out
    assert "50.00%" in out


def test_ls_json_is_raw_monitors(client, capsys):
    _monitor(client, name="a")
    _monitor(client, name="b")

    code, out, _ = run(client, capsys, "--json", "ls")

    assert code == 0
    assert json.loads(out) == client.get("/api/monitors").json()


def test_uptime_dash_when_stats_missing():
    transport = httpx.MockTransport(lambda request: httpx.Response(404, json={"detail": "nope"}))
    with httpx.Client(base_url="http://testserver", transport=transport) as fake:
        assert beaconctl._uptime_24h(fake, 1) == "-"


def test_add_with_interval_and_keyword(client, capsys):
    code, out, _ = run(client, capsys, "add", "web", "http", "https://example.com",
                       "--interval", "30", "--keyword", "Welcome")

    assert code == 0 and "created monitor" in out
    [monitor] = client.get("/api/monitors").json()
    assert monitor["name"] == "web"
    assert monitor["interval_s"] == 30
    assert monitor["config"] == {"keyword": "Welcome"}


def test_add_json_output(client, capsys):
    code, out, _ = run(client, capsys, "--json", "add", "web", "http", "https://example.com")

    assert code == 0
    assert json.loads(out)["name"] == "web"


def test_http_error_sets_exit_code_and_message(client, capsys):
    code, out, err = run(client, capsys, "add", "bad", "http", "not-a-url")

    assert code == 1
    assert out == ""
    assert "HTTP 422" in err


def test_rm_then_missing_id(client, capsys):
    monitor = _monitor(client)

    code, out, _ = run(client, capsys, "rm", str(monitor["id"]))
    assert code == 0 and f"removed monitor {monitor['id']}" in out
    assert client.get(f"/api/monitors/{monitor['id']}").status_code == 404

    code, _, err = run(client, capsys, "rm", str(monitor["id"]))
    assert code == 1 and "HTTP 404" in err


def test_pause_and_resume(client, capsys):
    monitor = _monitor(client)

    code, out, _ = run(client, capsys, "pause", str(monitor["id"]))
    assert code == 0 and "paused" in out
    assert client.get(f"/api/monitors/{monitor['id']}").json()["enabled"] is False

    code, out, _ = run(client, capsys, "resume", str(monitor["id"]))
    assert code == 0 and "enabled" in out
    assert client.get(f"/api/monitors/{monitor['id']}").json()["enabled"] is True


def test_incidents_and_open_filter(client, db, capsys):
    monitor = _monitor(client)
    db.add(Incident(monitor_id=monitor["id"], cause="still broken"))
    db.add(Incident(monitor_id=monitor["id"], cause="already fixed", resolved_at=utcnow()))
    db.commit()

    code, out, _ = run(client, capsys, "incidents")
    assert code == 0 and "still broken" in out and "already fixed" in out

    code, out, _ = run(client, capsys, "incidents", "--open")
    assert code == 0 and "still broken" in out and "already fixed" not in out

    code, out, _ = run(client, capsys, "--json", "incidents", "--open")
    assert [i["cause"] for i in json.loads(out)] == ["still broken"]


def test_status_overall(client, db, capsys):
    code, out, _ = run(client, capsys, "status")
    assert code == 0 and "overall: operational" in out

    monitor = _monitor(client)
    db.get(Monitor, monitor["id"]).status = "down"
    db.commit()

    code, out, _ = run(client, capsys, "status")
    assert code == 0 and "overall: major_outage" in out


def test_export_yaml_and_json(client, capsys):
    _monitor(client, name="web")

    code, out, _ = run(client, capsys, "export")
    assert code == 0
    assert yaml.safe_load(out)["monitors"][0]["name"] == "web"

    code, out, _ = run(client, capsys, "export", "--format", "json")
    assert code == 0
    assert json.loads(out)["monitors"][0]["name"] == "web"


def test_import_dry_run_apply_and_prune(client, tmp_path, capsys):
    config = tmp_path / "config.yml"
    config.write_text(yaml.dump({"monitors": [
        {"name": "imported", "type": "http", "target": "https://example.com"}
    ]}))

    code, out, _ = run(client, capsys, "import", str(config), "--dry-run")
    assert code == 0
    assert out.startswith("dry run: no changes applied")
    assert "monitors" in out and "imported" not in out
    assert client.get("/api/monitors").json() == []

    code, out, _ = run(client, capsys, "import", str(config))
    assert code == 0
    assert [m["name"] for m in client.get("/api/monitors").json()] == ["imported"]

    config.write_text(yaml.dump({"monitors": []}))
    code, out, _ = run(client, capsys, "--json", "import", str(config), "--prune")
    assert code == 0
    assert json.loads(out)["monitors"]["deleted"] == ["imported"]
    assert client.get("/api/monitors").json() == []


def test_import_missing_file(client, capsys):
    code, out, err = run(client, capsys, "import", "/does/not/exist.yml")

    assert code == 1 and out == ""
    assert "cannot read" in err


def test_api_key_flag_and_env(client, capsys, monkeypatch):
    run(client, capsys, "--api-key", "flag-key", "ls")
    assert client.headers["X-API-Key"] == "flag-key"

    monkeypatch.setenv("BEACON_API_KEY", "env-key")
    run(client, capsys, "ls")
    assert client.headers["X-API-Key"] == "env-key"


def test_url_defaults_to_env(monkeypatch):
    monkeypatch.setenv("BEACON_URL", "http://beacon.example:1234")
    assert beaconctl._parser().parse_args(["ls"]).url == "http://beacon.example:1234"


def test_table_alignment():
    assert beaconctl._table(["ID", "NAME"], [[1, "a"], [22, "longer"]]) == (
        "ID  NAME\n1   a\n22  longer"
    )
