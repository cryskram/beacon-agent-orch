import re
from datetime import timedelta

from beacon.db import utcnow
from beacon.models import CheckResult, Monitor


def _monitor(db, **kw):
    defaults = {"name": "api", "type": "http", "target": "http://example.com"} | kw
    m = Monitor(**defaults)
    db.add(m)
    db.commit()
    return m


def _seed(db, monitor_id: int, ok: int, failed: int = 0):
    now = utcnow()
    for i in range(ok):
        db.add(CheckResult(monitor_id=monitor_id, ts=now - timedelta(minutes=i), ok=True))
    for i in range(failed):
        db.add(CheckResult(monitor_id=monitor_id, ts=now - timedelta(minutes=i), ok=False))
    db.commit()


def _fill(content: str) -> str:
    # the value rect's fill is the second one (label rect is #555)
    fills = re.findall(r'fill="([^"]+)"', content)
    assert len(fills) >= 2
    return fills[1]


def test_badge_green_yellow_red(client, db):
    m = _monitor(db)
    _seed(db, m.id, 100)
    r = client.get(f"/api/monitors/{m.id}/badge.svg")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/svg+xml"
    assert r.headers["cache-control"] == "max-age=60"
    assert _fill(r.text) == "#4c1"
    assert "100.00%" in r.text

    # yellow: 97% (97 ok, 3 failed) — second monitor keeps counts exact
    m2 = _monitor(db, name="api2")
    _seed(db, m2.id, 97, failed=3)
    assert _fill(client.get(f"/api/monitors/{m2.id}/badge.svg").text) == "#dfb317"

    # red: 90%
    m3 = _monitor(db, name="api3")
    _seed(db, m3.id, 90, failed=10)
    assert _fill(client.get(f"/api/monitors/{m3.id}/badge.svg").text) == "#e05d44"


def test_badge_na_when_no_checks(client, db):
    m = _monitor(db)
    r = client.get(f"/api/monitors/{m.id}/badge.svg")
    assert r.status_code == 200
    assert "n/a" in r.text
    assert _fill(r.text) == "#9f9f9f"


def test_badge_escapes_label(client, db):
    m = _monitor(db)
    r = client.get(f"/api/monitors/{m.id}/badge.svg", params={"label": 'a<b>&"c"'})
    assert r.status_code == 200
    assert "a&lt;b&gt;&amp;&quot;c&quot;" in r.text
    assert "a<b>" not in r.text


def test_badge_window_filter(client, db):
    m = _monitor(db)
    db.add(CheckResult(monitor_id=m.id, ts=utcnow() - timedelta(days=2), ok=False))
    db.add(CheckResult(monitor_id=m.id, ts=utcnow(), ok=True))
    db.commit()
    assert "100.00%" in client.get(f"/api/monitors/{m.id}/badge.svg", params={"window": "24h"}).text
    assert "50.00%" in client.get(f"/api/monitors/{m.id}/badge.svg", params={"window": "7d"}).text
    assert client.get(f"/api/monitors/{m.id}/badge.svg", params={"window": "1h"}).status_code == 422


def test_status_badge(client, db):
    m = _monitor(db)
    r = client.get(f"/api/monitors/{m.id}/status.svg")
    assert "unknown" in r.text
    assert _fill(r.text) == "#9f9f9f"

    mon = db.get(Monitor, m.id)
    mon.status = "up"
    db.commit()
    r = client.get(f"/api/monitors/{m.id}/status.svg")
    assert "up" in r.text
    assert _fill(r.text) == "#4c1"

    mon.status = "down"
    db.commit()
    r = client.get(f"/api/monitors/{m.id}/status.svg")
    assert "down" in r.text
    assert _fill(r.text) == "#e05d44"


def test_404(client, db):
    assert client.get("/api/monitors/99999/badge.svg").status_code == 404
    assert client.get("/api/monitors/99999/status.svg").status_code == 404
