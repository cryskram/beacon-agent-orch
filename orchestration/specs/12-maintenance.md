Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Maintenance windows** (silence notifications during planned work).
You own ONLY: api/beacon/features/maintenance.py, api/tests/test_maintenance.py
- Own table maintenance_windows(id, monitor_id FK monitors cascade, NULLABLE = applies to all monitors, starts_at, ends_at (UTCDateTime), reason, created_at).
- `router`: GET /maintenance?active=true, POST /maintenance (ends_at > starts_at else 422; monitor must exist), GET/DELETE /maintenance/{id}.
- Public helper `in_maintenance(db, monitor_id, at=None) -> bool` (window covers 'at' and is global or for that monitor).
- `@register_suppressor` (from beacon.notify) that returns in_maintenance(db, monitor.id).
Tests: CRUD, validation, global vs per-monitor, boundaries, suppressor registered and returns True/False.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_maintenance.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
