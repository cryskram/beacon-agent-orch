Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Incidents** (open/resolve on state changes + API).
You own ONLY: api/beacon/features/incidents.py, api/tests/test_incidents.py

1. `@subscribe("check.completed")` handler: if result.ok is False and the monitor has no open incident (resolved_at is null), create Incident(cause=result.error or "check failed"), db.flush(), then emit("incident.opened", db=db, monitor=monitor, incident=inc).
   If result.ok is True and there is an open incident, set resolved_at=utcnow(), flush, emit("incident.resolved", ...). Do not commit (the worker commits).
2. `router = APIRouter(tags=["incidents"])`:
   - GET /incidents?monitor_id=&open=true|false&limit=50 (newest first), each item includes monitor_name and duration_s (to now if open).
   - GET /incidents/{id}; POST /incidents/{id}/ack (acknowledged=true); 404s.
Test via beacon.worker.record_result with CheckOutcome(ok=False/True) on a Monitor you insert with the db fixture: opens once on repeated failures, resolves on recovery, events emitted (subscribe a temporary listener and remove it from beacon.events._subs afterwards), API filters, ack, 404.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_incidents.py` passes. Deliverable: two files + final report.
Placement: this machine (local), the user named it.
