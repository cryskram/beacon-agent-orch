Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Push / heartbeat monitors** (type "push": cron jobs call Beacon instead of Beacon polling them).
You own ONLY: api/beacon/features/push.py, api/tests/test_push.py
1. `router`: GET and POST /push/{token}?status=up|down&msg=... -> find the enabled Monitor with type "push" and config["token"]==token (filter in Python is fine), call beacon.worker.record_result(db, monitor, CheckOutcome(ok=status!="down", error=msg if down)), commit, return {"ok": true, "monitor_id": id}. 404 for unknown token or paused monitor.
2. `@job(every_s=15)` overdue sweep: for each enabled push monitor, reference = last_checked_at or created_at; if now - reference > interval_s + config.get("grace_s", 60) and monitor.status != "down": record_result(..., CheckOutcome(ok=False, error="no heartbeat for Ns")). Do not commit in the job (worker does).
Tests: push up/down/msg, unknown token 404, paused 404, overdue sweep flips to down once (call the job function directly with the db fixture, then db.commit()), and a later push recovers it.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_push.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
