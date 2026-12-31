"""Integration tests for economic-calendar wiring in ApexPipeline.

Calendar fixtures use synthetic TEST_* events. Trade management stays default
OFF unless a test enables it explicitly. Live execution remains refused.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment, RiskLimitsConfig
from apex.domain import AssetClass, Bar, Instrument, Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)
from apex.trade_management import (
    FAILSAFE_EVENT_ID,
    EconomicCalendarAdapter,
    NullCalendarProvider,
)


class _DeterministicSignalStrategy:
    def __init__(self, strategy_id: str, symbol: str) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="test-hash",
        )

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=1,
            strength=1.0,
            stop_distance=0.0050,
            target_distance=0.0150,
            tag="fixture",
        )


def _test_profile() -> BrokerProfile:
    eur = SymbolSpec(
        canonical_symbol="EURUSD",
        broker_symbol="EURUSD",
        instrument=Instrument(
            symbol="EURUSD",
            asset_class=AssetClass.FX,
            base_currency="EUR",
            quote_currency="USD",
            pip_size=0.0001,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=0.8,
        stops_level_points=10,
        point_size=0.00001,
        max_lot=10.0,
    )
    return BrokerProfile(
        profile_id="test-exness",
        broker_name="Exness",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": eur}),
    )


def _make_bars(n: int = 24) -> list[Bar]:
    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    px = 1.1000
    for i in range(n):
        ts = t0 + timedelta(hours=4 * i)
        while ts.weekday() == 5 or (ts.weekday() == 6 and ts.hour < 21):
            ts += timedelta(hours=4)
        close_px = px + 0.0005
        bars.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=max(px, close_px) + 0.0010,
                low=min(px, close_px) - 0.0010,
                close=close_px,
                volume=100.0,
            )
        )
        px = close_px
    return bars


def _write_snapshot(
    path: Path,
    *,
    refreshed_at: datetime,
    scheduled_at: datetime,
    events: list[dict[str, object]] | None = None,
) -> Path:
    payload = {
        "schema_version": "1.0.0",
        "source_id": "test-pipeline-snapshot",
        "refreshed_at": refreshed_at.isoformat(),
        "events": events
        if events is not None
        else [
            {
                "event_id": "test-usd-high-pipeline-001",
                "title": "TEST_USD_HIGH_IMPACT",
                "currency": "USD",
                "impact": "HIGH",
                "scheduled_at": scheduled_at.isoformat(),
                "category": "NFP",
                "country": "US",
            }
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _make_config(
    tmp_path: Path,
    *,
    trade_management_enabled: bool = False,
    calendar: CalendarRuntimeConfig | None = None,
) -> RuntimeConfig:
    return RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-exness",
        trade_management_enabled=trade_management_enabled,
        calendar=calendar if calendar is not None else CalendarRuntimeConfig(),
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=True),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="BOOK_EURUSD_H4",
                strategy_id="STRAT_EURUSD_H4",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                broker_profile="test-exness",
                priority=1,
                slot_risk_pct=0.01,
            ),
        ),
    )


def _registry() -> InMemoryStrategyRegistry:
    reg = InMemoryStrategyRegistry()
    reg.register(_DeterministicSignalStrategy("STRAT_EURUSD_H4", "EURUSD"))
    return reg


def _pipeline(cfg: RuntimeConfig) -> ApexPipeline:
    return ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )


@pytest.mark.integration
def test_unconfigured_calendar_uses_null_provider_and_keeps_tm_off(
    tmp_path: Path,
) -> None:
    cfg = _make_config(tmp_path, calendar=CalendarRuntimeConfig(enabled=False))
    pipe = _pipeline(cfg)
    assert cfg.trade_management_enabled is False
    assert pipe._trade_manager is None
    assert isinstance(pipe.calendar_provider, NullCalendarProvider)
    bars = _make_bars()
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert report.halted is False
    assert pipe.calendar_provider.active_windows("EURUSD", report.timestamp) == ()
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "trade_management" not in ledger
    assert FAILSAFE_EVENT_ID not in ledger


@pytest.mark.integration
def test_configured_calendar_does_not_enable_trade_management(
    tmp_path: Path,
) -> None:
    bars = _make_bars()
    snapshot = _write_snapshot(
        tmp_path / "calendar.json",
        refreshed_at=bars[-1].timestamp,
        scheduled_at=bars[-1].timestamp,
    )
    cfg = _make_config(
        tmp_path,
        trade_management_enabled=False,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(snapshot),
            snapshot_format="json",
        ),
    )
    pipe = _pipeline(cfg)
    assert pipe._trade_manager is None
    assert isinstance(pipe.calendar_provider, EconomicCalendarAdapter)
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert report.halted is False
    windows = pipe.calendar_provider.active_windows("EURUSD", report.timestamp)
    assert windows
    assert windows[0].event_id == "test-usd-high-pipeline-001"


@pytest.mark.integration
def test_enabled_trade_management_consumes_valid_snapshot(tmp_path: Path) -> None:
    bars = _make_bars(28)
    snapshot = _write_snapshot(
        tmp_path / "calendar.json",
        refreshed_at=bars[19].timestamp,
        scheduled_at=bars[19].timestamp,
    )
    cfg = _make_config(
        tmp_path,
        trade_management_enabled=True,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(snapshot),
            snapshot_format="json",
        ),
    )
    pipe = _pipeline(cfg)
    assert pipe._trade_manager is not None
    first = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert first.halted is False
    windows = pipe.calendar_provider.active_windows("EURUSD", first.timestamp)
    assert windows
    assert windows[0].event_id == "test-usd-high-pipeline-001"
    # HIGH-impact window blocks the new entry; existing book stays flat.
    assert first.orders_submitted == ()
    second = pipe.step({"EURUSD": bars[:21]}, skip_staleness_check=True)
    assert second.halted is False
    third = pipe.step({"EURUSD": bars[:22]}, skip_staleness_check=True)
    assert third.halted is False
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "trade_management" in ledger


@pytest.mark.failure
def test_missing_snapshot_failsafe_when_trade_management_enabled(
    tmp_path: Path,
) -> None:
    bars = _make_bars()
    cfg = _make_config(
        tmp_path,
        trade_management_enabled=True,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(tmp_path / "missing.json"),
            snapshot_format="json",
            fail_safe_mode="TREAT_AS_ACTIVE",
        ),
    )
    pipe = _pipeline(cfg)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    windows = pipe.calendar_provider.active_windows("EURUSD", report.timestamp)
    assert len(windows) == 1
    assert windows[0].event_id == FAILSAFE_EVENT_ID
    assert report.reconciliation_ok is True


@pytest.mark.failure
def test_stale_and_corrupt_snapshots_fail_closed(tmp_path: Path) -> None:
    bars = _make_bars()
    stale = _write_snapshot(
        tmp_path / "stale.json",
        refreshed_at=bars[0].timestamp - timedelta(hours=12),
        scheduled_at=bars[-1].timestamp,
    )
    stale_cfg = _make_config(
        tmp_path / "stale",
        trade_management_enabled=True,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(stale),
            snapshot_format="json",
            stale_after_seconds=21600.0,
        ),
    )
    stale_pipe = _pipeline(stale_cfg)
    stale_report = stale_pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    stale_windows = stale_pipe.calendar_provider.active_windows(
        "EURUSD", stale_report.timestamp
    )
    assert stale_windows[0].event_id == FAILSAFE_EVENT_ID

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{broken", encoding="utf-8")
    corrupt_cfg = _make_config(
        tmp_path / "corrupt",
        trade_management_enabled=True,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(corrupt),
            snapshot_format="json",
        ),
    )
    corrupt_pipe = _pipeline(corrupt_cfg)
    corrupt_report = corrupt_pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    corrupt_windows = corrupt_pipe.calendar_provider.active_windows(
        "EURUSD", corrupt_report.timestamp
    )
    assert corrupt_windows[0].event_id == FAILSAFE_EVENT_ID


@pytest.mark.failure
def test_raise_fail_safe_halts_pipeline_when_snapshot_missing(
    tmp_path: Path,
) -> None:
    bars = _make_bars()
    cfg = _make_config(
        tmp_path,
        trade_management_enabled=True,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(tmp_path / "missing.json"),
            snapshot_format="json",
            fail_safe_mode="RAISE",
        ),
    )
    pipe = _pipeline(cfg)
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.halted is True
    assert pipe.kill_switch.status().global_halted is True
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "calendar_failsafe_halt" in ledger
    assert "CALENDAR_FAILSAFE" in ledger


@pytest.mark.failure
def test_pipeline_still_refuses_live_broker_with_calendar(tmp_path: Path) -> None:
    from apex.config import ExecutionSafetyConfig
    from apex.domain import ExecutionInterlockError

    cfg = RuntimeConfig(
        environment=Environment.DEMO,
        execution_safety=ExecutionSafetyConfig(
            live_broker_enabled=True,
            owner_authorization_ref="TEST-ONLY",
        ),
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(tmp_path / "calendar.json"),
        ),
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
    with pytest.raises(ExecutionInterlockError, match="LIVE_BROKER"):
        ApexPipeline(cfg, broker_profile=_test_profile())
