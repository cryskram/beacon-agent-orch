import ssl
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from beacon.checks import ssl as ssl_check


def monitor(target="example.com:443", **config):
    return SimpleNamespace(target=target, timeout_s=10.0, config=config)


def cert_expiring_in(days: int) -> dict:
    # +1h keeps whole-day offsets from flooring to days-1 once the timestamp is truncated
    expires = datetime.now(timezone.utc) + timedelta(days=days, hours=1)
    return {"notAfter": expires.strftime("%b %d %H:%M:%S %Y GMT")}


@pytest.fixture
def stub_cert(monkeypatch):
    def install(cert):
        calls = []

        def fake(host, port, timeout):
            calls.append((host, port, timeout))
            if isinstance(cert, Exception):
                raise cert
            return cert

        monkeypatch.setattr(ssl_check, "_fetch_cert", fake)
        return calls

    return install


def test_valid(stub_cert):
    stub_cert(cert_expiring_in(90))

    outcome = ssl_check.check_ssl(monitor())

    assert outcome.ok is True
    assert outcome.error is None
    assert isinstance(outcome.latency_ms, float)
    assert outcome.latency_ms >= 0


def test_expiring_soon(stub_cert):
    stub_cert(cert_expiring_in(5))

    outcome = ssl_check.check_ssl(monitor())

    assert outcome.ok is False
    assert outcome.error is not None and outcome.error.startswith("certificate expires in 5 days (")


def test_expired(stub_cert):
    stub_cert(cert_expiring_in(-3))

    outcome = ssl_check.check_ssl(monitor())

    assert outcome.ok is False
    assert outcome.error is not None and outcome.error.startswith("certificate expired 3 days ago (")


def test_warn_days_config(stub_cert):
    stub_cert(cert_expiring_in(5))

    assert ssl_check.check_ssl(monitor(warn_days=1)).ok is True
    assert ssl_check.check_ssl(monitor(warn_days=30)).ok is False


@pytest.mark.parametrize("exc", [
    ssl.SSLCertVerificationError("certificate verify failed: self-signed certificate"),
    OSError("connection refused"),
])
def test_handshake_error(stub_cert, exc):
    stub_cert(exc)

    outcome = ssl_check.check_ssl(monitor())

    assert outcome.ok is False
    assert outcome.error == f"ssl error: {exc}"
    assert outcome.latency_ms is not None


def test_missing_not_after_never_raises(stub_cert):
    stub_cert({})

    outcome = ssl_check.check_ssl(monitor())

    assert outcome.ok is False
    assert outcome.error is not None and outcome.error.startswith("ssl error:")


@pytest.mark.parametrize("target, expected", [
    ("example.com", ("example.com", 443)),
    ("example.com:8443", ("example.com", 8443)),
])
def test_target_parsing(stub_cert, target, expected):
    calls = stub_cert(cert_expiring_in(90))

    assert ssl_check.check_ssl(monitor(target)).ok is True
    assert calls == [(*expected, 10.0)]
