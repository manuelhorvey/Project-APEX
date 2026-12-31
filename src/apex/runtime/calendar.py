"""Runtime wiring for local economic-calendar snapshot providers.

Builds an `EconomicCalendarAdapter` over a JSON/CSV snapshot. `RuntimeConfig`
fills in the shared default snapshot path. `NullCalendarProvider` is returned
only when the low-level configuration has no path or the calendar is disabled. Never
invents events, CSV refresh metadata, HTTP fetches, or API keys. Missing,
stale, or malformed files are not validated at construction time; the adapter
fail-safe handles load failures later.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Literal

from apex.config.calendar_defaults import default_calendar_snapshot_path
from apex.domain import ConfigError
from apex.runtime.config import CalendarRuntimeConfig
from apex.trade_management import (
    CsvSnapshotFeed,
    EconomicCalendarAdapter,
    EventRiskPolicy,
    FailSafeMode,
    JsonSnapshotFeed,
    NullCalendarProvider,
)

__all__ = [
    "build_calendar_provider",
    "calendar_source_configured",
]


def calendar_source_configured(config: CalendarRuntimeConfig) -> bool:
    """Return True when a non-blank local snapshot path is configured."""
    return bool(
        config.enabled and config.snapshot_path and str(config.snapshot_path).strip()
    )


def _resolved_snapshot_path(config: CalendarRuntimeConfig) -> Path:
    raw = config.snapshot_path
    if raw is None:
        msg = "calendar.snapshot_path is required to build a snapshot feed"
        raise ConfigError(msg)
    text = str(raw).strip()
    if not text:
        msg = "calendar.snapshot_path must be a non-empty path"
        raise ConfigError(msg)
    return Path(text)


def _resolve_snapshot_format(
    config: CalendarRuntimeConfig,
    path: Path,
) -> Literal["json", "csv"]:
    if config.snapshot_format == "json":
        return "json"
    if config.snapshot_format == "csv":
        return "csv"
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    msg = (
        f"Unable to infer calendar snapshot format from path {path}; "
        "set calendar.snapshot_format to 'json' or 'csv'"
    )
    raise ConfigError(msg)


def _require_csv_metadata(config: CalendarRuntimeConfig) -> tuple[str, str]:
    source_id = (config.csv_source_id or "").strip()
    refreshed_at = (config.csv_refreshed_at or "").strip()
    if not source_id or not refreshed_at:
        msg = (
            "CSV calendar snapshots require calendar.csv_source_id and "
            "calendar.csv_refreshed_at; refresh metadata is never invented"
        )
        raise ConfigError(msg)
    return source_id, refreshed_at


def build_calendar_provider(
    config: CalendarRuntimeConfig,
) -> NullCalendarProvider | EconomicCalendarAdapter:
    """Build the runtime calendar provider from local snapshot configuration.

    Unconfigured sources return `NullCalendarProvider` (no events, no
    CALENDAR_FAILSAFE windows). Configured sources return an
    `EconomicCalendarAdapter` with `auto_refresh=True`. File presence and
    snapshot freshness are assessed later by the adapter fail-safe.
    """
    if not calendar_source_configured(config):
        return NullCalendarProvider()

    path = _resolved_snapshot_path(config)
    snapshot_format = _resolve_snapshot_format(config, path)
    if snapshot_format == "json":
        feed: JsonSnapshotFeed | CsvSnapshotFeed = JsonSnapshotFeed(path)
    else:
        source_id, refreshed_at = _require_csv_metadata(config)
        feed = CsvSnapshotFeed(
            path,
            refreshed_at=refreshed_at,
            source_id=source_id,
        )

    policy = EventRiskPolicy(
        high_pre=timedelta(minutes=config.high_pre_minutes),
        high_post=timedelta(minutes=config.high_post_minutes),
        stale_after=timedelta(seconds=config.stale_after_seconds),
        fail_safe_mode=FailSafeMode(config.fail_safe_mode),
        nfp_pre=timedelta(minutes=config.nfp_pre_minutes),
        nfp_post=timedelta(minutes=config.nfp_post_minutes),
    )
    return EconomicCalendarAdapter(feed, policy=policy, auto_refresh=True)


def default_calendar_config() -> CalendarRuntimeConfig:
    """Return the shared default calendar configuration for live decision layers."""
    return CalendarRuntimeConfig(
        snapshot_path=str(default_calendar_snapshot_path()), implicit_default=True
    )


def build_default_calendar_provider() -> EconomicCalendarAdapter:
    """Build a fail-closed provider over the default local snapshot."""
    provider = build_calendar_provider(default_calendar_config())
    if not isinstance(provider, EconomicCalendarAdapter):  # pragma: no cover
        raise ConfigError("default calendar provider is not configured")
    return provider
