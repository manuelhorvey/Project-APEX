"""CLI commands for refreshing and inspecting the local economic calendar."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apex.config.calendar_defaults import (
    default_calendar_snapshot_path,
    default_calendar_stale_seconds,
)
from apex.trade_management.calendar import (
    CalendarError,
    EconomicCalendarAdapter,
    EventRiskPolicy,
    ImpactLevel,
    JsonSnapshotFeed,
    event_relevant_to_symbol,
)
from apex.trade_management.calendar_refresh import (
    DEFAULT_REFRESH_SECONDS,
    refresh_calendar_snapshot,
)


def add_calendar_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Register apex calendar refresh and apex calendar status."""
    calendar = sub.add_parser(
        "calendar", help="Refresh or inspect the local economic-calendar snapshot."
    )
    actions = calendar.add_subparsers(dest="calendar_command", required=True)
    refresh = actions.add_parser(
        "refresh", help="Download the public weekly calendar, or reuse the cache."
    )
    refresh.add_argument("--output", type=Path, default=None)
    refresh.add_argument(
        "--refresh-seconds",
        type=float,
        default=float(DEFAULT_REFRESH_SECONDS),
        help="Reuse cached data younger than this; minimum 3600, default 14400.",
    )
    status = actions.add_parser(
        "status", help="Show snapshot health and upcoming events (no network)."
    )
    status.add_argument("--snapshot", type=Path, default=None)
    status.add_argument("--stale-after-seconds", type=float, default=None)
    status.add_argument("--symbol", default=None, help="Filter events for one symbol.")
    status.add_argument(
        "--all-impacts",
        action="store_true",
        help="Include medium, low and holiday events.",
    )
    status.add_argument("--limit", type=int, default=20)


def run_calendar_command(args: argparse.Namespace) -> tuple[int, dict[str, object]]:
    """Execute a calendar command and return its exit code and JSON payload."""
    if args.calendar_command == "refresh":
        result = refresh_calendar_snapshot(
            args.output, refresh_seconds=float(args.refresh_seconds)
        )
        return (1 if result.status == "cached_after_error" else 0), result.as_dict()

    path: Path = args.snapshot or default_calendar_snapshot_path()
    age = (
        default_calendar_stale_seconds()
        if args.stale_after_seconds is None
        else float(args.stale_after_seconds)
    )
    if args.limit < 0:
        raise CalendarError("--limit must be non-negative")
    now = datetime.now(UTC)
    adapter = EconomicCalendarAdapter(
        JsonSnapshotFeed(path),
        policy=EventRiskPolicy(
            stale_after=timedelta(seconds=age),
            nfp_pre=timedelta(minutes=30),
            nfp_post=timedelta(minutes=30),
        ),
    )
    health = adapter.refresh(now)
    upcoming: list[dict[str, object]] = []
    snapshot = adapter.snapshot
    coverage_end: str | None = None
    age_seconds: float | None = None
    if snapshot is not None:
        age_seconds = round((now - snapshot.refreshed_at).total_seconds(), 3)
        if snapshot.coverage_end is not None:
            coverage_end = snapshot.coverage_end.isoformat()
        for event in snapshot.events:
            if event.scheduled_at < now:
                continue
            if not args.all_impacts and event.impact not in {
                ImpactLevel.HIGH,
                ImpactLevel.UNKNOWN,
            }:
                continue
            if args.symbol and not event_relevant_to_symbol(event, str(args.symbol)):
                continue
            upcoming.append(
                {
                    "scheduled_at": event.scheduled_at.isoformat(),
                    "currency": event.currency,
                    "title": event.title,
                    "impact": event.impact.value,
                    "category": event.category,
                }
            )
    refreshed_text = health.refreshed_at.isoformat() if health.refreshed_at else None
    return (0 if health.is_healthy else 1), {
        "path": str(path),
        "status": health.status.value,
        "detail": health.detail,
        "refreshed_at": refreshed_text,
        "age_seconds": age_seconds,
        "stale_after_seconds": age,
        "coverage_end": coverage_end,
        "event_count": health.event_count,
        "upcoming_events": upcoming[: int(args.limit)],
    }
