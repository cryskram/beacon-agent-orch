"""Slack incoming-webhook notifier. config: {"webhook_url": ..., "channel"?, "username"?}."""
import httpx

from . import register_notifier

_EMOJI = {"incident.opened": ":red_circle:", "incident.resolved": ":large_green_circle:"}
DEFAULT_EMOJI = ":information_source:"


def _blocks(message: dict) -> list[dict]:
    emoji = _EMOJI.get(str(message.get("event") or ""), DEFAULT_EMOJI)
    mon = message.get("monitor") or {}
    inc = message.get("incident") or {}
    section = f"*Monitor:* {mon.get('name')}\n*Target:* {mon.get('target')}"
    if inc.get("cause"):
        section += f"\n*Cause:* {inc['cause']}"
    when = f"Started: {inc['started_at']}" if inc.get("started_at") else ""
    if inc.get("resolved_at"):
        when += f" | Resolved: {inc['resolved_at']}"
    return [
        # Slack caps header plain_text at 150 chars.
        {"type": "header", "text": {"type": "plain_text", "text": f"{emoji} {message['text']}"[:150]}},
        {"type": "section", "text": {"type": "mrkdwn", "text": section}},
        {"type": "context", "elements": [{"type": "mrkdwn", "text": when}]},
    ]


@register_notifier("slack")
def send_slack(config: dict, message: dict, transport: httpx.BaseTransport | None = None) -> None:
    """POST the message to the Slack webhook. Raises on any non-2xx response."""
    payload = {"text": message["text"], "blocks": _blocks(message)}
    for key in ("channel", "username"):
        if config.get(key):
            payload[key] = config[key]
    with httpx.Client(transport=transport, timeout=5) as client:
        client.post(config["webhook_url"], json=payload).raise_for_status()
