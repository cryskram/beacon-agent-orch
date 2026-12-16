# Beacon: rules for every agent

Beacon is an uptime & incident monitoring service: FastAPI + SQLAlchemy 2 (Postgres in Docker, SQLite in tests),
a check worker (`python -m beacon.worker`), a static vanilla-JS UI served by nginx, Mailpit for email.
Many agents work in THIS SAME CHECKOUT at the same time. Follow these rules exactly.

## Hard rules
1. **Only create/edit the files your task lists as yours.** Never edit another file, even to "fix" it.
   If you think a shared file needs a change, say so in your final report instead.
2. **Never add dependencies.** Available: fastapi, uvicorn, sqlalchemy 2, psycopg, httpx, pyyaml, dnspython,
   pytest, and the Python stdlib. UI: plain HTML/CSS/ES modules, no npm, no CDN.
3. **Never run git commands that change state** (no commit, add, stash, checkout, reset). The coordinator commits.
4. **Never run docker / docker compose.** Test with pytest only.
5. Write tests for your feature in `api/tests/test_<your_feature>.py` and make them pass:
   `cd api && ../.venv/bin/python -m pytest tests/test_<your_feature>.py`
   Tests must not hit the real network (use local sockets / `httpx.MockTransport` / monkeypatch).
6. Keep it small and readable. No speculative options.

## Layout (owned by the coordinator, read-only for you)
- `api/beacon/db.py`: `Base`, `engine`, `SessionLocal`, `get_db` (FastAPI dependency), `utcnow()`, `UTCDateTime` column type.
  Always use `UTCDateTime` for datetime columns and `utcnow()` for "now".
- `api/beacon/models.py`: core tables `Monitor`, `CheckResult`, `Incident`, `NotificationChannel` (read it).
- `api/beacon/main.py`: imports every module in `beacon/features/`, `beacon/checks/`, `beacon/notify/` automatically.
  A module's `router` (an `APIRouter`) is mounted under `/api`. A module's `install(app)` is called (middleware).
  Your own SQLAlchemy models defined in your module get created automatically.
- `api/beacon/checks/__init__.py`: `@register("type")` check functions `(monitor) -> CheckOutcome`.
- `api/beacon/notify/__init__.py`: `@register_notifier("type")` `(config, message) -> None`, `register_suppressor`, `build_message`.
- `api/beacon/jobs.py`: `@job(every_s=N)` periodic `(db) -> None` run by the worker.
- `api/beacon/events.py`: `subscribe(name)` / `emit(name, **payload)`.
- `api/beacon/worker.py`: `record_result(db, monitor, outcome)` persists a result + emits `check.completed`.
- `api/tests/conftest.py`: fixtures `client` (TestClient), `db` (Session). Fresh DB per test.
- `web/app.css`, `web/nav.js`, `web/api.js` (`api(path, opts)` fetch helper + `esc()` HTML escape).

## Event catalog (all handlers receive keyword args; use the given `db`, do NOT commit)
- `check.completed`: `db, monitor, result (CheckResult), previous_status ("up"|"down"|"unknown")`
- `incident.opened`: `db, monitor, incident`
- `incident.resolved`: `db, monitor, incident`

## Monitor types and `Monitor.target` / `Monitor.config`
- `http`: target = URL. config: `method` (GET), `expected_status` (list[int], default 200-399), `keyword` (str, body must contain), `headers` (dict).
- `tcp`: target = `host:port`.
- `dns`: target = hostname. config: `record_type` (A), `expected` (optional str that must be among answers), `nameserver` (optional).
- `ssl`: target = `host` or `host:port`. config: `warn_days` (14). Fails if cert invalid or expires within warn_days.
- `push`: passive heartbeat. config: `token` (str, generated), `grace_s` (int). No check function; down if no push within interval_s + grace_s.

## API conventions
- JSON in/out, Pydantic v2 schemas in your module, `model_config = ConfigDict(from_attributes=True)` for ORM output.
- Plural nouns: `/api/monitors`, `/api/incidents/{id}`. 201 on create, 204 on delete, 404 when missing, 422 for validation.
- Datetimes as ISO-8601 UTC.

## Final report
When done, report: files created, endpoints/hooks added, test command + result, anything you could not do or think a shared file needs.
