Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **SVG badges** (for READMEs). You own ONLY: api/beacon/features/badges.py, api/tests/test_badges.py
`router`: GET /monitors/{id}/badge.svg?window=24h|7d|30d&label=uptime -> shields-style flat SVG "label | 99.95%" (green >=99, yellow >=95, red below, grey "n/a" when no checks). GET /monitors/{id}/status.svg -> "label | up/down/unknown". media_type image/svg+xml, Cache-Control: max-age=60. Approximate text width (~7px per char). XML-escape the label. 404 for missing monitor. Compute uptime yourself with a COUNT query (do not import other features).
Tests: colors per threshold, n/a, escaping, headers, 404.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_badges.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
