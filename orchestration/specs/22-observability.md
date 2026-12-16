Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Readiness + request IDs + access log.** You own ONLY: api/beacon/features/observability.py, api/tests/test_observability.py
- `router`: GET /readyz -> 200 {"status":"ready","db":"ok"} after a SELECT 1 via a fresh SessionLocal; 503 {"status":"not_ready","db": "<error>"} on failure.
- `install(app)`: middleware that takes incoming X-Request-ID (if it matches ^[A-Za-z0-9._-]{1,64}$) or generates uuid4 hex, stores request.state.request_id, sets the X-Request-ID response header, and logs one JSON line per request to logger "beacon.access": {"ts","request_id","method","path","status","duration_ms","client"}. Skip logging /api/healthz and /api/readyz.
Tests: readyz ok, readyz 503 (monkeypatch), header passthrough/generation/invalid rejected, log line captured with caplog.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_observability.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
