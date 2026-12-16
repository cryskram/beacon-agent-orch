Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Public status page API.** You own ONLY: api/beacon/features/statuspage.py, api/tests/test_statuspage.py
`router` GET /status (read-only, public): {"overall": "operational"|"degraded"|"major_outage", "updated_at", "monitors": [{"id","name","type","status","uptime_24h","uptime_90d","days": [{"date":"YYYY-MM-DD","uptime_pct": float|null}] x 90 oldest->newest}], "open_incidents": [...], "recent_incidents": [last 10 resolved in 7 days]}.
Only include enabled monitors whose config.get("public", True) is truthy. overall: no down -> operational; some down -> degraded; >= half down -> major_outage. Do the 90-day aggregation with one query per monitor at most (or one overall), filter by time in SQL, bucket in Python by UTC date. Optionally, if module beacon.features.maintenance is importable, add "in_maintenance": bool per monitor (wrap the import in try/except ImportError).
Tests with inserted CheckResult rows across days.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_statuspage.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
