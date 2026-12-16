"""Webhook notifier: POSTs event JSON with optional HMAC-SHA256 signature."""
import hashlib
import hmac
import json

import httpx

from . import register_notifier

_transport: httpx.BaseTransport | None = None


@register_notifier("webhook")
def send_webhook(
    config: dict,
    message: dict,
    *,
    transport: httpx.BaseTransport | None = None,
) -> None:
    body = json.dumps(message).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    secret = config.get("secret")
    if secret:
        sig = hmac.new(str(secret).encode("utf-8"), body, hashlib.sha256).hexdigest()
        headers["X-Beacon-Signature"] = f"sha256={sig}"

    with httpx.Client(timeout=5.0, transport=transport or _transport) as client:
        resp = client.post(config["url"], content=body, headers=headers)
        resp.raise_for_status()
