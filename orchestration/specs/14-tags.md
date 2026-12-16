Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Tags** for grouping monitors. You own ONLY: api/beacon/features/tags.py, api/tests/test_tags.py
Own table monitor_tags(monitor_id FK monitors cascade, tag String(50)) with a unique (monitor_id, tag).
`router`: GET /tags -> [{"tag","count","up","down"}]; GET /tags/{tag}/monitors -> monitors with that tag (id,name,type,target,status); GET /monitors/{id}/tags; PUT /monitors/{id}/tags body {"tags": [...]} replaces the set (normalize: strip, lowercase, regex ^[a-z0-9][a-z0-9_-]{0,49}$ else 422; 404 for missing monitor).
Do NOT edit monitors.py. Test deletion cascade too.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_tags.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
