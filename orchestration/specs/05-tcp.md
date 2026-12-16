Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **TCP check type**. You own ONLY: api/beacon/checks/tcp.py, api/tests/test_check_tcp.py
`@register("tcp")`: target "host:port" (IPv6 "[::1]:443" too). socket.create_connection with timeout=monitor.timeout_s, measure latency_ms, close. Errors -> ok=False with "connection refused" / "timeout after Xs" / "dns failure: ..." / "invalid target". Never raise.
Test against a real listening socket on 127.0.0.1 (ephemeral port), a closed port, and a bad target.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_check_tcp.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
