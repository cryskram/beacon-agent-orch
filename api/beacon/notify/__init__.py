"""Notifier registry. Each module in this package registers one channel type:

    from beacon.notify import register_notifier

    @register_notifier("slack")
    def send_slack(config: dict, message: dict) -> None: ...   # raise on failure

`message` is what build_message() returns. Suppressors (e.g. maintenance windows) are
callables (db, monitor) -> bool; if any returns True, no notification is sent.
"""
from typing import Callable

NOTIFIERS: dict[str, Callable[[dict, dict], None]] = {}
SUPPRESSORS: list[Callable] = []


def register_notifier(type_name: str):
    def deco(fn):
        NOTIFIERS[type_name] = fn
        return fn
    return deco


def register_suppressor(fn):
    SUPPRESSORS.append(fn)
    return fn


def build_message(event: str, monitor, incident) -> dict:
    state = "DOWN" if event == "incident.opened" else "RECOVERED"
    return {
        "event": event,
        "monitor": {"id": monitor.id, "name": monitor.name, "type": monitor.type, "target": monitor.target},
        "incident": {
            "id": incident.id,
            "started_at": incident.started_at.isoformat() if incident.started_at else None,
            "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
            "cause": incident.cause,
        },
        "text": f"[{state}] {monitor.name} ({monitor.target})" + (f": {incident.cause}" if incident.cause and state == "DOWN" else ""),
    }
