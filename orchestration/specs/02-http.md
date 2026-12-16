Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **HTTP check type** (with keyword assertion).
You own ONLY: api/beacon/checks/http.py, api/tests/test_check_http.py

Implement `@register("http") def check_http(monitor) -> CheckOutcome` using httpx (sync, follow redirects, timeout=monitor.timeout_s).
Config (see AGENTS.md "Monitor types"): method (default GET), expected_status (list of ints; default: any 200-399), keyword (body must contain it), headers (dict).
Return latency_ms (float, time.perf_counter), status_code, and on failure a short human error: "expected status [200] got 503", "keyword 'foo' not found", "timeout after 10.0s", "connection error: ...". Never raise.
Make the httpx client injectable for tests (e.g. module-level `_transport = None` used when building the Client) and test with httpx.MockTransport: success, wrong status, keyword hit/miss, timeout, connection error, custom method+headers.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_check_http.py` passes. Deliverable: two files + final report.
Placement: this machine (local), the user named it.
