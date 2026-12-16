"""Config as code: YAML import/export for monitors and notification channels."""
import secrets

import yaml
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Monitor, NotificationChannel

router = APIRouter(tags=["configio"])

VALID_MONITOR_TYPES = {"http", "tcp", "dns", "ssl", "push"}
VALID_CHANNEL_TYPES = {"webhook", "slack", "email"}


def _validate_monitor(item: dict) -> None:
    """Validate a single monitor entry from YAML."""
    if not isinstance(item, dict):
        raise ValueError("monitor must be an object")

    type_ = item.get("type")
    if type_ not in VALID_MONITOR_TYPES:
        raise ValueError(f"monitor type must be one of {sorted(VALID_MONITOR_TYPES)}, got {type_}")

    target = item.get("target", "")
    if type_ != "push" and not str(target).strip():
        raise ValueError("monitor target must be non-empty (except push)")

    interval_s = item.get("interval_s", 60)
    if not isinstance(interval_s, int) or interval_s < 10:
        raise ValueError("monitor interval_s must be an integer >= 10")


def _finalize_push(monitor: Monitor) -> None:
    """Generate push token and grace_s if needed."""
    if monitor.type == "push":
        config = dict(monitor.config or {})
        if not config.get("token"):
            config["token"] = secrets.token_urlsafe(16)
        config.setdefault("grace_s", 60)
        monitor.config = config


def _monitor_to_dict(m: Monitor) -> dict:
    """Convert a Monitor ORM object to a dict for YAML export."""
    return {
        "name": m.name,
        "type": m.type,
        "target": m.target,
        "interval_s": m.interval_s,
        "timeout_s": m.timeout_s,
        "enabled": m.enabled,
        "config": m.config or {},
    }


def _channel_to_dict(c: NotificationChannel) -> dict:
    """Convert a NotificationChannel ORM object to a dict for YAML export."""
    return {
        "name": c.name,
        "type": c.type,
        "config": c.config or {},
        "enabled": c.enabled,
    }


@router.get("/config/export")
def export_config(db: Session = Depends(get_db)):
    """Export all monitors and channels as YAML."""
    monitors = db.scalars(select(Monitor).order_by(Monitor.name)).all()
    channels = db.scalars(
        select(NotificationChannel).order_by(NotificationChannel.name)
    ).all()

    data = {
        "monitors": [_monitor_to_dict(m) for m in monitors],
        "channels": [_channel_to_dict(c) for c in channels],
    }

    yaml_content = yaml.dump(data, default_flow_style=False, sort_keys=False)
    return Response(content=yaml_content, media_type="application/x-yaml")


@router.post("/config/import")
async def import_config(
    request: Request,
    dry_run: bool = False,
    prune: bool = False,
    db: Session = Depends(get_db),
):
    """Import monitors and channels from YAML body."""
    # Read and parse YAML
    body = await request.body()
    try:
        data = yaml.safe_load(body)
    except yaml.YAMLError as e:
        raise HTTPException(status_code=422, detail=f"invalid YAML: {e}") from e

    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="YAML root must be an object")

    monitors_data = data.get("monitors", [])
    channels_data = data.get("channels", [])

    if not isinstance(monitors_data, list):
        raise HTTPException(status_code=422, detail="monitors must be a list")
    if not isinstance(channels_data, list):
        raise HTTPException(status_code=422, detail="channels must be a list")

    # Validate monitors
    for i, m in enumerate(monitors_data):
        try:
            _validate_monitor(m)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"monitor[{i}]: {e}") from e

    # Fetch existing
    existing_monitors = {
        m.name: m for m in db.scalars(select(Monitor).order_by(Monitor.name)).all()
    }
    existing_channels = {
        c.name: c for c in db.scalars(select(NotificationChannel).order_by(NotificationChannel.name)).all()
    }

    # Process monitors
    monitor_created = []
    monitor_updated = []
    monitor_unchanged = []

    for m_data in monitors_data:
        name = m_data.get("name")
        if not name or not isinstance(name, str):
            raise HTTPException(status_code=422, detail="each monitor must have a non-empty name")

        if name in existing_monitors:
            # Update existing
            m = existing_monitors[name]
            changed = False
            for field in ["type", "target", "interval_s", "timeout_s", "enabled", "config"]:
                if field in m_data:
                    old_val = getattr(m, field)
                    new_val = m_data[field]
                    if old_val != new_val:
                        changed = True
                        if not dry_run:
                            setattr(m, field, new_val)
            if changed:
                monitor_updated.append(name)
            else:
                monitor_unchanged.append(name)
        else:
            # Create new
            if not dry_run:
                m = Monitor(
                    name=name,
                    type=m_data.get("type", "http"),
                    target=m_data.get("target", ""),
                    interval_s=m_data.get("interval_s", 60),
                    timeout_s=m_data.get("timeout_s", 10.0),
                    enabled=m_data.get("enabled", True),
                    config=m_data.get("config", {}),
                )
                _finalize_push(m)
                db.add(m)
            monitor_created.append(name)

    # Process channels
    channel_created = []
    channel_updated = []
    channel_unchanged = []

    for c_data in channels_data:
        name = c_data.get("name")
        if not name or not isinstance(name, str):
            raise HTTPException(status_code=422, detail="each channel must have a non-empty name")

        if name in existing_channels:
            # Update existing
            c = existing_channels[name]
            changed = False
            for field in ["type", "config", "enabled"]:
                if field in c_data:
                    old_val = getattr(c, field)
                    new_val = c_data[field]
                    if old_val != new_val:
                        changed = True
                        if not dry_run:
                            setattr(c, field, new_val)
            if changed:
                channel_updated.append(name)
            else:
                channel_unchanged.append(name)
        else:
            # Create new
            if not dry_run:
                c = NotificationChannel(
                    name=name,
                    type=c_data.get("type", "webhook"),
                    config=c_data.get("config", {}),
                    enabled=c_data.get("enabled", True),
                )
                db.add(c)
            channel_created.append(name)

    # Prune: delete monitors/channels not in the import data
    monitor_deleted = []
    channel_deleted = []

    if prune:
        import_names = {m.get("name") for m in monitors_data}
        for name, m in existing_monitors.items():
            if name not in import_names:
                monitor_deleted.append(name)
                if not dry_run:
                    db.delete(m)

        import_channel_names = {c.get("name") for c in channels_data}
        for name, c in existing_channels.items():
            if name not in import_channel_names:
                channel_deleted.append(name)
                if not dry_run:
                    db.delete(c)

    # Commit if not dry run
    if not dry_run:
        db.commit()

    return {
        "monitors": {
            "created": monitor_created,
            "updated": monitor_updated,
            "deleted": monitor_deleted,
            "unchanged": monitor_unchanged,
        },
        "channels": {
            "created": channel_created,
            "updated": channel_updated,
            "deleted": channel_deleted,
            "unchanged": channel_unchanged,
        },
    }
