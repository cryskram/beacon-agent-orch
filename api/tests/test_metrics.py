"""Tests for the Prometheus metrics endpoint (text exposition 0.0.4)."""
import re
from datetime import datetime, timedelta, timezone

from beacon.models import CheckResult, Incident, Monitor

_SAMPLE_RE = re.compile(r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(?P<labels>.*)\})? (?P<value>\S+)$")
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"\\": "\\", '"': '"', "n": "\n"}.get(m.group(1), m.group(1)), value)


def _parse(text: str) -> dict[str, list[tuple[dict, float]]]:
    """Parse the exposition format into {metric: [(labels, value)]}; every sample line must be well formed."""
    samples: dict[str, list[tuple[dict, float]]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _SAMPLE_RE.match(line)
        assert match, f"unparseable sample line: {raw!r}"
        labels = {key: _unescape(value) for key, value in _LABEL_RE.findall(match.group("labels") or "")}
        samples.setdefault(match.group("name"), []).append((labels, float(match.group("value"))))
    return samples


def _value(samples: dict, metric: str, **labels) -> float | None:
    """Value of the sample whose labels match exactly, None when there is no such sample."""
    for sample_labels, value in samples.get(metric, []):
        if sample_labels == labels:
            return value
    return None


def _monitor(db, name: str, status: str = "unknown", type: str = "http", last_checked_at=None) -> Monitor:
    monitor = Monitor(name=name, type=type, target="https://example.test", status=status,
                      last_checked_at=last_checked_at)
    db.add(monitor)
    db.flush()
    return monitor


def _check(db, monitor, ts, ok, latency_ms=None):
    db.add(CheckResult(monitor_id=monitor.id, ts=ts, ok=ok, latency_ms=latency_ms))


def test_metrics_reports_monitor_state_incidents_and_totals(client, db):
    now = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
    up = _monitor(db, "Up", "up", "http", last_checked_at=now)
    down = _monitor(db, "Down", "down", "tcp", last_checked_at=now)
    unknown = _monitor(db, "Unknown", "unknown", "dns")
    _check(db, up, now, True, 12.5)
    db.add(Incident(monitor_id=down.id, started_at=now))
    db.add(Incident(monitor_id=up.id, started_at=now - timedelta(hours=1), resolved_at=now))
    db.commit()

    response = client.get("/api/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "version=0.0.4" in response.headers["content-type"]

    samples = _parse(response.text)
    assert _value(samples, "beacon_monitor_up", id=str(up.id), name="Up", type="http") == 1
    assert _value(samples, "beacon_monitor_up", id=str(down.id), name="Down", type="tcp") == 0
    assert _value(samples, "beacon_monitor_up", id=str(unknown.id), name="Unknown", type="dns") is None
    assert _value(samples, "beacon_monitor_latency_ms", id=str(up.id), name="Up", type="http") == 12.5
    assert _value(samples, "beacon_monitor_latency_ms", id=str(down.id), name="Down", type="tcp") is None
    assert _value(
        samples, "beacon_monitor_last_check_timestamp_seconds", id=str(up.id), name="Up", type="http"
    ) == now.timestamp()
    assert _value(samples, "beacon_monitor_last_check_timestamp_seconds", id=str(unknown.id), name="Unknown",
                  type="dns") is None
    assert _value(samples, "beacon_open_incidents") == 1
    assert _value(samples, "beacon_monitors_total") == 3


def test_metrics_latency_uses_latest_successful_check(client, db):
    now = datetime(2025, 1, 31, 12, tzinfo=timezone.utc)
    monitor = _monitor(db, "Flappy", "up")
    _check(db, monitor, now - timedelta(minutes=30), True, 10)
    _check(db, monitor, now - timedelta(minutes=20), False, 99)
    _check(db, monitor, now - timedelta(minutes=10), True, 30)
    no_latency = _monitor(db, "NoLatency", "up")
    _check(db, no_latency, now, True, None)
    db.commit()

    samples = _parse(client.get("/api/metrics").text)

    assert _value(samples, "beacon_monitor_latency_ms", id=str(monitor.id), name="Flappy", type="http") == 30
    assert _value(samples, "beacon_monitor_latency_ms", id=str(no_latency.id), name="NoLatency", type="http") is None


def test_metrics_escapes_label_values(client, db):
    name = 'Weird "Name" \\ path\nline'
    monitor = _monitor(db, name, "up")
    db.commit()

    response = client.get("/api/metrics")

    assert 'name="Weird \\"Name\\" \\\\ path\\nline"' in response.text
    samples = _parse(response.text)
    assert _value(samples, "beacon_monitor_up", id=str(monitor.id), name=name, type="http") == 1


def test_metrics_counts_http_requests_and_duration(client):
    before = _parse(client.get("/api/metrics").text)
    client.get("/api/healthz")
    client.get("/api/does-not-exist")
    after = _parse(client.get("/api/metrics").text)

    total_before = _value(before, "beacon_http_requests_total", method="GET", status="200") or 0
    total_after = _value(after, "beacon_http_requests_total", method="GET", status="200")
    assert total_after is not None
    assert total_after >= total_before + 1
    # counters live in the process, so compare deltas instead of absolute values
    not_found_before = _value(before, "beacon_http_requests_total", method="GET", status="404") or 0
    not_found_after = _value(after, "beacon_http_requests_total", method="GET", status="404")
    assert not_found_after == not_found_before + 1

    count = _value(after, "beacon_http_request_duration_seconds_count", method="GET", status="200")
    assert count == total_after
    duration = _value(after, "beacon_http_request_duration_seconds_sum", method="GET", status="200")
    assert duration is not None and duration >= 0


def test_metrics_declares_help_and_type_for_every_family(client):
    text = client.get("/api/metrics").text
    types, helps = {}, {}
    for line in text.splitlines():
        if line.startswith("# TYPE "):
            name, kind = line[len("# TYPE "):].split(" ", 1)
            types[name] = kind
        elif line.startswith("# HELP "):
            name, doc = line[len("# HELP "):].split(" ", 1)
            helps[name] = doc

    assert types["beacon_monitor_up"] == "gauge"
    assert types["beacon_http_requests_total"] == "counter"
    assert types["beacon_http_request_duration_seconds"] == "summary"
    assert helps["beacon_monitor_up"]

    for name in _parse(text):
        family = name.removesuffix("_sum").removesuffix("_count")
        assert family in types, f"missing TYPE line for {name}"
        assert family in helps, f"missing HELP line for {name}"
