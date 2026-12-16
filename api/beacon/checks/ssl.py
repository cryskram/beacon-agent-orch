import socket
import ssl
import time
from datetime import datetime, timezone

from . import CheckOutcome, register


def _fetch_cert(host: str, port: int, timeout: float) -> dict:
    """Verified TLS handshake; returns the peer certificate dict."""
    context = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock, \
            context.wrap_socket(sock, server_hostname=host) as tls:
        return tls.getpeercert() or {}


@register("ssl")
def check_ssl(monitor) -> CheckOutcome:
    config = monitor.config or {}
    started = time.perf_counter()
    try:
        host, _, port = monitor.target.rpartition(":")
        if not port.isdigit():
            host, port = monitor.target, 443
        cert = _fetch_cert(host, int(port), monitor.timeout_s)
        expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
    except Exception as exc:  # a check never raises
        return CheckOutcome(ok=False, latency_ms=(time.perf_counter() - started) * 1000,
                            error=f"ssl error: {exc}")

    latency_ms = (time.perf_counter() - started) * 1000
    days_left = (expires - datetime.now(timezone.utc)).days
    if days_left < config.get("warn_days", 14):
        return CheckOutcome(ok=False, latency_ms=latency_ms,
                            error=(f"certificate expired {-days_left} days ago" if days_left < 0
                                   else f"certificate expires in {days_left} days") + f" ({expires.date().isoformat()})")
    return CheckOutcome(ok=True, latency_ms=latency_ms)
