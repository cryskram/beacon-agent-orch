Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Check results listing + CSV/JSON export.** You own ONLY: api/beacon/features/export.py, api/tests/test_export.py
`router`:
- GET /monitors/{id}/results?limit=50 (max 1000), newest first: [{"id","ts","ok","latency_ms","status_code","error"}]. 404 for missing monitor.
- GET /export/results?monitor_id=&since=&until=&format=csv|json (csv default): CSV via StreamingResponse with header row ts,monitor_id,monitor_name,ok,latency_ms,status_code,error and Content-Disposition attachment filename. Stream in chunks (yield_per) so large exports don't load everything.
- GET /export/incidents?format=csv|json: id,monitor_id,monitor_name,started_at,resolved_at,duration_s,cause,acknowledged.
Proper CSV quoting (csv module). Tests cover filters, csv parsing, json, 404/422.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_export.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
