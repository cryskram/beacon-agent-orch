"""Periodic job registry, run by the worker every tick when due.

    from beacon.jobs import job

    @job(every_s=300)
    def prune(db): ...        # use the given session; the worker commits
"""
import time
from typing import Callable

JOBS: list[dict] = []


def job(every_s: float):
    def deco(fn: Callable):
        JOBS.append({"fn": fn, "every_s": every_s, "last": 0.0})
        return fn
    return deco


def due_jobs(now: float | None = None):
    now = time.monotonic() if now is None else now
    for j in JOBS:
        if now - j["last"] >= j["every_s"]:
            j["last"] = now
            yield j["fn"]
