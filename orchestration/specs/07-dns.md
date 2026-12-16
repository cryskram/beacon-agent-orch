Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **DNS check type**. You own ONLY: api/beacon/checks/dns.py, api/tests/test_check_dns.py
`@register("dns")` with dnspython: resolve monitor.target for config.record_type (A default; allow A, AAAA, CNAME, MX, TXT, NS), lifetime=monitor.timeout_s, optional config.nameserver. ok if answers exist and (if config.expected set) expected is among the answer strings (normalize trailing dots, case). Error strings: "NXDOMAIN", "no answer for A", "expected 1.2.3.4 not in [..]", "timeout after Xs", "unsupported record type". Never raise.
Test by monkeypatching the resolver (no real network).
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_check_dns.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
