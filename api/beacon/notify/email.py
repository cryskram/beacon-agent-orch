"""Email notifier: plain SMTP (Mailpit in docker). Env is read at send time."""
import os
import smtplib
from email.message import EmailMessage
from html import escape

from beacon.notify import register_notifier


def _facts(message: dict) -> tuple[str, list[tuple[str, str]]]:
    monitor = message.get("monitor") or {}
    incident = message.get("incident") or {}
    state = "DOWN" if message.get("event") == "incident.opened" else "RECOVERED"
    rows = [
        ("Monitor", str(monitor.get("name", ""))),
        ("Target", str(monitor.get("target", ""))),
        ("Status", state),
        ("Cause", str(incident.get("cause") or "n/a")),
        ("Started at", str(incident.get("started_at") or "n/a")),
        ("Resolved at", str(incident.get("resolved_at") or "n/a")),
    ]
    return state, rows


@register_notifier("email")
def send_email(config: dict, message: dict) -> None:
    """Send one email to config["to"] (comma-separated). Raises on failure."""
    to = [a.strip() for a in str(config.get("to", "")).split(",") if a.strip()]
    if not to:
        raise ValueError("email notifier requires config['to']")

    state, rows = _facts(message)
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM", "beacon@localhost")
    msg["To"] = ", ".join(to)
    msg["Subject"] = message.get("text") or f"[{state}] {rows[0][1]}"
    msg.set_content("\n".join(f"{k}: {v}" for k, v in rows))
    msg.add_alternative(
        "<html><body><p>" + escape(msg["Subject"]) + "</p><ul>"
        + "".join(f"<li><b>{escape(k)}:</b> {escape(v)}</li>" for k, v in rows)
        + "</ul></body></html>",
        subtype="html",
    )

    with smtplib.SMTP(os.getenv("SMTP_HOST", "localhost"), int(os.getenv("SMTP_PORT", "1025")), timeout=10) as smtp:
        user = os.getenv("SMTP_USER")
        if user:
            smtp.starttls()
            smtp.login(user, os.getenv("SMTP_PASSWORD", ""))
        smtp.send_message(msg)
