from types import SimpleNamespace

import httpx
import pytest

from beacon.checks import http as http_check


def monitor(**config):
    return SimpleNamespace(
        target="https://example.test/health",
        timeout_s=10.0,
        config=config,
    )


@pytest.fixture
def use_mock_transport(monkeypatch):
    def install(handler):
        monkeypatch.setattr(http_check, "_transport", httpx.MockTransport(handler))

    return install


def test_success(use_mock_transport):
    use_mock_transport(lambda request: httpx.Response(204))

    outcome = http_check.check_http(monitor())

    assert outcome.ok is True
    assert outcome.status_code == 204
    assert outcome.error is None
    assert isinstance(outcome.latency_ms, float)
    assert outcome.latency_ms >= 0


def test_wrong_status(use_mock_transport):
    use_mock_transport(lambda request: httpx.Response(503))

    outcome = http_check.check_http(monitor(expected_status=[200]))

    assert outcome.ok is False
    assert outcome.status_code == 503
    assert outcome.error == "expected status [200] got 503"


def test_keyword_hit(use_mock_transport):
    use_mock_transport(lambda request: httpx.Response(200, text="all systems ready"))

    outcome = http_check.check_http(monitor(keyword="ready"))

    assert outcome.ok is True
    assert outcome.error is None


def test_keyword_miss(use_mock_transport):
    use_mock_transport(lambda request: httpx.Response(200, text="all systems ready"))

    outcome = http_check.check_http(monitor(keyword="foo"))

    assert outcome.ok is False
    assert outcome.status_code == 200
    assert outcome.error == "keyword 'foo' not found"


def test_timeout(use_mock_transport):
    def handler(request):
        raise httpx.ConnectTimeout("slow", request=request)

    use_mock_transport(handler)

    outcome = http_check.check_http(monitor())

    assert outcome.ok is False
    assert outcome.status_code is None
    assert outcome.error == "timeout after 10.0s"
    assert outcome.latency_ms is not None


def test_connection_error(use_mock_transport):
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    use_mock_transport(handler)

    outcome = http_check.check_http(monitor())

    assert outcome.ok is False
    assert outcome.status_code is None
    assert outcome.error == "connection error: refused"
    assert outcome.latency_ms is not None


def test_custom_method_and_headers(use_mock_transport):
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["header"] = request.headers.get("x-beacon")
        return httpx.Response(202)

    use_mock_transport(handler)

    outcome = http_check.check_http(
        monitor(method="POST", headers={"X-Beacon": "yes"}, expected_status=[202])
    )

    assert outcome.ok is True
    assert outcome.status_code == 202
    assert seen == {"method": "POST", "header": "yes"}
