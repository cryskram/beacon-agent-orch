Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Rate limiting.** You own ONLY: api/beacon/features/ratelimit.py, api/tests/test_ratelimit.py
`install(app)`: in-memory token bucket per client key (X-Forwarded-For first hop if present, else request.client.host) for paths under /api/. Capacity and refill from os.getenv("RATE_LIMIT_PER_MIN","600") read at request time; "0" disables. Exempt /api/healthz, /api/readyz, /api/push/*. On exhaustion 429 JSON {"detail":"rate limit exceeded"} with Retry-After seconds. Add X-RateLimit-Remaining to responses. Thread-safe (threading.Lock); bounded memory (drop buckets idle > 10 min when the dict exceeds 10k entries). Comment the single-process limitation as: "# shortcut: per-process memory, use Redis if API is scaled out".
Tests with a small limit via monkeypatch.setenv and a fake clock.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_ratelimit.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
