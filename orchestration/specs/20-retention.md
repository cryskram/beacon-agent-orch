Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Data retention.** You own ONLY: api/beacon/features/retention.py, api/tests/test_retention.py
- `@job(every_s=3600)` prune(db): delete check_results older than int(os.getenv("RETENTION_DAYS","30")) days and resolved incidents older than int(os.getenv("INCIDENT_RETENTION_DAYS","365")) days; bulk DELETE statements (not row by row); log counts. Never delete open incidents. Do not commit (worker commits).
- `router`: GET /retention -> {"retention_days","incident_retention_days","check_results","oldest_check_ts"}; POST /retention/run -> runs prune now, commits, returns deleted counts.
Tests: boundaries, open incidents survive, env overrides (monkeypatch.setenv), endpoints.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_retention.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
