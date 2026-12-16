# beacon-agent-orch

**An experiment in multi-agent orchestration:** one coordinator agent, 32 different LLMs, one working product.

## The goal

Can a single "master" agent split a real end-to-end service into features, hand **one feature to each of
32 different models**, run them in parallel without them trampling each other, review what comes back,
and ship something that starts with one command?

- **Coordinator:** Claude Code (Claude Opus 5.5) planned the system, wrote the shared foundation, wrote
  one spec per feature, dispatched workers, reviewed every hand-off, fixed what review caught, and ran
  the final verification.
- **Workers:** every usable model on the [OpenCode Go](https://opencode.ai) plan, each running in its own
  [pi](https://github.com/earendil-works/pi) coding-agent pane.
- **Orchestrator:** [Orca](https://github.com/stablyai/orca) — terminals split into visible 2x2 panes,
  a task per spec, `worker_done` reports waking the coordinator. At most **4 agents at a time**.
- **Product:** **Beacon**, an uptime & incident monitor (described below). The whole stack is
  `docker compose`, driven by one `justfile`:

```sh
just up      # build + start db, api, worker, web, mailpit (waits until healthy)
just seed    # demo monitors + an email channel
just e2e     # 13 live end-to-end checks
```

## How it was orchestrated

1. **Foundation first (coordinator).** DB layer, models, event bus, plugin auto-discovery
   (`beacon/features|checks|notify/*`), worker loop, test fixtures, compose, justfile and
   [`AGENTS.md`](AGENTS.md) — the house rules every worker read first: *you own only these files;
   never edit shared ones; ask instead*.
2. **One spec per feature** — see [`orchestration/specs/`](orchestration/specs). Each names the files the
   model owns, the contract it plugs into, and a "done when" test command.
3. **Waves of up to 4 panes** via [`orchestration/launch_wave.sh`](orchestration/launch_wave.sh) /
   [`add_pane.sh`](orchestration/add_pane.sh): open a pi pane on a model, create the Orca task, bind it.
4. **Review on every hand-off**, full test suite after every wave (2 → 57 → 112 → … → 225 tests).
5. **Final verification from a wiped volume:** `just nuke && just up && just seed && just e2e`.

The [**Who built what**](web/agents.html) page in the UI (`/agents.html`) shows the same map in the app.

### What went wrong (and what the coordinator did)

- **iceman-contributor-free** spent ~80 minutes and 347k output tokens *describing* the tool call it
  needed to make ("I'll call functions.bash. But I can't. This is bad.") and never made one.
  Closed; the Settings UI was reassigned to **kimi-k3.1-pro**, which shipped it.
- **The OpenCode Go 5-hour usage limit** is account-wide: it hit after ~11 tasks and stalled wave 3.
  Orchestration paused overnight; `hy4`'s maintenance task was rerun after the reset.
- **qwen3.7-plus** stalled on a bare `Error: {}`. Panes the coordinator created are "external" to Orca,
  so Orca's `send`/`interrupt` didn't reach it — typing into its pane did.
- **The coordinator itself** skipped spec 16 (audit) in wave 4 and only noticed at the end.
  gpt-5.6-luna built it in a late wave 9.
- **Review fixes** (tests updated to pin the safe behaviour):
  - `apikeys.py` (kimi-k3): with auth on, *reads* of secrets (`/config/export`, `/channels`,
    `/api-keys`, `/audit`) were still open. Now they need a key.
  - `ratelimit.py` (mimo-v2.6-flash): trusted the *first* `X-Forwarded-For` hop, which the client
    controls. Now it uses the hop nginx appends.
  - `ssl.py` (minimax-m4): expired certificates printed "-3 days left". Now "expired 3 days ago".

## Agent leaderboard

Ranked by the coordinator's review. **Tiers** are the signal; order inside a tier is a tiebreak.

**Rubric**
1. *Gate:* delivered its files, its tests pass, and the stack still passes e2e.
2. *Minus:* a defect the coordinator had to fix in review (security issues weigh most).
3. *Minus:* needed a rescue (stall, protocol slip) — or never delivered (**F**).
4. *Tiebreak:* depth of tests for the spec, then tokens / minutes / cost. Specs differ in size,
   so cross-row comparisons are rough.

**Tiers:** **S** clean and outstanding · **A** clean, strong tests or very efficient ·
**B** clean, unremarkable or expensive for the size · **C** shipped, but needed a fix or a rescue ·
**F** did not deliver.

| # | Tier | Model | Spec | Input | Output | Cache read | Est. cost | Min | Tests | Review notes |
|--:|:-:|---|---|--:|--:|--:|--:|--:|--:|---|
| 1 | S | `kimi-k3.1-pro` | 02 HTTP check | 97k | 6k | 1.25M | $0.502 | 2.6 | 7 | Clean first pass; later rescued spec 29 too |
| 2 | S | `deepseek-v4-pro` | 01 Monitors CRUD | 64k | 12k | 494k | $0.077 | 3.1 | 19 | Core API everyone built on; most tests; cheap |
| 3 | S | `claude-haiku-5-5` | 08 Push heartbeats | 0k | 6k | 522k | $0.015 | 1.0 | 6 | Fastest delivery (1 min), smallest diff, no fixes |
| 4 | S | `kimi-k3.1-pro` | 29 Settings UI (rescue) | 144k | 27k | 1.86M | $0.930 | 6.0 | – | XSS-safe by construction, sends API key; not browser-tested |
| 5 | A | `gpt-5.6-luna` | 16 Audit log | 0k | 13k | 3.16M | $0.101 | 6.5 | 6 | Real end-to-end actor test; most tokens of any agent |
| 6 | A | `grok-4.7` | 07 DNS check | 81k | 29k | 1.01M | $0.838 | 5.3 | 13 | Thorough tests; 2nd priciest |
| 7 | A | `subq-savant-1.4-free` | 30 beaconctl CLI | 85k | 22k | 994k | $0.000 | 7.7 | 16 | Free model, 16 tests |
| 8 | A | `auto (router)` | 31 e2e script | 82k | 7k | 801k | $0.011 | 2.1 | – | Passed all 13 live checks first run |
| 9 | A | `qwen3.8-max` | 11 Email notifier | 0k | 4k | 412k | $0.240 | 3.2 | 8 | Mailpit delivery verified live |
| 10 | A | `glm-5.4` | 05 TCP check | 37k | 3k | 351k | $0.159 | 1.7 | 8 | Under 2 min |
| 11 | A | `deepseek-v4.1-flash` | 20 Retention | 42k | 5k | 381k | $0.010 | 1.6 | 5 | 1.6 min for ~$0.01 |
| 12 | B | `step-5` | 14 Tags | 117k | 9k | 878k | $0.230 | 2.6 | 7 | Clean |
| 13 | B | `glm-5.3` | 18 CSV/JSON export | 48k | 12k | 1.09M | $0.401 | 7.0 | 7 | Clean; 7 min |
| 14 | B | `hy4-flash` | 22 Observability | 60k | 6k | 591k | $0.008 | 2.6 | 7 | Clean; hit usage limit once, recovered |
| 15 | B | `longcat-2.5` | 13 Status page API | 97k | 21k | 1.06M | $0.061 | 8.5 | 6 | Clean; slowish (8.5 min) |
| 16 | B | `glm-5.3-flash` | 21 SVG badges | 63k | 10k | 881k | $0.041 | 7.7 | 6 | Clean; 7.7 min for 98 lines |
| 17 | B | `gemini-4-argon` | 09 Channels + webhook | 83k | 14k | 342k | $0.689 | 4.2 | 5 | Clean; pricey for 5 tests |
| 18 | B | `mimo-v2.6-pro` | 10 Slack notifier | 46k | 11k | 295k | $0.030 | 3.7 | 6 | Clean; hit usage limit after finishing |
| 19 | B | `gpt-6-luna` | 04 Uptime stats | 2k | 24k | 2.85M | $0.066 | 5.2 | 7 | Clean; 3M tokens for 151 lines |
| 20 | B | `minimax-m3` | 17 Prometheus metrics | 119k | 27k | 1.56M | $0.162 | 6.8 | 5 | Clean |
| 21 | B | `qwen4-max` | 03 Incidents | 0k | 9k | 400k | $0.202 | 2.4 | 4 | Works, but thinnest tests on a core feature |
| 22 | B | `hy4` | 12 Maintenance windows | 203k | 13k | 1.24M | $0.253 | 6.2 | 8 | 1st run killed by usage limit, rerun clean |
| 23 | B | `minimax-m3.1-flash` | 24 Seed data | 134k | 27k | 1.80M | $0.063 | 9.1 | 4 | Works; ~2M tokens and 9 min for a seed script |
| 24 | B | `muse-spark-1.3` | 25 Dashboard UI | 39k | 5k | 232k | $0.005 | 1.3 | – | XSS-clean; 1.3 min |
| 25 | B | `muse-spark-1.2` | 26 Monitor detail UI | 75k | 15k | 694k | $0.012 | 1.6 | – | XSS-clean; biggest UI file |
| 26 | B | `muse-ember-1.1` | 27 Status page UI | 60k | 7k | 413k | $0.000 | 1.1 | – | XSS-clean |
| 27 | B | `beam` | 28 Incidents UI | 43k | 5k | 486k | $0.000 | 1.5 | – | XSS-clean |
| 28 | C | `qwen3.8-flash` | 32 README | 0k | 23k | 2.23M | $0.068 | 7.1 | – | Good README; first worker_done missing task id |
| 29 | C | `minimax-m4` | 06 SSL check | 51k | 12k | 773k | $0.118 | 2.9 | 7 | Fix: expired certs printed negative days left |
| 30 | C | `qwen3.7-plus` | 19 YAML config io | 0k | 11k | 469k | $0.083 | 12.1 | 10 | Stalled on Error {}; coordinator typed into its pane |
| 31 | C | `mimo-v2.6-flash` | 23 Rate limiting | 50k | 16k | 443k | $0.013 | 10.1 | 8 | Fix: trusted first X-Forwarded-For hop (spoofable) |
| 32 | C | `kimi-k3` | 15 API keys / auth | 128k | 14k | 2.21M | $1.252 | 4.3 | 9 | Fix: secrets readable without key; priciest agent |
| 33 | F | `iceman` | 29 Settings UI | 23k | 347k | 46k | $0.000 | 79.9 | – | Never emitted a tool call; ~80 min, 0 files; closed |
| | | **Total (34 sessions)** | | **2.07M** | **771k** | **32.22M** | **$6.64** | | | |

**Reading the numbers**
- **Est. cost** is pi's estimate at each provider's list price (`totalFromProvider: false` in every
  session log). The real spend was the flat OpenCode Go subscription; free/contributor models show $0.
- **Cache read** dominates the token totals; input and output are the meaningful "work" columns.
- **Min** is wall-clock from the session's first to last event, including waiting on the usage limit.
- **kimi-k3.1-pro** appears twice (two separate tasks). **hy4** sums its stalled run and its rerun.
- **auto** is OpenCode's router; which model actually served it is not recorded.
- Not included: the coordinator's own usage (Claude Code, not pi), and models with no usable endpoint
  (`hy3` not in the plan, `hy4-preview` retired).

**Honest limits of this ranking**
- The review was targeted, not line-by-line for all 32 modules: an XSS sweep of every UI interpolation,
  a closer read of the security-sensitive modules (auth, rate limit, audit, config export), ruff
  (`E,F,B,S`: every worker module is clean), the full test suite (225 passing) and the live e2e run.
- The UI pages have no automated tests; they were checked for XSS and served/loaded, not clicked through.
- The coordinator is a Claude model ranking, among others, a Claude model (`claude-haiku-5-5`, S tier on
  1 minute / $0.015 / zero fixes). Judge that one with the evidence, not the vibe.

## Known risks (left as-is)

- Sync DB calls inside async middleware (API keys, audit) block the event loop under load.
- The rate limiter is per-process memory: it resets on restart and isn't shared across replicas.
- `:8000` is published, so a client hitting it directly (not via nginx) can still spoof `X-Forwarded-For`.
- Until the first API key exists, auth is off and anyone can create that key.
- Behind the proxy, the audit log's `client_ip` is always nginx's address.

---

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
