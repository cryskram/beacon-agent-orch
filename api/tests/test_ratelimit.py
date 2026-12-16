"""Tests for the /api token-bucket rate limiter."""
import threading

import pytest

from beacon.features import ratelimit


@pytest.fixture(autouse=True)
def _clean_buckets():
    ratelimit._buckets.clear()
    yield
    ratelimit._buckets.clear()


class FakeClock:
    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t


def test_default_limit_sets_remaining_header(client):
    response = client.get("/api/monitors")

    assert response.status_code == 200
    assert response.headers["X-RateLimit-Remaining"] == "599"


def test_exhaustion_returns_429_with_retry_after(client, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ratelimit, "_now", clock)
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")

    assert client.get("/api/monitors").status_code == 200
    assert client.get("/api/monitors").status_code == 200
    response = client.get("/api/monitors")

    assert response.status_code == 429
    assert response.json() == {"detail": "rate limit exceeded"}
    assert response.headers["Retry-After"] == "30"  # 1 token at 2/min needs 30 s
    assert response.headers["X-RateLimit-Remaining"] == "0"


def test_bucket_refills_over_time(client, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ratelimit, "_now", clock)
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")

    assert client.get("/api/monitors").status_code == 200
    assert client.get("/api/monitors").status_code == 200
    assert client.get("/api/monitors").status_code == 429

    clock.t += 30
    assert client.get("/api/monitors").status_code == 200
    assert client.get("/api/monitors").status_code == 429


def test_zero_disables_and_is_read_per_request(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "1")
    assert client.get("/api/monitors").status_code == 200
    assert client.get("/api/monitors").status_code == 429

    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "0")
    for _ in range(3):
        response = client.get("/api/monitors")
        assert response.status_code == 200
        assert "X-RateLimit-Remaining" not in response.headers


def test_exempt_and_non_api_paths_do_not_consume(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "1")

    for _ in range(3):
        assert client.get("/api/healthz").status_code == 200
        assert client.get("/api/readyz").status_code == 200
        assert client.get("/api/push/nope").status_code == 404  # exempt, not 429
        assert client.get("/").status_code == 404  # not under /api/

    assert client.get("/api/monitors").status_code == 200  # single token still available
    assert client.get("/api/monitors").status_code == 429


def test_forwarded_for_uses_proxy_appended_last_hop(client, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "1")

    assert client.get("/api/monitors", headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 200
    assert client.get("/api/monitors", headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 429
    # a spoofed leading hop does not buy a fresh bucket: the proxy-appended last hop is the key
    assert client.get("/api/monitors", headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.7"}).status_code == 429
    # a different client gets its own bucket
    assert client.get("/api/monitors", headers={"X-Forwarded-For": "198.51.100.9"}).status_code == 200


def test_take_is_thread_safe():
    limit = 10
    results = []
    threads = [threading.Thread(target=lambda: results.append(ratelimit._take("shared", limit)))
               for _ in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(1 for allowed, _ in results if allowed) == limit


def test_idle_buckets_evicted_when_over_cap(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ratelimit, "_now", clock)
    for i in range(ratelimit._MAX_BUCKETS + 50):
        ratelimit._take(f"old-{i}", 600)

    clock.t += ratelimit._IDLE_S + 1
    ratelimit._take("fresh", 600)

    assert "old-0" not in ratelimit._buckets
    assert ratelimit._buckets == {"fresh": ratelimit._buckets["fresh"]}
