"""Tiny in-process event bus. See AGENTS.md for the event catalog."""
import logging
from collections import defaultdict

log = logging.getLogger("beacon.events")
_subs: dict[str, list] = defaultdict(list)


def subscribe(name: str):
    def deco(fn):
        _subs[name].append(fn)
        return fn
    return deco


def emit(name: str, **payload) -> None:
    # One bad subscriber must not break the check loop or other subscribers.
    for fn in list(_subs[name]):
        try:
            fn(**payload)
        except Exception:
            log.exception("subscriber %s failed for %s", getattr(fn, "__name__", fn), name)
