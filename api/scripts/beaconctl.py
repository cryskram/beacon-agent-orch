#!/usr/bin/env python3
"""beaconctl: command line client for the Beacon API.

    python scripts/beaconctl.py [--url URL] [--api-key KEY] [--json] COMMAND ...

The URL defaults to $BEACON_URL, then http://localhost:8000. The API key
defaults to $BEACON_API_KEY and is sent as X-API-Key.
"""
import argparse
import json
import os
import sys
from pathlib import Path

import httpx  # pyright: ignore[reportMissingImports]
import yaml  # pyright: ignore[reportMissingImports]

DEFAULT_URL = "http://localhost:8000"


class CLIError(Exception):
    """An HTTP or API error: printed as one line, exit code 1."""


def _call(client: httpx.Client, method: str, path: str, **kwargs) -> httpx.Response:
    """Send a request and raise CLIError for any 4xx/5xx response."""
    response = client.request(method, path, **kwargs)
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text.strip()
        raise CLIError(f"HTTP {response.status_code}" + (f": {detail}" if detail else ""))
    return response


def _print_json(data) -> None:
    print(json.dumps(data, indent=2))


def _table(headers: list[str], rows: list[list]) -> str:
    """Aligned plain-text table."""
    rows = [[str(cell) for cell in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in rows:
        widths = [max(w, len(c)) for w, c in zip(widths, row, strict=True)]
    lines = ["  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip()]
    lines += ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip() for row in rows]
    return "\n".join(lines)


def _uptime_24h(client: httpx.Client, monitor_id: int) -> str:
    """24h uptime for one monitor, or '-' when the stats endpoint is unavailable."""
    response = client.get(f"/api/monitors/{monitor_id}/stats")
    if response.status_code != 200:
        return "-"
    pct = response.json().get("uptime_pct")
    return f"{pct:.2f}%" if pct is not None else "-"


def cmd_ls(args, client: httpx.Client) -> int:
    monitors = _call(client, "GET", "/api/monitors").json()
    if args.json:
        _print_json(monitors)
        return 0
    rows = [
        [m["id"], m["status"], m["name"], m["type"], m["target"], _uptime_24h(client, m["id"])]
        for m in monitors
    ]
    print(_table(["ID", "STATUS", "NAME", "TYPE", "TARGET", "UPTIME 24H"], rows))
    return 0


def cmd_add(args, client: httpx.Client) -> int:
    payload = {"name": args.name, "type": args.type, "target": args.target}
    if args.interval is not None:
        payload["interval_s"] = args.interval
    if args.keyword is not None:
        payload["config"] = {"keyword": args.keyword}
    monitor = _call(client, "POST", "/api/monitors", json=payload).json()
    if args.json:
        _print_json(monitor)
    else:
        print(f"created monitor {monitor['id']}: {monitor['name']}")
    return 0


def cmd_rm(args, client: httpx.Client) -> int:
    _call(client, "DELETE", f"/api/monitors/{args.id}")
    if args.json:
        _print_json({"deleted": args.id})
    else:
        print(f"removed monitor {args.id}")
    return 0


def _set_enabled(args, client: httpx.Client, action: str) -> int:
    monitor = _call(client, "POST", f"/api/monitors/{args.id}/{action}").json()
    if args.json:
        _print_json(monitor)
    else:
        state = "enabled" if monitor["enabled"] else "paused"
        print(f"monitor {monitor['id']} ({monitor['name']}): {state}")
    return 0


def cmd_pause(args, client: httpx.Client) -> int:
    return _set_enabled(args, client, "pause")


def cmd_resume(args, client: httpx.Client) -> int:
    return _set_enabled(args, client, "resume")


def cmd_incidents(args, client: httpx.Client) -> int:
    params = {"open": "true"} if args.open else None
    incidents = _call(client, "GET", "/api/incidents", params=params).json()
    if args.json:
        _print_json(incidents)
        return 0
    rows = [
        [
            i["id"],
            i["monitor_name"],
            i["started_at"][:19].replace("T", " "),
            f"{i['duration_s']:.0f}s",
            "yes" if i["acknowledged"] else "-",
            i.get("cause") or "",
        ]
        for i in incidents
    ]
    print(_table(["ID", "MONITOR", "STARTED", "DURATION", "ACK", "CAUSE"], rows))
    return 0


def cmd_status(args, client: httpx.Client) -> int:
    data = _call(client, "GET", "/api/status").json()
    if args.json:
        _print_json(data)
        return 0
    counts: dict[str, int] = {}
    for monitor in data["monitors"]:
        counts[monitor["status"]] = counts.get(monitor["status"], 0) + 1
    summary = ", ".join(f"{counts.get(s, 0)} {s}" for s in ("up", "down", "unknown"))
    print(f"overall: {data['overall']}")
    print(f"monitors: {len(data['monitors'])} ({summary})")
    print(f"open incidents: {len(data['open_incidents'])}")
    return 0


def cmd_export(args, client: httpx.Client) -> int:
    response = _call(client, "GET", "/api/config/export")
    if args.json or args.format == "json":
        _print_json(yaml.safe_load(response.text))
    else:
        print(response.text, end="" if response.text.endswith("\n") else "\n")
    return 0


def cmd_import(args, client: httpx.Client) -> int:
    try:
        content = Path(args.file).read_text()
    except OSError as e:
        print(f"beaconctl: cannot read {args.file}: {e}", file=sys.stderr)
        return 1
    params = {key: "true" for key, flag in (("dry_run", args.dry_run), ("prune", args.prune)) if flag}
    summary = _call(client, "POST", "/api/config/import", params=params, content=content).json()
    if args.json:
        _print_json(summary)
        return 0
    if args.dry_run:
        print("dry run: no changes applied")
    rows = [
        [section, len(state["created"]), len(state["updated"]), len(state["deleted"]), len(state["unchanged"])]
        for section, state in summary.items()
    ]
    print(_table(["SECTION", "CREATED", "UPDATED", "DELETED", "UNCHANGED"], rows))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="beaconctl", description="Command line client for the Beacon API.")
    parser.add_argument("--url", default=os.getenv("BEACON_URL", DEFAULT_URL),
                        help=f"Beacon API base URL (default: $BEACON_URL or {DEFAULT_URL})")
    parser.add_argument("--api-key", default=os.getenv("BEACON_API_KEY"),
                        help="API key, sent as X-API-Key (default: $BEACON_API_KEY)")
    parser.add_argument("--json", action="store_true", help="print raw JSON instead of tables")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("ls", help="list monitors")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("add", help="create a monitor")
    p.add_argument("name")
    p.add_argument("type")
    p.add_argument("target")
    p.add_argument("--interval", type=int, metavar="N", help="check interval in seconds")
    p.add_argument("--keyword", metavar="K", help="require K in the HTTP response body")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("rm", help="delete a monitor")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_rm)

    p = sub.add_parser("pause", help="disable a monitor")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_pause)

    p = sub.add_parser("resume", help="enable a monitor")
    p.add_argument("id", type=int)
    p.set_defaults(func=cmd_resume)

    p = sub.add_parser("incidents", help="list incidents")
    p.add_argument("--open", action="store_true", help="only unresolved incidents")
    p.set_defaults(func=cmd_incidents)

    p = sub.add_parser("status", help="overall status")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("export", help="export monitors and channels")
    p.add_argument("--format", choices=("yaml", "json"), default="yaml")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("import", help="import monitors and channels from a YAML file")
    p.add_argument("file", metavar="FILE")
    p.add_argument("--dry-run", action="store_true", help="validate and show the plan only")
    p.add_argument("--prune", action="store_true", help="delete monitors/channels missing from FILE")
    p.set_defaults(func=cmd_import)

    return parser


def main(argv: list[str] | None = None, client: httpx.Client | None = None) -> int:
    """Run the CLI. Tests pass an httpx.Client (e.g. a TestClient built on the app)."""
    args = _parser().parse_args(argv)
    owned = client is None
    http = client or httpx.Client(base_url=args.url.rstrip("/"), timeout=10.0)
    if args.api_key:
        http.headers["X-API-Key"] = args.api_key
    try:
        return args.func(args, http)
    except CLIError as e:
        print(f"beaconctl: {e}", file=sys.stderr)
        return 1
    except httpx.HTTPError as e:
        print(f"beaconctl: {e}", file=sys.stderr)
        return 1
    finally:
        if owned:
            http.close()


if __name__ == "__main__":
    sys.exit(main())
