import time

import dns.exception
import dns.resolver

from . import CheckOutcome, register

_TYPES = ("A", "AAAA", "CNAME", "MX", "TXT", "NS")


def _norm(value: str) -> str:
    return value.strip().rstrip(".").lower()


@register("dns")
def check_dns(monitor) -> CheckOutcome:
    config = monitor.config or {}
    rdtype = str(config.get("record_type") or "A").strip().upper()
    started = time.perf_counter()

    def fail(error: str) -> CheckOutcome:
        return CheckOutcome(ok=False, latency_ms=(time.perf_counter() - started) * 1000, error=error)

    if rdtype not in _TYPES:
        return fail("unsupported record type")

    try:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = monitor.timeout_s
        nameserver = config.get("nameserver")
        if nameserver:
            resolver.nameservers = [nameserver]
        answer = resolver.resolve(monitor.target, rdtype, lifetime=monitor.timeout_s, search=False)
        texts = [rr.to_text() for rr in answer]
    except dns.resolver.NXDOMAIN:
        return fail("NXDOMAIN")
    except dns.resolver.NoAnswer:
        return fail(f"no answer for {rdtype}")
    except dns.exception.Timeout:
        return fail(f"timeout after {monitor.timeout_s:.1f}s")
    except Exception as exc:
        return fail(f"{type(exc).__name__}: {exc}")

    if not texts:
        return fail(f"no answer for {rdtype}")

    expected = config.get("expected")
    if expected is not None and _norm(str(expected)) not in {_norm(text) for text in texts}:
        return fail(f"expected {expected} not in [{', '.join(texts)}]")

    return CheckOutcome(ok=True, latency_ms=(time.perf_counter() - started) * 1000)
