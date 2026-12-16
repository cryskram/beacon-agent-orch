import socket
import time

from . import CheckOutcome, register


def _parse(target: str) -> tuple[str, int]:
    """"host:port" or "[::1]:443" -> (host, port). Raises ValueError on anything else."""
    target = (target or "").strip()
    if target.startswith("["):  # IPv6 literal, brackets required to disambiguate the port
        host, sep, rest = target[1:].partition("]")
        if not sep or not rest.startswith(":"):
            raise ValueError(target)
        port = rest[1:]
    else:
        host, sep, port = target.rpartition(":")
        if not sep or ":" in host:
            raise ValueError(target)
    if not host.strip() or not port.strip().isdigit() or not 0 < int(port) < 65536:
        raise ValueError(target)
    return host.strip(), int(port)


@register("tcp")
def check_tcp(monitor) -> CheckOutcome:
    started = time.perf_counter()

    def fail(error: str) -> CheckOutcome:
        return CheckOutcome(ok=False, latency_ms=(time.perf_counter() - started) * 1000, error=error)

    try:
        host, port = _parse(monitor.target)
    except ValueError:
        return fail("invalid target")

    try:
        with socket.create_connection((host, port), timeout=monitor.timeout_s):
            pass
    except ConnectionRefusedError:
        return fail("connection refused")
    except TimeoutError:  # socket.timeout is an alias
        return fail(f"timeout after {monitor.timeout_s:.1f}s")
    except socket.gaierror as exc:
        return fail(f"dns failure: {exc.strerror or exc}")
    except OSError as exc:
        return fail(f"connection error: {exc}")

    return CheckOutcome(ok=True, latency_ms=(time.perf_counter() - started) * 1000)
