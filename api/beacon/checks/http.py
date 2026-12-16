import time

import httpx

from . import CheckOutcome, register

_transport = None


@register("http")
def check_http(monitor) -> CheckOutcome:
    config = monitor.config or {}
    started = time.perf_counter()
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=monitor.timeout_s,
            transport=_transport,
        ) as client:
            response = client.request(
                config.get("method", "GET"),
                monitor.target,
                headers=config.get("headers"),
            )
    except httpx.TimeoutException:
        return CheckOutcome(
            ok=False,
            latency_ms=(time.perf_counter() - started) * 1000,
            error=f"timeout after {monitor.timeout_s:.1f}s",
        )
    except httpx.RequestError as exc:
        return CheckOutcome(
            ok=False,
            latency_ms=(time.perf_counter() - started) * 1000,
            error=f"connection error: {exc}",
        )

    latency_ms = (time.perf_counter() - started) * 1000
    expected = config.get("expected_status")
    if expected is None:
        if not 200 <= response.status_code <= 399:
            return CheckOutcome(
                ok=False,
                latency_ms=latency_ms,
                status_code=response.status_code,
                error=f"expected status 200-399 got {response.status_code}",
            )
    elif response.status_code not in expected:
        return CheckOutcome(
            ok=False,
            latency_ms=latency_ms,
            status_code=response.status_code,
            error=f"expected status {expected} got {response.status_code}",
        )

    keyword = config.get("keyword")
    if keyword is not None and keyword not in response.text:
        return CheckOutcome(
            ok=False,
            latency_ms=latency_ms,
            status_code=response.status_code,
            error=f"keyword '{keyword}' not found",
        )

    return CheckOutcome(ok=True, latency_ms=latency_ms, status_code=response.status_code)
