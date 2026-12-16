Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Prometheus metrics.** You own ONLY: api/beacon/features/metrics.py, api/tests/test_metrics.py
`router` GET /metrics -> text/plain; version=0.0.4 exposition, hand-written (no prometheus_client). From the DB: beacon_monitor_up{id,name,type} 1/0 (unknown monitors omitted), beacon_monitor_latency_ms{...} of the latest ok check, beacon_monitor_last_check_timestamp_seconds{...}, beacon_open_incidents, beacon_monitors_total. From process memory via `install(app)` middleware: beacon_http_requests_total{method,status} counter and beacon_http_request_duration_seconds_sum/count. Escape label values (backslash, quote, newline). Include # HELP/# TYPE lines.
Tests parse the output for expected samples and label escaping.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_metrics.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
