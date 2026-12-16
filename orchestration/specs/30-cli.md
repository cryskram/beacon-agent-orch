Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md. Obey its hard rules (other agents edit this checkout in parallel).

Your feature: **beaconctl CLI**. You own ONLY: api/scripts/beaconctl.py, api/tests/test_cli.py
argparse + httpx CLI. Global --url (env BEACON_URL, default http://localhost:8000) and --api-key (env BEACON_API_KEY, sent as X-API-Key). Commands: `ls` (table: id, status, name, type, target, uptime 24h if /stats available), `add NAME TYPE TARGET [--interval N] [--keyword K]`, `rm ID`, `pause ID`, `resume ID`, `incidents [--open]`, `status` (overall from /api/status), `export [--format yaml]` (prints /api/config/export), `import FILE [--dry-run] [--prune]`. Plain aligned text output; `--json` flag prints raw JSON. Exit code 1 with a short message on HTTP errors.
Structure as main(argv, client=None) so tests pass a client built on the app: `from fastapi.testclient import TestClient; from beacon.main import app` (TestClient is an httpx.Client; base_url handled by it). Read the backend feature modules for exact shapes. Test each command (capsys).
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_cli.py` passes. Deliverable: files + final report.
Placement: this machine (local), the user named it.
