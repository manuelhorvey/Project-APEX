"""Unit tests for runtime economic-calendar configuration and provider wiring.

Fixtures use synthetic TEST_* identifiers. They are not a live calendar and
must never be treated as authorised macroeconomic release times.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from apex.config.calendar_defaults import default_calendar_snapshot_path
from apex.domain import ConfigError
from apex.runtime.calendar import build_calendar_provider, calendar_source_configured
from apex.runtime.config import CalendarRuntimeConfig, RuntimeConfig
from apex.trade_management import (
    FAILSAFE_EVENT_ID,
    CalendarError,
    EconomicCalendarAdapter,
    FailSafeMode,
    NullCalendarProvider,
)

REFRESHED = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
EVENT_AT = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def _write_json_snapshot(
    path: Path,
    *,
    refreshed_at: datetime = REFRESHED,
    events: list[dict[str, object]] | None = None,
) -> Path:
    payload = {
        "schema_version": "1.0.0",
        "source_id": "test-runtime-snapshot",
        "refreshed_at": refreshed_at.isoformat(),
        "events": events
        if events is not None
        else [
            {
                "event_id": "test-usd-high-runtime-001",
                "title": "TEST_USD_HIGH_IMPACT",
                "currency": "USD",
                "impact": "HIGH",
                "scheduled_at": EVENT_AT.isoformat(),
                "category": "NFP",
                "country": "US",
            }
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_csv_snapshot(path: Path) -> Path:
    path.write_text(
        "event_id,title,currency,impact,scheduled_at,category,country\n"
        "test-usd-high-runtime-001,TEST_USD_HIGH_IMPACT,USD,HIGH,"
        f"{EVENT_AT.isoformat()},NFP,US\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.unit
def test_runtime_calendar_defaults_are_unconfigured() -> None:
    cfg = CalendarRuntimeConfig()
    assert cfg.snapshot_path is None
    assert cfg.snapshot_format == "auto"
    assert cfg.fail_safe_mode == "TREAT_AS_ACTIVE"
    assert cfg.stale_after_seconds == 86400.0
    assert calendar_source_configured(cfg) is False
    provider = build_calendar_provider(cfg)
    assert isinstance(provider, NullCalendarProvider)
    assert provider.active_windows("EURUSD", NOW) == ()


@pytest.mark.unit
def test_runtime_config_keeps_trade_management_default_off(tmp_path: Path) -> None:
    from apex.domain import Timeframe
    from apex.runtime.config import BookRuntimeConfig, MonitoringRuntimeConfig

    cfg = RuntimeConfig(
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="B1",
                strategy_id="S1",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
            ),
        ),
    )
    assert cfg.trade_management_enabled is False
    assert cfg.calendar.snapshot_path == str(default_calendar_snapshot_path())
    assert cfg.calendar.implicit_default is True
    assert cfg.portfolio_sizing.mode == "equal_weight"
    assert cfg.execution_safety.live_broker_enabled is False


@pytest.mark.unit
def test_valid_json_snapshot_loads_caller_supplied_event(tmp_path: Path) -> None:
    snapshot = _write_json_snapshot(tmp_path / "calendar.json")
    cfg = CalendarRuntimeConfig(snapshot_path=str(snapshot), snapshot_format="json")
    provider = build_calendar_provider(cfg)
    assert isinstance(provider, EconomicCalendarAdapter)
    windows = provider.active_windows("EURUSD", NOW)
    assert len(windows) == 1
    assert windows[0].event_id == "test-usd-high-runtime-001"
    assert windows[0].event_id != FAILSAFE_EVENT_ID
    health = provider.health(NOW)
    assert health.is_healthy is True
    assert health.event_count == 1


@pytest.mark.unit
def test_valid_csv_snapshot_requires_caller_refresh_metadata(tmp_path: Path) -> None:
    snapshot = _write_csv_snapshot(tmp_path / "calendar.csv")
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(snapshot),
        snapshot_format="csv",
        csv_source_id="test-runtime-csv",
        csv_refreshed_at=REFRESHED.isoformat(),
    )
    provider = build_calendar_provider(cfg)
    windows = provider.active_windows("EURUSD", NOW)
    assert len(windows) == 1
    assert windows[0].title == "TEST_USD_HIGH_IMPACT"


@pytest.mark.failure
def test_csv_snapshot_without_refresh_metadata_is_rejected(tmp_path: Path) -> None:
    snapshot = _write_csv_snapshot(tmp_path / "calendar.csv")
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(snapshot),
        snapshot_format="csv",
    )
    with pytest.raises(ConfigError, match="csv_"):
        build_calendar_provider(cfg)


@pytest.mark.failure
def test_missing_snapshot_applies_treat_as_active_failsafe(tmp_path: Path) -> None:
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(tmp_path / "missing-calendar.json"),
        snapshot_format="json",
        fail_safe_mode="TREAT_AS_ACTIVE",
    )
    provider = build_calendar_provider(cfg)
    windows = provider.active_windows("EURUSD", NOW)
    assert len(windows) == 1
    assert windows[0].event_id == FAILSAFE_EVENT_ID
    assert windows[0].impact == "HIGH"


@pytest.mark.failure
def test_stale_snapshot_applies_treat_as_active_failsafe(tmp_path: Path) -> None:
    stale_refresh = NOW - timedelta(hours=7)
    snapshot = _write_json_snapshot(
        tmp_path / "stale.json",
        refreshed_at=stale_refresh,
    )
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(snapshot),
        snapshot_format="json",
        stale_after_seconds=21600.0,
        fail_safe_mode="TREAT_AS_ACTIVE",
    )
    provider = build_calendar_provider(cfg)
    assert isinstance(provider, EconomicCalendarAdapter)
    windows = provider.active_windows("EURUSD", NOW)
    assert len(windows) == 1
    assert windows[0].event_id == FAILSAFE_EVENT_ID
    assert provider.health(NOW).status.value == "STALE"


@pytest.mark.failure
def test_corrupt_snapshot_applies_treat_as_active_failsafe(tmp_path: Path) -> None:
    snapshot = tmp_path / "corrupt.json"
    snapshot.write_text("{not-valid-json", encoding="utf-8")
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(snapshot),
        snapshot_format="json",
        fail_safe_mode="TREAT_AS_ACTIVE",
    )
    provider = build_calendar_provider(cfg)
    assert isinstance(provider, EconomicCalendarAdapter)
    windows = provider.active_windows("EURUSD", NOW)
    assert len(windows) == 1
    assert windows[0].event_id == FAILSAFE_EVENT_ID
    assert provider.health(NOW).status.value == "MALFORMED"


@pytest.mark.failure
def test_raise_fail_safe_mode_raises_calendar_error(tmp_path: Path) -> None:
    cfg = CalendarRuntimeConfig(
        snapshot_path=str(tmp_path / "missing-calendar.json"),
        snapshot_format="json",
        fail_safe_mode="RAISE",
    )
    provider = build_calendar_provider(cfg)
    assert isinstance(provider, EconomicCalendarAdapter)
    assert provider.policy.fail_safe_mode is FailSafeMode.RAISE
    with pytest.raises(CalendarError, match="fail-safe"):
        provider.active_windows("EURUSD", NOW)


@pytest.mark.failure
def test_unknown_snapshot_suffix_is_rejected(tmp_path: Path) -> None:
    snapshot = tmp_path / "calendar.txt"
    snapshot.write_text("{}", encoding="utf-8")
    cfg = CalendarRuntimeConfig(snapshot_path=str(snapshot), snapshot_format="auto")
    with pytest.raises(ConfigError, match="format"):
        build_calendar_provider(cfg)


@pytest.mark.failure
def test_stale_after_seconds_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        CalendarRuntimeConfig(stale_after_seconds=0.0)
