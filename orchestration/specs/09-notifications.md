Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Notification channels + dispatcher + webhook notifier.**
You own ONLY: api/beacon/features/notifications.py, api/beacon/notify/webhook.py, api/tests/test_notifications.py
Uses core model NotificationChannel and beacon.notify (NOTIFIERS, SUPPRESSORS, build_message).
1. notify/webhook.py: `@register_notifier("webhook")` POST the message JSON to config["url"] (httpx, timeout 5s, raise_for_status). If config["secret"] set, add header X-Beacon-Signature: "sha256=" + hex HMAC-SHA256(secret, body bytes). Make the transport injectable for tests.
2. features/notifications.py:
   - Own table notification_log(id, channel_id FK cascade, event, ok, error, ts UTCDateTime).
   - `router`: GET/POST /channels, GET/PATCH/DELETE /channels/{id}. type must be a key of NOTIFIERS at request time (slack/email are registered by other modules) else 422; webhook requires config.url http(s), slack requires config.webhook_url, email requires config.to containing "@". POST /channels/{id}/test sends a test message (event "test") and returns {"ok":bool,"error":...}. GET /channels/{id}/deliveries (latest 50).
   - `@subscribe("incident.opened")` and `("incident.resolved")`: if any SUPPRESSORS returns True for (db, monitor) skip; else for each enabled channel call NOTIFIERS[type](config, build_message(event, monitor, incident)), catch exceptions, write a notification_log row either way. Never raise.
Tests: CRUD + validation, dispatch on emit (register a fake notifier type in the test and clean it up), suppressor skips, failure logged, webhook signature verified with MockTransport.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_notifications.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
