"""Seed a Beacon instance with demo monitors and an email channel.

Run inside the api container:  python scripts/seed.py [--url http://localhost:8000]
URL defaults to $BEACON_URL, then http://localhost:8000.

Idempotent: existing monitor/channel names are skipped, so running it twice changes nothing.
"""
import argparse
import os
import sys

import httpx  # pyright: ignore[reportMissingImports]

DEFAULT_URL = "http://localhost:8000"

MONITORS = [
    {"name": "Beacon API", "type": "http", "target": "http://api:8000/api/healthz", "interval_s": 30},
    {"name": "Example.com", "type": "http", "target": "https://example.com",
     "config": {"keyword": "Example Domain"}},
    {"name": "Broken endpoint", "type": "http", "target": "http://api:8000/api/does-not-exist",
     "interval_s": 30, "config": {"expected_status": [200]}},
    {"name": "Postgres", "type": "tcp", "target": "db:5432"},
    {"name": "Example DNS", "type": "dns", "target": "example.com"},
    {"name": "Example TLS", "type": "ssl", "target": "example.com"},
    {"name": "Nightly backup", "type": "push", "target": "", "interval_s": 86400},
]

CHANNEL = {"name": "Ops email", "type": "email", "config": {"to": "ops@example.com"}}


def _names(client: httpx.Client, path: str) -> set[str]:
    response = client.get(path)
    response.raise_for_status()
    return {item.get("name") for item in response.json()}


def main(client: httpx.Client) -> dict:
    """Create the missing demo monitors and the Ops email channel. Returns a summary."""
    existing = _names(client, "/api/monitors")
    created, skipped = [], []
    for spec in MONITORS:
        if spec["name"] in existing:
            skipped.append(spec["name"])
            continue
        response = client.post("/api/monitors", json=spec)
        response.raise_for_status()
        created.append(spec["name"])

    channel_state, channel_error = "created", None
    response = client.get("/api/channels")
    if response.status_code == 404:
        channel_state, channel_error = "failed", "GET /api/channels -> 404 (endpoint absent)"
    else:
        response.raise_for_status()
        if CHANNEL["name"] in {item.get("name") for item in response.json()}:
            channel_state = "skipped"
        else:
            response = client.post("/api/channels", json=CHANNEL)
            if response.status_code in (404, 422):
                channel_state = "failed"
                channel_error = f"POST /api/channels -> {response.status_code}"
            else:
                response.raise_for_status()

    summary = {
        "created": created,
        "skipped": skipped,
        "channel": channel_state,
        "channel_error": channel_error,
    }
    print(f"monitors created: {len(created)} {created}")
    print(f"monitors skipped (already present): {len(skipped)} {skipped}")
    print(f"channel {CHANNEL['name']}: {channel_state}" + (f" ({channel_error})" if channel_error else ""))
    return summary


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed Beacon with demo monitors.")
    parser.add_argument("--url", default=os.getenv("BEACON_URL", DEFAULT_URL))
    args = parser.parse_args(argv)

    headers = {}
    api_key = os.getenv("BEACON_API_KEY")
    if api_key:
        headers["X-API-Key"] = api_key

    try:
        with httpx.Client(base_url=args.url.rstrip("/"), headers=headers, timeout=10.0) as client:
            main(client)
    except httpx.RequestError as e:
        print(f"Beacon API unreachable at {args.url}: {e}", file=sys.stderr)
        return 1
    except httpx.HTTPStatusError as e:
        print(f"Beacon API returned {e.response.status_code} for {e.request.method} {e.request.url}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(cli())
