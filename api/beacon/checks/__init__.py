"""Check-type registry. Each module in this package registers one type:

    from beacon.checks import register, CheckOutcome

    @register("tcp")
    def check_tcp(monitor) -> CheckOutcome: ...

A check is a plain sync function, runs in a worker thread, must honour monitor.timeout_s,
and should return ok=False with `error` rather than raise (the worker also catches).
"""
from dataclasses import dataclass
from typing import Callable


@dataclass
class CheckOutcome:
    ok: bool
    latency_ms: float | None = None
    status_code: int | None = None
    error: str | None = None


CHECKS: dict[str, Callable] = {}


def register(type_name: str):
    def deco(fn):
        CHECKS[type_name] = fn
        return fn
    return deco
