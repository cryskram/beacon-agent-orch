Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md and api/beacon/models.py, db.py, worker.py and the registry module you plug into. Obey AGENTS.md hard rules (other agents edit this checkout in parallel).

Your feature: **Email notifier (SMTP; Mailpit in docker).** You own ONLY: api/beacon/notify/email.py, api/tests/test_notify_email.py
`@register_notifier("email")`: build an email.message.EmailMessage: From os.getenv("SMTP_FROM","beacon@localhost"), To config["to"] (comma-separated allowed), Subject message["text"], plain-text body with monitor, target, cause, started/resolved times, plus a simple HTML alternative. Send with smtplib.SMTP(os.getenv("SMTP_HOST","localhost"), int(os.getenv("SMTP_PORT","1025")), timeout=10). If SMTP_USER set, starttls + login with SMTP_PASSWORD. Read env at send time, not import time.
Test with a fake SMTP class monkeypatched onto smtplib.SMTP (capture the message): headers, multiple recipients, html part, auth path.
Done when: `cd api && ../.venv/bin/python -m pytest tests/test_notify_email.py` passes. Deliverable: your files + final report.
Placement: this machine (local), the user named it.
