"""Tests for the demo seed script (api/scripts/seed.py)."""
import runpy
from pathlib import Path

import pytest  # pyright: ignore[reportMissingImports]

from beacon.main import app

# The seed script is a standalone script, not an importable package: load it by path.
_seed = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "seed.py"))
main, cli = _seed["main"], _seed["cli"]

EXPECTED_NAMES = {
    "Beacon API", "Example.com", "Broken endpoint", "Postgres",
    "Example DNS", "Example TLS", "Nightly backup",
}


def _has_route(path: str, method: str = "post") -> bool:
    """Included routers are nested in this FastAPI version, so check the OpenAPI schema."""
    return method in app.openapi()["paths"].get(path, {})


pytestmark = pytest.mark.skipif(
    not _has_route("/api/monitors"),
    reason="POST /api/monitors is not implemented yet in beacon.features.monitors",
)


def test_seed_creates_monitors_and_channel(client):
    summary = main(client)

    assert set(summary["created"]) == EXPECTED_NAMES
    assert summary["skipped"] == []
    assert summary["channel"] == "created"

    monitors = client.get("/api/monitors").json()
    by_name = {m["name"]: m for m in monitors}
    assert set(by_name) == EXPECTED_NAMES

    assert by_name["Beacon API"]["type"] == "http"
    assert by_name["Beacon API"]["target"] == "http://api:8000/api/healthz"
    assert by_name["Beacon API"]["interval_s"] == 30
    assert by_name["Example.com"]["config"]["keyword"] == "Example Domain"
    assert by_name["Broken endpoint"]["config"]["expected_status"] == [200]
    assert by_name["Broken endpoint"]["interval_s"] == 30
    assert by_name["Postgres"]["type"] == "tcp"
    assert by_name["Postgres"]["target"] == "db:5432"
    assert by_name["Example DNS"]["type"] == "dns"
    assert by_name["Example TLS"]["type"] == "ssl"
    assert by_name["Nightly backup"]["type"] == "push"
    assert by_name["Nightly backup"]["interval_s"] == 86400

    channels = client.get("/api/channels").json()
    assert [c["name"] for c in channels] == ["Ops email"]
    assert channels[0]["type"] == "email"
    assert channels[0]["config"]["to"] == "ops@example.com"


def test_second_run_creates_nothing(client):
    main(client)
    summary = main(client)

    assert summary["created"] == []
    assert set(summary["skipped"]) == EXPECTED_NAMES
    assert summary["channel"] == "skipped"
    assert len(client.get("/api/monitors").json()) == len(EXPECTED_NAMES)
    assert len(client.get("/api/channels").json()) == 1


def test_seed_summary_is_printed(client, capsys):
    main(client)
    out = capsys.readouterr().out
    assert "monitors created: 7" in out
    assert "Ops email" in out


def test_cli_exits_non_zero_when_api_unreachable():
    # 127.0.0.1:1 refuses connections: the script must exit non-zero, not raise.
    assert cli(["--url", "http://127.0.0.1:1"]) == 1
