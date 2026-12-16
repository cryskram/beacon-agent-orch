Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **API keys + optional auth.** You own ONLY: api/beacon/features/apikeys.py, api/tests/test_apikeys.py
- Own table api_keys(id, name, prefix (first 8 chars), key_hash (sha256 hex), created_at, last_used_at nullable, revoked bool).
- `router`: GET /api-keys (never returns secrets), POST /api-keys {"name"} -> 201 {"id","name","key"} where key = "bk_" + secrets.token_urlsafe(24) (shown once), DELETE /api-keys/{id} (revoke).
- `install(app)`: an HTTP middleware. When os.getenv("BEACON_REQUIRE_AUTH","false")=="true" (read per request), any POST/PUT/PATCH/DELETE under /api/ requires a valid non-revoked X-API-Key header, else 401 JSON {"detail": "..."}. Exempt: /api/push/*, and POST /api-keys when zero keys exist (bootstrap). GET requests are never blocked. On success set request.state.api_key_name and update last_used_at. Compare hashes with hmac.compare_digest. Use your own SessionLocal session inside the middleware.
Tests: create/list/revoke, secret never listed, auth off by default, auth on: 401 without/with bad/revoked key, 200 with key, push exempt, bootstrap rule (use monkeypatch.setenv).
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_apikeys.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
