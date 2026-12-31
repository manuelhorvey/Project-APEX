"""Offline tests for the public calendar fetcher and default consumers."""

from __future__ import annotations

import json
import socket
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from apex.config.calendar_defaults import default_calendar_snapshot_path
from apex.domain import ConfigError, Timeframe
from apex.runtime.calendar import build_default_calendar_provider
from apex.runtime.config import (
    BookRuntimeConfig,
    CalendarRuntimeConfig,
    MonitoringRuntimeConfig,
    RuntimeConfig,
)
from apex.trade_management.calendar import (
    CalendarError,
    JsonSnapshotFeed,
    calendar_content_sha256,
)
from apex.trade_management.calendar_refresh import (
    FOREX_FACTORY_WEEKLY_URL,
    build_forexfactory_snapshot,
    calendar_cache_path,
    refresh_calendar_snapshot,
)

FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "calendar_forexfactory.json"
)
NOW = datetime(2026, 6, 12, 10, 0, tzinfo=UTC)
NFP = datetime(2026, 6, 12, 12, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("calendar tests must not use the network")

    monkeypatch.setattr(socket, "create_connection", fail)
    monkeypatch.setattr(socket.socket, "connect", fail)


@pytest.fixture
def payload() -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], json.loads(FIXTURE.read_text(encoding="utf-8")))


class Transport:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls = 0
        self.fail = False

    def __call__(self, url: str, timeout: float, headers: Mapping[str, str]) -> object:
        assert url == FOREX_FACTORY_WEEKLY_URL
        assert timeout > 0
        assert "Authorization" not in headers
        self.calls += 1
        if self.fail:
            raise OSError("TEST HTTP 429")
        return self.payload


def test_normalises_times_impacts_symbols_and_hash(
    payload: list[dict[str, Any]],
) -> None:
    snap = build_forexfactory_snapshot(payload, refreshed_at=NOW)
    events = {e["title"]: e for e in cast(list[dict[str, Any]], snap["events"])}
    nfp = events["TEST_Non-Farm Employment Change"]
    assert nfp["scheduled_at"] == NFP.isoformat()
    assert nfp["impact"] == "HIGH"
    assert nfp["category"] == "NFP"
    for symbol in ("EURUSD", "XAUUSD", "XAGUSD", "USOIL", "UKOIL", "US500", "BTCUSD"):
        assert symbol in nfp["affected_symbols"]
    assert "EURGBP" not in nfp["affected_symbols"]
    assert events["TEST_JPY_LOW"]["scheduled_at"] == "2026-06-10T10:30:00+00:00"
    assert events["TEST_GBP_MEDIUM"]["impact"] == "MEDIUM"
    assert events["TEST_EUR_HOLIDAY"]["impact"] == "LOW"
    assert events["TEST_EUR_HOLIDAY"]["category"] == "HOLIDAY"
    assert events["TEST_UNKNOWN"]["impact"] == "UNKNOWN"
    assert "EURGBP" in events["TEST_GLOBAL"]["affected_symbols"]
    assert snap["content_sha256"] == calendar_content_sha256(snap)
    assert snap["coverage_start"] == "2026-06-07T04:00:00+00:00"
    assert snap["coverage_end"] == "2026-06-14T04:00:00+00:00"
    mapping = cast(dict[str, list[str]], snap["currency_symbols"])
    assert "GBPUSD" in mapping["GBP"]
    assert "USDJPY" not in mapping["GBP"]


@pytest.mark.parametrize(
    ("symbol", "blocked"),
    [
        ("XAUUSD", True),
        ("XAUUSDm", True),
        ("XAUUSD247", True),
        ("EURUSDc", True),
        ("US30", True),
        ("USTEC", True),
        ("DE30", True),
        ("UKOIL", True),
        ("BTCUSD", True),
        ("EURGBP", False),
    ],
)
def test_default_provider_enforces_blackouts(
    payload: list[dict[str, Any]], symbol: str, blocked: bool
) -> None:
    path = default_calendar_snapshot_path()
    refresh_calendar_snapshot(http_get=Transport(payload), clock=lambda: NOW)
    provider = build_default_calendar_provider()
    assert path.is_file()
    assert bool(provider.active_windows(symbol, NFP - timedelta(minutes=30))) is blocked
    assert bool(provider.active_windows(symbol, NFP + timedelta(minutes=30))) is blocked
    assert provider.active_windows(symbol, NFP + timedelta(minutes=31)) == ()
    assert provider.active_windows(symbol, NFP - timedelta(minutes=31)) == ()


def test_nfp_is_always_high_impact(payload: list[dict[str, Any]]) -> None:
    payload[0]["impact"] = "Low"
    path = default_calendar_snapshot_path()
    refresh_calendar_snapshot(http_get=Transport(payload), clock=lambda: NOW)
    assert build_default_calendar_provider().active_windows("XAUUSD", NFP)

    from apex.runtime.calendar import build_calendar_provider

    cfg = CalendarRuntimeConfig(
        snapshot_path=str(path), nfp_pre_minutes=90, nfp_post_minutes=60
    )
    provider = build_calendar_provider(cfg)
    windows = provider.active_windows("EURUSD", NFP - timedelta(minutes=80))
    assert len(windows) == 1
    assert windows[0].impact == "HIGH"


def test_default_provider_fails_closed_when_missing_stale_or_tampered(
    payload: list[dict[str, Any]],
) -> None:
    provider = build_default_calendar_provider()
    assert provider.active_windows("EURUSD", NOW)[0].event_id == "CALENDAR_FAILSAFE"
    path = default_calendar_snapshot_path()
    refresh_calendar_snapshot(http_get=Transport(payload), clock=lambda: NOW)
    assert provider.active_windows("EURUSD", NOW) == ()
    assert provider.health(NOW).is_healthy
    assert provider.refresh(NOW + timedelta(hours=24)).is_healthy
    stale = provider.active_windows("EURUSD", NOW + timedelta(hours=24, seconds=1))
    assert stale[0].event_id == "CALENDAR_FAILSAFE"

    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["events"] = []
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(CalendarError, match="hash mismatch"):
        JsonSnapshotFeed(path).load()
    assert provider.active_windows("EURUSD", NOW)[0].event_id == "CALENDAR_FAILSAFE"
    del raw["content_sha256"]
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(CalendarError, match="hash mismatch"):
        JsonSnapshotFeed(path).load()


def test_configurable_staleness(
    payload: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    refresh_calendar_snapshot(http_get=Transport(payload), clock=lambda: NOW)
    monkeypatch.setenv("APEX_CALENDAR__STALE_AFTER_SECONDS", "600")
    provider = build_default_calendar_provider()
    assert provider.refresh(NOW + timedelta(minutes=11)).status.value == "STALE"
    monkeypatch.setenv("APEX_CALENDAR__STALE_AFTER_SECONDS", "nan")
    with pytest.raises(ConfigError, match="positive"):
        build_default_calendar_provider()


def test_cache_limits_requests_and_preserves_age(
    payload: list[dict[str, Any]], tmp_path: Path
) -> None:
    path = tmp_path / "calendar.json"
    transport = Transport(payload)
    first = refresh_calendar_snapshot(path, http_get=transport, clock=lambda: NOW)
    assert first.status == "refreshed"
    path.unlink()
    second = refresh_calendar_snapshot(
        path, http_get=transport, clock=lambda: NOW + timedelta(hours=3)
    )
    assert second.status == "cached"
    assert second.refreshed_at == NOW
    assert path.exists()
    assert transport.calls == 1
    third = refresh_calendar_snapshot(
        path, http_get=transport, clock=lambda: NOW + timedelta(hours=4)
    )
    assert third.status == "refreshed"
    assert transport.calls == 2
    with pytest.raises(CalendarError, match="at least"):
        refresh_calendar_snapshot(
            path, refresh_seconds=60, http_get=transport, clock=lambda: NOW
        )


def test_failed_download_keeps_previous_data_and_backs_off(
    payload: list[dict[str, Any]], tmp_path: Path
) -> None:
    path = tmp_path / "calendar.json"
    transport = Transport(payload)
    refresh_calendar_snapshot(path, http_get=transport, clock=lambda: NOW)
    before = path.read_bytes()
    transport.fail = True
    later = NOW + timedelta(hours=4)
    result = refresh_calendar_snapshot(path, http_get=transport, clock=lambda: later)
    assert result.status == "cached_after_error"
    assert path.read_bytes() == before
    refresh_calendar_snapshot(
        path, http_get=transport, clock=lambda: later + timedelta(minutes=30)
    )
    assert transport.calls == 2

    day_later = NOW + timedelta(hours=25)
    with pytest.raises(CalendarError):
        refresh_calendar_snapshot(path, http_get=transport, clock=lambda: day_later)
    assert path.read_bytes() == before
    with pytest.raises(CalendarError, match="retry deferred"):
        refresh_calendar_snapshot(
            path, http_get=transport, clock=lambda: day_later + timedelta(minutes=1)
        )
    assert transport.calls == 3


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {},
        ["TEST"],
        [{"title": "TEST", "country": "USD", "date": "2026-06-12T08:30:00"}],
        [{"title": "TEST", "country": "USD", "date": "2026-05-12T08:30:00Z"}],
        [{"title": "TEST", "country": "??", "date": "2026-06-12T08:30:00Z"}],
        [
            {"title": "TEST", "country": "USD", "date": "2026-06-12T08:30:00Z"},
            {"title": "TEST", "country": "USD", "date": "2026-06-15T08:30:00Z"},
        ],
    ],
)
def test_invalid_or_old_source_data_is_rejected(bad: object, tmp_path: Path) -> None:
    path = tmp_path / "calendar.json"
    with pytest.raises(CalendarError):
        refresh_calendar_snapshot(path, http_get=Transport(bad), clock=lambda: NOW)
    assert not path.exists()


def test_weekly_rollover_fails_closed(payload: list[dict[str, Any]]) -> None:
    saturday = datetime(2026, 6, 14, 2, 0, tzinfo=UTC)
    transport = Transport(payload)
    refresh_calendar_snapshot(http_get=transport, clock=lambda: saturday)
    provider = build_default_calendar_provider()
    assert provider.refresh(datetime(2026, 6, 14, 3, 0, tzinfo=UTC)).is_healthy
    # The next week's events are not yet known.
    assert (
        provider.refresh(datetime(2026, 6, 14, 3, 30, tzinfo=UTC)).status.value
        == "STALE"
    )
    sunday = datetime(2026, 6, 14, 4, 1, tzinfo=UTC)
    with pytest.raises(CalendarError):
        refresh_calendar_snapshot(http_get=transport, clock=lambda: sunday)
    assert transport.calls == 2
    assert provider.active_windows("EURGBP", sunday)[0].event_id == "CALENDAR_FAILSAFE"


def test_corrupt_cache_does_not_trigger_download(
    payload: list[dict[str, Any]], tmp_path: Path
) -> None:
    path = tmp_path / "calendar.json"
    calendar_cache_path(path).write_text("{broken", encoding="utf-8")
    transport = Transport(payload)
    with pytest.raises(CalendarError, match="unreadable"):
        refresh_calendar_snapshot(path, http_get=transport, clock=lambda: NOW)
    assert transport.calls == 0


def _runtime(
    tmp_path: Path, calendar: CalendarRuntimeConfig | None = None
) -> RuntimeConfig:
    return RuntimeConfig(
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="TEST_B1",
                strategy_id="TEST_S1",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
            ),
        ),
        calendar=calendar or CalendarRuntimeConfig(),
    )


def test_runtime_default_custom_and_disabled_configuration(tmp_path: Path) -> None:
    cfg = _runtime(tmp_path)
    assert cfg.calendar.snapshot_path == str(default_calendar_snapshot_path())
    assert cfg.calendar.stale_after_seconds == 86400
    reloaded = RuntimeConfig.model_validate(cfg.model_dump())
    assert reloaded.calendar == cfg.calendar

    custom = tmp_path / "custom.json"
    cfg2 = _runtime(
        tmp_path,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(custom), stale_after_seconds=60
        ),
    )
    assert cfg2.calendar.snapshot_path == str(custom)
    assert not cfg2.calendar.implicit_default

    from apex.runtime.calendar import build_calendar_provider
    from apex.trade_management import NullCalendarProvider

    disabled = _runtime(tmp_path, calendar=CalendarRuntimeConfig(enabled=False))
    assert isinstance(build_calendar_provider(disabled.calendar), NullCalendarProvider)


def test_cli_refresh_and_status(
    payload: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from apex.cli.main import main
    from apex.trade_management import calendar_refresh

    assert main(["calendar", "status"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "MISSING"

    transport = Transport(payload)
    now = datetime.now(UTC)

    def fake_refresh(
        path: Path | None = None, *, refresh_seconds: float = 0
    ) -> calendar_refresh.CalendarRefreshResult:
        return refresh_calendar_snapshot(
            path,
            refresh_seconds=refresh_seconds,
            http_get=transport,
            clock=lambda: now,
        )

    transport.payload = [
        {
            "title": "TEST_CLI_HIGH",
            "country": "USD",
            "date": now.isoformat(),
            "impact": "High",
        }
    ]

    monkeypatch.setattr("apex.cli.calendar.refresh_calendar_snapshot", fake_refresh)
    assert main(["calendar", "refresh"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["status"] == "refreshed"
    assert main(["calendar", "refresh"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "cached"
    assert transport.calls == 1

    assert main(["calendar", "status", "--all-impacts", "--symbol", "XAUUSD"]) in (0, 1)
    status = json.loads(capsys.readouterr().out)
    assert status["event_count"] == 1
    assert status["path"] == str(default_calendar_snapshot_path())


def test_scalping_agent_uses_default_calendar(payload: list[dict[str, Any]]) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "apex_scalping_test_helpers",
        Path(__file__).with_name("test_scalping_layer.py"),
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _make_snapshot = module._make_snapshot

    from apex.scalping.agents import ExecutionIntelligenceAgent
    from apex.scalping.scanner import PulseScanner

    snap = _make_snapshot("EURUSD")
    opp = PulseScanner().scan([snap]).opportunities[0]
    agent = ExecutionIntelligenceAgent()
    reason = "EXEC_CALENDAR_EVENT_OR_STALE_FAILSAFE"
    assert reason in agent.assess(opp, snap, NOW).reasons

    refresh_calendar_snapshot(http_get=Transport(payload), clock=lambda: NOW)
    assert reason not in agent.assess(opp, snap, NOW).reasons
    assert reason in agent.assess(opp, snap, NFP).reasons
    assert reason in agent.assess(opp, snap, NOW + timedelta(hours=25)).reasons

    custom = ExecutionIntelligenceAgent(
        calendar_config=CalendarRuntimeConfig(stale_after_seconds=60)
    )
    assert reason in custom.assess(opp, snap, NOW + timedelta(minutes=2)).reasons

    disabled = ExecutionIntelligenceAgent(
        calendar_config=CalendarRuntimeConfig(enabled=False)
    )
    assert (
        "EXEC_CALENDAR_SNAPSHOT_UNCONFIGURED" in disabled.assess(opp, snap, NOW).reasons
    )
