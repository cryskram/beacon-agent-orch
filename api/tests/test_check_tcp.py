import socket
import time
from types import SimpleNamespace

import pytest

from beacon.checks import CHECKS
from beacon.checks.tcp import _parse, check_tcp


def _monitor(target, timeout_s=2.0):
    return SimpleNamespace(type="tcp", target=target, timeout_s=timeout_s, config={})


def _closed_port():
    """Grab a free port by opening and closing a listener; nothing is listening afterwards."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_registered():
    assert CHECKS["tcp"] is check_tcp


def test_open_port_is_up():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        out = check_tcp(_monitor(f"127.0.0.1:{port}"))
    assert out.ok and out.error is None
    assert out.latency_ms is not None and out.latency_ms >= 0


def test_closed_port_is_refused():
    out = check_tcp(_monitor(f"127.0.0.1:{_closed_port()}"))
    assert not out.ok and out.error == "connection refused"


def test_dns_failure():
    out = check_tcp(_monitor("no-such-host.invalid:80"))
    assert not out.ok and (out.error or "").startswith("dns failure:")


@pytest.mark.parametrize("target", ["", "127.0.0.1", "host:abc", "[::1]", "[::1]443", "::1:80", "host:0", "host:70000"])
def test_invalid_target(target):
    with pytest.raises(ValueError):
        _parse(target)
    out = check_tcp(_monitor(target))
    assert not out.ok and out.error == "invalid target"


def test_ipv6_bracket_target_parses():
    assert _parse("[::1]:443") == ("::1", 443)
    assert _parse(" example.com : 8443 ") == ("example.com", 8443)


def test_timeout_is_reported_not_raised(monkeypatch):
    def slow_connect(*args, timeout=None, **kwargs):
        time.sleep(0.05)
        raise TimeoutError

    monkeypatch.setattr("beacon.checks.tcp.socket.create_connection", slow_connect)
    out = check_tcp(_monitor("127.0.0.1:1", timeout_s=0.01))
    assert not out.ok and out.error == "timeout after 0.0s"


def test_dns_failure_monkeypatched_raises_nothing(monkeypatch):
    def boom(*a, **k):
        raise socket.gaierror(-2, "Name or service not known")
    monkeypatch.setattr("beacon.checks.tcp.socket.create_connection", boom)
    out = check_tcp(_monitor("x:1"))
    assert not out.ok and "Name or service not known" in (out.error or "")
