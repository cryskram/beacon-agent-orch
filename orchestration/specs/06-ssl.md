Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **SSL certificate check type**. You own ONLY: api/beacon/checks/ssl.py, api/tests/test_check_ssl.py
`@register("ssl")`: target "host" or "host:port" (default 443). Use ssl.create_default_context + socket to fetch the verified peer cert (getpeercert), parse notAfter (ssl.cert_time_to_seconds). ok=False if handshake/verification fails or days_left < config.get("warn_days", 14); error like "certificate expires in 5 days (2027-01-01)" or "ssl error: ...". latency_ms = handshake time. Never raise.
Keep the network part in a small function (e.g. _fetch_cert(host, port, timeout) -> dict) and test by monkeypatching it: valid, expiring soon, expired, handshake error, target parsing.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_check_ssl.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
