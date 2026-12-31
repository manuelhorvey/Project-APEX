"""Shared defaults for the local economic-calendar snapshot."""

from __future__ import annotations

import math
import os
from pathlib import Path

from apex.domain import ConfigError

DEFAULT_CALENDAR_STALE_SECONDS = 24 * 60 * 60


def default_calendar_snapshot_path() -> Path:
    """Resolve the shared local snapshot path for runtime, scalping and CLI."""
    override = os.environ.get("APEX_CALENDAR__SNAPSHOT_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    if Path("/workspace").is_dir():
        return Path("/workspace/apex-calendar/snapshot.json")
    state = os.environ.get("XDG_STATE_HOME", "").strip()
    root = Path(state) if state else Path.home() / ".local" / "state"
    return root / "apex" / "calendar" / "snapshot.json"


def default_calendar_stale_seconds() -> float:
    """Resolve the default maximum snapshot age (24 hours)."""
    raw = os.environ.get("APEX_CALENDAR__STALE_AFTER_SECONDS", "").strip()
    if not raw:
        return float(DEFAULT_CALENDAR_STALE_SECONDS)
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(
            "APEX_CALENDAR__STALE_AFTER_SECONDS must be a positive number"
        ) from exc
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(
            "APEX_CALENDAR__STALE_AFTER_SECONDS must be a positive number"
        )
    return value
