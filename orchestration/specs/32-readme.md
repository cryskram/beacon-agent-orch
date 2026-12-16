Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md. Obey its hard rules (other agents edit this checkout in parallel).

Your feature: **README.md** at the repo root (you own ONLY README.md).
Read the whole codebase first (justfile, docker-compose.yml, api/beacon/**, web/*, api/scripts/*, scripts/e2e.sh). Write an accurate, concise README: what Beacon is, architecture (ASCII diagram: nginx web -> api -> postgres; worker -> targets; worker -> notifiers -> mailpit/webhook/slack), quickstart (`just` / `just up`, URLs: UI :8088, API docs :8000/api/docs, Mailpit :8025; `just seed`, `just e2e`, `just test`, `just down`, `just nuke`), monitor types and their config keys, API overview table (every endpoint that actually exists, grouped), notifications, auth (BEACON_REQUIRE_AUTH + API keys), environment variables table (grep os.getenv across the code), CLI usage, project layout + how to add a new check type/notifier/feature (plugin registries). Only document what exists. Do not invent features.
Deliverable: README.md + final report.
Placement: this machine (local), the user named it.
