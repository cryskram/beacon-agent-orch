# Beacon

Uptime & incident monitoring: HTTP / TCP / DNS / SSL / push-heartbeat checks, incident tracking,
notification channels (email, webhook, Slack), a public status page, Prometheus metrics, SVG badges,
a YAML config-as-code import/export, and a small vanilla-JS dashboard.

FastAPI + SQLAlchemy 2 on Postgres (SQLite in tests), a separate check worker, static UI behind nginx —
all of it in `docker compose`. No build step, no npm, no CDN.

## Architecture

```
  browser
    |
    v
  +--------------------+   /api/   +--------------------------+    SQL    +-----------------+
  | web   nginx :8088  +---------->+ api   FastAPI :8000      +----------->+ db  Postgres 17 |
  |  static UI         |           |  routers + middleware    |            |  volume: pgdata |
  |  dashboard, monitor|           |  docs /api/docs          |            +---------^-------+
  |  incidents, status |           +-------------+------------+                      |
  +--------------------+                         | same tables                       |
                                                 v                                   |
                              +--------------------------------------+               |
                              | worker  python -m beacon.worker      +---------------+
                              | every WORKER_TICK_S:                 |
                              |  1. run due checks -----> your targets (http/tcp/dns/ssl)
                              |  2. record_result -> emit check.completed
                              |  3. incidents feature opens / resolves
                              |  4. notifiers --------> Mailpit :8025 (SMTP)
                              |                    \--> webhooks, Slack
                              |  5. due @job()s: push sweep 15s, retention 1h
                              +--------------------------------------+

  push monitors:  your cron job --GET/POST /api/push/{token}--> api
```

Everything is plugin-registered: `beacon/plugins.py` imports every module in `beacon.features`,
`beacon.checks` and `beacon.notify` at startup, mounts each module's `router` under `/api`, calls each
module's `install(app)` (middleware), and registers its checks, notifiers, jobs, and event subscribers.
Checks run in a thread pool (16 workers) and never raise into the loop; one failing subscriber cannot
break the others.

The event bus is in-process, so incident notifications are dispatched by whichever process recorded the
check: the **worker** for active checks, the **api** when a `push` heartbeat arrives (or when its sweep
marks a silent push monitor down).

## Quickstart

```sh
just up       # docker compose up -d --build --wait  (this is also the bare `just` default)
just seed     # demo monitors + an email channel, inside the api container
just e2e      # end-to-end smoke test against the running stack
just logs api worker   # tail service logs
just test     # pytest on SQLite (uses ./.venv, create it with `just venv`)
just down     # stop the stack, keep the data volume
just nuke     # stop the stack and delete the database volume
```

`just venv` builds the local virtualenv (`uv venv .venv` + `api/requirements.txt`) needed by `just test`.

| URL | What |
| --- | --- |
| http://localhost:8088 | Dashboard UI (`WEB_PORT` overrides) |
| http://localhost:8000/api/docs | Swagger UI (`API_PORT` overrides) |
| http://localhost:8000/api/openapi.json | OpenAPI schema |
| http://localhost:8025 | Mailpit — captured emails (`MAIL_PORT` overrides) |

Services: `db` (postgres:17-alpine), `api` (uvicorn, `api/Dockerfile`), `worker` (same image,
`python -m beacon.worker`), `web` (nginx:1.29-alpine, `web/Dockerfile`), `mailpit`.

## Monitor types

A monitor has `name`, `type`, `target`, `interval_s` (min 10, default 60), `timeout_s`
(0 < x <= 60, default 10), `enabled`, and a free-form `config` object.

| type | target format | `config` keys |
| --- | --- | --- |
| `http` | full URL (`http://` or `https://`) | `method` (default `GET`), `expected_status` (list of ints; default "2xx/3xx"), `keyword` (must appear in the body), `headers` (object) |
| `tcp` | `host:port`, IPv6 as `[::1]:443` | — (connect success = up) |
| `dns` | hostname | `record_type` (`A` default; also `AAAA`, `CNAME`, `MX`, `TXT`, `NS`), `expected` (must match one answer), `nameserver` |
| `ssl` | `host` or `host:port` (default 443) | `warn_days` (default `14`) — down if the cert is invalid or expires within that window |
| `push` | label only (optional) | `token` (generated if absent), `grace_s` (default `60`) — passive: down if no heartbeat within `interval_s + grace_s` |

Shared key: `public` (default `true`) — set `false` to hide a monitor from the status page.

Redirects are followed for `http`. Push monitors have no check function; `POST/GET /api/push/{token}`
records the heartbeat, and the worker's sweep job marks silent ones down.

## API overview

All routes are under `/api`. 201 on create, 204 on delete, 404 when missing, 422 on validation errors,
datetimes as ISO-8601 UTC.

### Core & observability
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/healthz` | liveness |
| GET | `/readyz` | readiness — runs `SELECT 1`, 503 with the error if the DB is down |
| GET | `/metrics` | Prometheus text format (`beacon_monitor_up`, `beacon_monitor_latency_ms`, `beacon_monitor_last_check_timestamp_seconds`, `beacon_open_incidents`, `beacon_monitors_total`, `beacon_http_requests_total`, `beacon_http_request_duration_seconds`) |
| — | `/api/docs`, `/api/openapi.json` | Swagger UI and schema (set in `main.py`) |

Every `/api/*` response carries `X-Request-ID` (echoes a valid inbound one) and a JSON access-log line is
written per request.

### Monitors
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/monitors` | filters: `enabled`, `type` |
| POST | `/monitors` | validates `target` per type; generates `config.token` for `push` |
| GET | `/monitors/{id}` | |
| PATCH | `/monitors/{id}` | partial update |
| DELETE | `/monitors/{id}` | cascades to its check results, incidents, tags and maintenance windows |
| POST | `/monitors/{id}/pause` · `/resume` | flips `enabled` |
| GET | `/monitors/{id}/results` | recent check rows, `limit` 1–1000 (default 50) |
| GET | `/monitors/{id}/stats` | `window` = `24h`\|`7d`\|`30d`: checks, up_checks, uptime_pct, latency avg/p50/p95/p99/min/max |
| GET | `/monitors/{id}/history` | `window`, `buckets` 1–500 (default 48) → per-bucket uptime + avg latency |
| GET | `/monitors/{id}/tags` · PUT | PUT replaces the whole tag list (`{"tags": [...]}`) |
| GET | `/monitors/{id}/badge.svg` | Shields-style uptime badge; `window`, `label` |
| GET | `/monitors/{id}/status.svg` | current up/down badge; `label` |
| GET | `/stats/summary` | monitor counts by status, open incidents, 24h uptime |

### Incidents
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/incidents` | filters: `monitor_id`, `open` (bool), `limit` (default 50); includes `duration_s` |
| GET | `/incidents/{id}` | |
| POST | `/incidents/{id}/ack` | marks acknowledged |

An incident opens on the first failed check and resolves on the next success; that transition is what
fires notifications.

### Notification channels
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/channels` | filters: `enabled`, `type` |
| POST | `/channels` | `config` validated per type |
| GET | `/channels/{id}` · PATCH · DELETE | PATCH re-validates the effective type + config |
| POST | `/channels/{id}/test` | sends a sample message, returns `{ok, error}` |
| GET | `/channels/{id}/deliveries` | last 50 send attempts with errors |

### Tags, maintenance, status page
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/tags` | every tag with monitor count and up/down tallies |
| GET | `/tags/{tag}/monitors` | monitors carrying that tag |
| GET | `/maintenance` | filter: `active` (bool) |
| POST | `/maintenance` | `starts_at`, `ends_at`, optional `monitor_id` (null = global), `reason` |
| GET | `/maintenance/{id}` · DELETE | |
| GET | `/status` | public status page feed: overall state, per-monitor 24h/90d uptime + 90 daily bars, open + recent incidents |

### Config, exports, retention, push, API keys
| Method | Path | Notes |
| --- | --- | --- |
| GET | `/config/export` | all monitors + channels as YAML |
| POST | `/config/import` | YAML body; query flags `dry_run`, `prune`; returns created/updated/deleted/unchanged per section |
| GET | `/export/results` | `monitor_id`, `since`, `until`, `format` = `csv`\|`json` |
| GET | `/export/incidents` | `format` = `csv`\|`json` |
| GET | `/retention` | configured day windows + stored row counts |
| POST | `/retention/run` | prune now, returns deleted counts |
| GET/POST | `/push/{token}` | heartbeat; query `status` = `up`\|`down`, `msg` |
| GET | `/api-keys` | |
| POST | `/api-keys` | returns the plaintext key **once** |
| DELETE | `/api-keys/{id}` | revokes (keeps the row) |

## Notifications

Channels are rows in `notification_channels`; the dispatcher sends on `incident.opened` and
`incident.resolved` to every enabled channel, and logs each attempt (success or error) to
`notification_log`, readable via `/channels/{id}/deliveries`.

| type | required `config` | optional |
| --- | --- | --- |
| `email` | `to` (comma-separated, must contain `@`) | SMTP server from env — see table below; sends plain-text + HTML |
| `webhook` | `url` (`http`/`https`) | `secret` → `X-Beacon-Signature: sha256=…` HMAC of the JSON body |
| `slack` | `webhook_url` | `channel`, `username` — Block Kit message with 🟥/🟩 header |

The message payload is built by `beacon.notify.build_message`: `{event, monitor, incident, text}`.

**Maintenance windows suppress notifications only.** Checks still run and incidents still open and
resolve during a window — nothing is silenced in the data, and no channel fires while a global or
monitor-specific window covers the moment.

## Authentication

Off by default. Set `BEACON_REQUIRE_AUTH=true` on the `api` service and every mutating request
(`POST`/`PUT`/`PATCH`/`DELETE`) to `/api/*` needs an `X-API-Key` header, as do reads that expose secrets
(`/api/config/export`, `/api/channels`, `/api/api-keys`, `/api/audit`). Other `GET`s and `/api/push/` stay open.

```sh
curl -X POST localhost:8000/api/api-keys -d '{"name":"ci"}' -H 'Content-Type: application/json'
# -> {"id":1,"name":"ci","key":"bk_...."}   keep this: only the SHA-256 hash is stored
curl -X POST localhost:8000/api/monitors -H "X-API-Key: bk_..." -H 'Content-Type: application/json' \
     -d '{"name":"site","type":"http","target":"https://example.com"}'
```

The first key can always be created while the table is empty (bootstrap). `DELETE /api/api-keys/{id}`
marks the key revoked rather than erasing it, and `last_used_at` is updated on each accepted request.
The UI reads a key from `localStorage["beacon_api_key"]` and sends it on every request.

Requests are also rate limited per client (token bucket, `X-Forwarded-For` aware):
`X-RateLimit-Remaining` on responses, `429` + `Retry-After` when exhausted.

## Environment variables

| Variable | Default | Used by |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./beacon.db` | `api`, `worker` — compose sets `postgresql+psycopg://beacon:beacon@db:5432/beacon`; read at import time |
| `WORKER_TICK_S` | `5` | `worker` — seconds between ticks |
| `SMTP_HOST` | `localhost` | email notifier — compose sets `mailpit` |
| `SMTP_PORT` | `1025` | email notifier |
| `SMTP_USER` | unset | email notifier — when set, STARTTLS + login |
| `SMTP_PASSWORD` | `""` | email notifier |
| `SMTP_FROM` | `beacon@localhost` | email notifier — `From:` header |
| `BEACON_REQUIRE_AUTH` | `false` | apikeys middleware — `true` requires API keys on writes |
| `RATE_LIMIT_PER_MIN` | `600` | ratelimit middleware — `0` disables |
| `RETENTION_DAYS` | `30` | retention job — age of pruned check results |
| `INCIDENT_RETENTION_DAYS` | `365` | retention job — age of pruned **resolved** incidents |
| `API_PORT` / `WEB_PORT` / `MAIL_PORT` | `8000` / `8088` / `8025` | docker-compose host port mappings |
| `BEACON_URL` | `http://localhost:8000` | `beaconctl.py`, `seed.py`, `scripts/e2e.sh` (also `--url`) |
| `BEACON_API_KEY` | unset | `beaconctl.py`, `seed.py` — sent as `X-API-Key` (also `--api-key`) |
| `MAILPIT_URL` | `http://localhost:8025` | `scripts/e2e.sh` |

SMTP and retention values are read at call time, so only `DATABASE_URL` requires a restart to change.

## CLI

`api/scripts/beaconctl.py` talks to a running instance; it needs only `httpx` + `pyyaml`.

```sh
# inside the stack
docker compose exec -T api python scripts/beaconctl.py ls

# or from the host, with the local venv
.venv/bin/python api/scripts/beaconctl.py --url http://localhost:8000 status
```

Global flags: `--url`, `--api-key`, `--json` (raw JSON instead of tables).

| Command | Does |
| --- | --- |
| `ls` | monitors with status, type, target, 24h uptime |
| `add NAME TYPE TARGET [--interval N] [--keyword K]` | create a monitor |
| `rm ID` | delete a monitor |
| `pause ID` / `resume ID` | toggle a monitor |
| `incidents [--open]` | incident table with duration and cause |
| `status` | overall state, monitor counts, open incidents |
| `export [--format yaml\|json]` | monitors + channels |
| `import FILE [--dry-run] [--prune]` | apply YAML config |

`docker compose exec -T api python scripts/seed.py` (`just seed`) is idempotent: it skips any monitor or
channel whose name already exists.

## Project layout

```
justfile                 build/up/down/nuke/logs/test/venv/seed/e2e
docker-compose.yml       db, api, worker, web, mailpit
scripts/e2e.sh           smoke test against the running stack (curl + python3, no jq)
api/
  Dockerfile             python:3.13-slim, uvicorn beacon.main:app
  requirements.txt       fastapi, uvicorn[standard], sqlalchemy>=2, psycopg[binary], httpx, pyyaml, dnspython, pytest
  beacon/
    main.py              create_app(): docs at /api/docs, /api/healthz, mounts every plugin
    db.py                engine, SessionLocal, get_db, Base, utcnow(), UTCDateTime column
    models.py            core tables: Monitor, CheckResult, Incident, NotificationChannel
    plugins.py           imports every module of features/ checks/ notify/
    worker.py            tick loop, record_result(), thread-pool check runner
    jobs.py              @job(every_s=N) registry, run by the worker when due
    events.py            subscribe()/emit() in-process event bus
    checks/              http, tcp, dns, ssl   (push has no check — it is passive)
    notify/              email, webhook, slack + build_message + suppressors
    features/            one module per feature, each with its own router/tables
  scripts/               beaconctl.py, seed.py
  tests/                 pytest, SQLite, per-test fresh DB; no real network
web/
  index.html             dashboard: summary tiles, monitor table, add-monitor form
  monitor.html           monitor detail: stats/history, results, incidents, tags, badges, push URL
  incidents.html         incident list with open/resolved/all + monitor filter, CSV download
  status.html            public status page
  api.js, nav.js, app.css, dashboard.js, monitor.js, incidents.js, status.js
  nginx.conf             static files + /api/ proxy to api:8000
```

Events you can subscribe to (`beacon/events.py`) — handlers take keyword args and must use the given
`db` without committing:

| Event | Payload |
| --- | --- |
| `check.completed` | `db, monitor, result, previous_status` |
| `incident.opened` | `db, monitor, incident` |
| `incident.resolved` | `db, monitor, incident` |

### Add a check type

Drop a module in `api/beacon/checks/` — no registration list to edit.

```python
# beacon/checks/redis.py
import time
from . import CheckOutcome, register

@register("redis")
def check_redis(monitor) -> CheckOutcome:
    started = time.perf_counter()
    # ... connect to monitor.target, honour monitor.timeout_s ...
    return CheckOutcome(ok=True, latency_ms=(time.perf_counter() - started) * 1000)
```

Add the type to `MonitorType` / `validate_target` in `features/monitors.py` and to the
`VALID_MONITOR_TYPES` set in `features/configio.py` so it passes API validation.

### Add a notifier

```python
# beacon/notify/pager.py
from . import register_notifier

@register_notifier("pager")
def send_pager(config: dict, message: dict) -> None:
    ...   # raise on failure — it is logged as a failed delivery
```

Validate its `config` in `validate_channel()` (`features/notifications.py`) and add the type to
`VALID_CHANNEL_TYPES` in `features/configio.py`.

### Add a feature module

```python
# beacon/features/things.py
from fastapi import APIRouter
from ..db import Base, get_db          # declare your own SQLAlchemy models here

router = APIRouter(tags=["things"])     # mounted under /api automatically

@router.get("/things")
def list_things(db=Depends(get_db)): ...

def install(app):                       # optional: middleware / exception handlers
    ...
```

Your module's tables are created at startup (`Base.metadata.create_all`). For periodic work, add
`@job(every_s=N)` — it runs in the worker with a committed session. The worker only needs a restart to
pick up new code; the API does too (`just up` rebuilds the image).

## Tests

`just test` runs pytest with `DATABASE_URL` pointed at a temp SQLite file (`api/tests/conftest.py`), a
fresh schema per test, and `TestClient` for the API. Tests must not hit the real network — use local
sockets, `httpx.MockTransport`, or monkeypatching. `just e2e` is the separate smoke test that requires
`just up` first.
