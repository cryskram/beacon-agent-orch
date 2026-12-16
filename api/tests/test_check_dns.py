from types import SimpleNamespace

import dns.rdata
import dns.resolver
import pytest

from beacon.checks import CHECKS
from beacon.checks.dns import check_dns


def monitor(target="example.com", timeout_s=10.0, **config):
    return SimpleNamespace(target=target, timeout_s=timeout_s, config=config)


def rr(rdtype, text):
    return dns.rdata.from_text("IN", rdtype, text)


class FakeResolver:
    def __init__(self, answer=(), error=None):
        self.answer = answer
        self.error = error
        self.lifetime = None
        self.nameservers = []
        self.calls = []

    def resolve(self, qname, rdtype="A", lifetime=None, search=None):
        self.calls.append({
            "qname": qname,
            "rdtype": rdtype,
            "lifetime": lifetime,
            "search": search,
            "nameservers": list(self.nameservers),
            "resolver_lifetime": self.lifetime,
        })
        if self.error:
            raise self.error
        return self.answer


@pytest.fixture
def patch_resolver(monkeypatch):
    def install(answer=(), error=None):
        resolver = FakeResolver(answer, error)
        monkeypatch.setattr(dns.resolver, "Resolver", lambda *args, **kwargs: resolver)
        return resolver

    return install


def test_registered():
    assert CHECKS["dns"] is check_dns


def test_a_record(patch_resolver):
    resolver = patch_resolver([rr("A", "1.2.3.4")])

    out = check_dns(monitor())

    assert out.ok is True
    assert out.error is None
    assert out.latency_ms is not None and out.latency_ms >= 0
    assert resolver.calls[0]["qname"] == "example.com"
    assert resolver.calls[0]["rdtype"] == "A"
    assert resolver.calls[0]["lifetime"] == 10.0
    assert resolver.calls[0]["resolver_lifetime"] == 10.0
    assert resolver.calls[0]["search"] is False
    assert resolver.nameservers == []


def test_expected_among_answers(patch_resolver):
    patch_resolver([rr("A", "9.9.9.9"), rr("A", "1.2.3.4")])

    assert check_dns(monitor(expected="1.2.3.4")).ok is True


@pytest.mark.parametrize("rdtype,text,expected", [
    ("AAAA", "2001:db8::1", "2001:db8::1"),
    ("CNAME", "Example.COM.", "example.com"),
    ("MX", "10 Mail.Example.COM.", "10 mail.example.com"),
    ("TXT", '"v=spf1"', '"v=spf1"'),
    ("NS", "ns1.Example.COM.", "NS1.EXAMPLE.COM"),
])
def test_record_types_normalize_case_and_trailing_dot(patch_resolver, rdtype, text, expected):
    resolver = patch_resolver([rr(rdtype, text)])

    out = check_dns(monitor(record_type=rdtype.lower(), expected=expected))

    assert out.ok is True, out.error
    assert resolver.calls[0]["rdtype"] == rdtype


def test_expected_missing(patch_resolver):
    patch_resolver([rr("A", "9.9.9.9"), rr("A", "8.8.8.8")])

    out = check_dns(monitor(expected="1.2.3.4"))

    assert out.ok is False
    assert out.error == "expected 1.2.3.4 not in [9.9.9.9, 8.8.8.8]"


def test_nxdomain(patch_resolver):
    patch_resolver(error=dns.resolver.NXDOMAIN())

    out = check_dns(monitor())

    assert out.ok is False
    assert out.error == "NXDOMAIN"


def test_no_answer(patch_resolver):
    patch_resolver(error=dns.resolver.NoAnswer())

    out = check_dns(monitor(record_type="MX"))

    assert out.ok is False
    assert out.error == "no answer for MX"


def test_empty_answer(patch_resolver):
    patch_resolver([])

    out = check_dns(monitor())

    assert out.ok is False
    assert out.error == "no answer for A"


def test_timeout(patch_resolver):
    patch_resolver(error=dns.resolver.Timeout())

    out = check_dns(monitor(timeout_s=2.5))

    assert out.ok is False
    assert out.error == "timeout after 2.5s"
    assert out.latency_ms is not None


@pytest.mark.parametrize("record_type", ["SOA", "PTR", "ANY", "HTTPS", "bogus"])
def test_unsupported_record_type(patch_resolver, record_type):
    resolver = patch_resolver()

    out = check_dns(monitor(record_type=record_type))

    assert out.ok is False
    assert out.error == "unsupported record type"
    assert resolver.calls == []


def test_nameserver_is_passed(patch_resolver):
    resolver = patch_resolver([rr("AAAA", "2001:db8::2")])

    out = check_dns(monitor(record_type="AAAA", nameserver="8.8.8.8", timeout_s=3))

    assert out.ok is True
    assert resolver.nameservers == ["8.8.8.8"]
    assert resolver.calls[0]["lifetime"] == 3
    assert resolver.calls[0]["resolver_lifetime"] == 3


def test_missing_config_defaults_to_a(patch_resolver):
    resolver = patch_resolver([rr("A", "1.1.1.1")])
    mon = SimpleNamespace(target="example.com", timeout_s=10.0, config=None)

    assert check_dns(mon).ok is True
    assert resolver.calls[0]["rdtype"] == "A"


def test_unexpected_error_does_not_raise(patch_resolver):
    patch_resolver(error=RuntimeError("socket down"))

    out = check_dns(monitor())

    assert out.ok is False
    assert out.error == "RuntimeError: socket down"
