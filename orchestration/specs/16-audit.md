Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Audit log.** You own ONLY: api/beacon/features/audit.py, api/tests/test_audit.py
- Own table audit_log(id, ts, method, path, status_code, actor (str, nullable), client_ip, duration_ms).
- `install(app)`: HTTP middleware recording every POST/PUT/PATCH/DELETE under /api/ (excluding /api/push/*) after the response: actor = getattr(request.state, "api_key_name", None). Use its own SessionLocal session; never break the request if logging fails.
- `router`: GET /audit?limit=100&method=&path_prefix= newest first. Plus `@job(every_s=86400)` deleting rows older than int(os.getenv("AUDIT_RETENTION_DAYS","90")) days.
Tests: a POST to some existing endpoint (e.g. POST /api/monitors may not exist yet: add a throwaway route to a fresh FastAPI app in your test, or call your middleware via the real app on /api/healthz with POST expecting 405 still logged), filters, retention job.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_audit.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
