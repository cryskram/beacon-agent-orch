Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, main.py. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Monitors CRUD API** (the core resource everything else uses).

You own ONLY: api/beacon/features/monitors.py, api/tests/test_monitors.py

Build `router = APIRouter(tags=["monitors"])` with:
- GET /monitors?enabled=&type=  -> list (ordered by id)
- POST /monitors -> 201. Body: name, type (one of http|tcp|dns|ssl|push), target, interval_s (>=10, default 60), timeout_s (>0, <=60, default 10), enabled (default true), config (dict, default {}).
  Validate target per type: http -> must start with http:// or https://; tcp -> host:port with port 1-65535; ssl -> host or host:port; dns -> hostname; push -> target may be empty (store "push").
  For type push, if config has no "token", generate one with secrets.token_urlsafe(16) and set config["grace_s"] default 60.
- GET /monitors/{id}, PATCH /monitors/{id} (partial update, same validation), DELETE /monitors/{id} -> 204 (incidents/results cascade).
- POST /monitors/{id}/pause and /resume -> set enabled.
Response includes all Monitor columns (id, name, type, target, interval_s, timeout_s, enabled, config, status, last_checked_at, created_at).
Use the `get_db` dependency and commit in each mutating endpoint.

Done when: tests cover create/list/get/patch/delete/pause/resume, each validation failure (422) and 404, and push-token generation; and `cd api && ../.venv/bin/python -m pytest tests/test_monitors.py` passes.
Deliverable: the two files + final report per AGENTS.md.
Placement: this machine (local), the user named it.
