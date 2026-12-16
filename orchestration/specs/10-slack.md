Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Slack notifier.** You own ONLY: api/beacon/notify/slack.py, api/tests/test_notify_slack.py
`@register_notifier("slack")`: POST to config["webhook_url"] a Slack incoming-webhook payload: {"text": message["text"], "blocks": [...]} with a header block, a section with monitor name/target/cause, a context with started/resolved time; use ":red_circle:" for incident.opened, ":large_green_circle:" for resolved, ":information_source:" otherwise. Optional config["channel"], config["username"]. httpx timeout 5s, raise on non-2xx. Injectable transport for tests (MockTransport): payload shape for opened/resolved/test, error raised on 500.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_notify_slack.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
