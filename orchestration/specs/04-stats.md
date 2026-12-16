Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Stats API**: uptime % and latency percentiles from check_results.
You own ONLY: api/beacon/features/stats.py, api/tests/test_stats.py

`router = APIRouter(tags=["stats"])`:
- GET /monitors/{id}/stats?window=24h|7d|30d (default 24h): {"window","checks","up_checks","uptime_pct" (2 decimals, null if no checks),"latency_ms":{"avg","p50","p95","p99","min","max"} (over ok checks with latency; nulls if none)}. 404 if monitor missing, 422 for bad window.
- GET /monitors/{id}/history?window=24h&buckets=48: time-bucketed series [{"start","checks","uptime_pct","avg_latency_ms"}] covering the window evenly (empty buckets have checks=0 and nulls). buckets 1..500.
- GET /stats/summary: {"monitors","up","down","unknown","open_incidents","uptime_pct_24h" (across all monitors)}.
Compute percentiles in Python (nearest-rank) but filter the time window in SQL. Must work on SQLite and Postgres (no dialect-specific SQL).
Test with CheckResult rows you insert at controlled timestamps (db fixture).
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_stats.py` passes. Deliverable: two files + final report.
Placement: this machine (local), the user named it.
