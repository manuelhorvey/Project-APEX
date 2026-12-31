"""Regression tests for ghost broker positions and JPY FX conversion."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.config import Environment, ExecutionSafetyConfig
from apex.domain import Bar, Signal, Timeframe
from apex.governance import LifecycleStatus
from apex.risk.reasons import RiskReasonCode
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)


class _TimedSignalStrategy:
    """Emit a causal entry signal only on configured bar timestamps."""

    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        timeframe: Timeframe,
        emit_on: set[datetime],
        *,
        stop_distance: float,
        target_distance: float,
    ) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=timeframe,
            status=LifecycleStatus.SHADOW,
            code_hash="ghost-fx-test-hash",
        )
        self._emit_on = {ts.astimezone(UTC) for ts in emit_on}
        self._stop_distance = stop_distance
        self._target_distance = target_distance

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        if last.timestamp.astimezone(UTC) not in self._emit_on:
            return None
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=1,
            strength=1.0,
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
            tag="regression",
        )


def _weekday_h4_timestamps(n: int, start: datetime) -> list[datetime]:
    stamps: list[datetime] = []
    ts = start
    while len(stamps) < n:
        if ts.weekday() < 5:
            stamps.append(ts)
        ts += timedelta(hours=4)
    return stamps


def _series(
    symbol: str,
    stamps: list[datetime],
    *,
    base: float,
    step: float,
    wick: float,
) -> list[Bar]:
    bars: list[Bar] = []
    px = base
    for ts in stamps:
        close = px + step
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=max(px, close) + wick,
                low=min(px, close) - wick,
                close=close,
                volume=100.0,
            )
        )
        px = close
    return bars


def _registry(strategy: _TimedSignalStrategy) -> InMemoryStrategyRegistry:
    registry = InMemoryStrategyRegistry()
    registry.register(strategy)
    return registry


def _config(
    tmp_path: Path,
    *,
    book_id: str,
    strategy_id: str,
    symbol: str,
    broker_profile: str,
    equity: float,
    fx_symbol: str | None = None,
) -> RuntimeConfig:
    return RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=equity,
        broker_profile=broker_profile,
        trade_management_enabled=False,
        execution_safety=ExecutionSafetyConfig(),
        simulation=SimulationRuntimeConfig(seed=42, enforce_market_hours=True),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id=book_id,
                strategy_id=strategy_id,
                symbol=symbol,
                timeframe=Timeframe.H4,
                broker_profile=broker_profile,
                slot_risk_pct=0.01,
                fx_symbol=fx_symbol,
            ),
        ),
    )


def _assert_broker_keys_are_symbols(pipe: ApexPipeline) -> None:
    for key, pos in pipe.broker._positions.items():
        assert key == pos.symbol
        assert ":" not in key


@pytest.mark.integration
def test_stop_target_exit_clears_broker_and_allows_later_entry(tmp_path: Path) -> None:
    stamps = _weekday_h4_timestamps(26, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("BTCUSD", stamps, base=60_000.0, step=20.0, wick=40.0)
    entry_ts = stamps[19]
    fill_ts = stamps[20]
    exit_ts = stamps[21]
    reentry_ts = stamps[23]
    reentry_fill_ts = stamps[24]
    strategy = _TimedSignalStrategy(
        "T09_BTC_H1_CENT",
        "BTCUSD",
        Timeframe.H4,
        {entry_ts, reentry_ts},
        stop_distance=400.0,
        target_distance=1_000.0,
    )
    cfg = _config(
        tmp_path,
        book_id="T09_BTC_H1_CENT",
        strategy_id="T09_BTC_H1_CENT",
        symbol="BTCUSD",
        broker_profile="exness-standard-cent",
        equity=500.0,
    )
    pipe = ApexPipeline(cfg, strategy_registry=_registry(strategy))

    sub_report = pipe.step(
        {"BTCUSD": bars[:20]},
        as_of=entry_ts,
        skip_staleness_check=True,
    )
    assert sub_report.orders_submitted
    entry_report = pipe.step(
        {"BTCUSD": bars[:21]},
        as_of=fill_ts,
        skip_staleness_check=True,
    )
    assert entry_report.fills
    assert pipe.oms.list_positions()
    _assert_broker_keys_are_symbols(pipe)
    opened = pipe.oms.list_positions()[0]
    assert opened.position_id == "T09_BTC_H1_CENT:BTCUSD"
    assert "BTCUSD" in pipe.broker._positions

    exit_bar = bars[21]
    target = opened.target_price
    assert target is not None
    bars[21] = Bar(
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=exit_ts,
        open=exit_bar.open,
        high=max(exit_bar.high, target + 50.0),
        low=exit_bar.low,
        close=exit_bar.close,
        volume=exit_bar.volume,
    )
    exit_report = pipe.step(
        {"BTCUSD": bars[:22]},
        as_of=exit_ts,
        skip_staleness_check=True,
    )
    assert pipe.oms.list_positions() == ()
    assert pipe.broker.fetch_open_positions() == ()
    assert pipe.broker._positions == {}
    assert exit_report.reconciliation_ok is True
    assert exit_report.halted is False
    assert pipe.kill_switch.status().global_halted is False

    reentry_sub = pipe.step(
        {"BTCUSD": bars[:24]},
        as_of=reentry_ts,
        skip_staleness_check=True,
    )
    assert reentry_sub.risk_decisions
    assert reentry_sub.risk_decisions[0].is_approved is True
    reentry_report = pipe.step(
        {"BTCUSD": bars[:25]},
        as_of=reentry_fill_ts,
        skip_staleness_check=True,
    )
    assert reentry_report.reconciliation_ok is True
    assert reentry_report.halted is False
    assert pipe.kill_switch.status().global_halted is False
    assert reentry_report.fills
    _assert_broker_keys_are_symbols(pipe)


@pytest.mark.integration
def test_restart_recovery_keys_broker_positions_by_symbol(tmp_path: Path) -> None:
    stamps = _weekday_h4_timestamps(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("BTCUSD", stamps, base=60_000.0, step=20.0, wick=40.0)
    entry_ts = stamps[19]
    strategy = _TimedSignalStrategy(
        "T09_BTC_H1_CENT",
        "BTCUSD",
        Timeframe.H4,
        {entry_ts},
        stop_distance=400.0,
        target_distance=1_000.0,
    )
    cfg = _config(
        tmp_path,
        book_id="T09_BTC_H1_CENT",
        strategy_id="T09_BTC_H1_CENT",
        symbol="BTCUSD",
        broker_profile="exness-standard-cent",
        equity=500.0,
    )
    pipe1 = ApexPipeline(cfg, strategy_registry=_registry(strategy))
    pipe1.step({"BTCUSD": bars[:20]}, as_of=entry_ts, skip_staleness_check=True)
    entry_report = pipe1.step(
        {"BTCUSD": bars[:21]},
        as_of=stamps[20],
        skip_staleness_check=True,
    )
    assert entry_report.fills
    opened = pipe1.oms.list_positions()[0]

    pipe2 = ApexPipeline(cfg, strategy_registry=_registry(strategy))
    restored = pipe2.oms.list_positions()
    assert len(restored) == 1
    assert restored[0].position_id == opened.position_id
    _assert_broker_keys_are_symbols(pipe2)
    assert "BTCUSD" in pipe2.broker._positions
    assert opened.position_id not in pipe2.broker._positions

    recon = pipe2.step(
        {"BTCUSD": bars[:21]},
        as_of=stamps[20],
        skip_staleness_check=True,
    )
    assert recon.reconciliation_ok is True
    assert recon.halted is False
    assert pipe2.kill_switch.status().global_halted is False

    target = restored[0].target_price
    assert target is not None
    exit_bar = bars[21]
    bars[21] = Bar(
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=stamps[21],
        open=exit_bar.open,
        high=max(exit_bar.high, target + 50.0),
        low=exit_bar.low,
        close=exit_bar.close,
        volume=exit_bar.volume,
    )
    exit_report = pipe2.step(
        {"BTCUSD": bars[:22]},
        as_of=stamps[21],
        skip_staleness_check=True,
    )
    assert pipe2.oms.list_positions() == ()
    assert pipe2.broker._positions == {}
    assert exit_report.reconciliation_ok is True
    assert exit_report.halted is False
    assert pipe2.kill_switch.status().global_halted is False


@pytest.mark.integration
def test_nzdjpy_sizing_and_exit_pnl_use_usdjpy_rate(tmp_path: Path) -> None:
    stamps = _weekday_h4_timestamps(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    nzd = _series("NZDJPY", stamps, base=91.80, step=0.01, wick=0.02)
    usdjpy = _series("USDJPY", stamps, base=150.00, step=0.0, wick=0.02)
    entry_ts = stamps[19]
    strategy = _TimedSignalStrategy(
        "P1_NZDJPY_SQZ_H4_STD",
        "NZDJPY",
        Timeframe.H4,
        {entry_ts},
        stop_distance=0.30,
        target_distance=0.75,
    )
    cfg = _config(
        tmp_path,
        book_id="P1_NZDJPY_SQZ_H4_STD",
        strategy_id="P1_NZDJPY_SQZ_H4_STD",
        symbol="NZDJPY",
        broker_profile="exness-standard",
        equity=10_000.0,
        fx_symbol="USDJPY",
    )
    pipe = ApexPipeline(cfg, strategy_registry=_registry(strategy))
    entry_report = pipe.step(
        {"NZDJPY": nzd[:20], "USDJPY": usdjpy[:20]},
        as_of=entry_ts,
        skip_staleness_check=True,
    )
    assert entry_report.dq_passed_by_symbol["NZDJPY"] is True
    assert entry_report.intents_proposed
    assert entry_report.risk_decisions
    assert entry_report.risk_decisions[0].is_approved is True
    assert (
        RiskReasonCode.MISSING_FX_RATE.value
        not in entry_report.risk_decisions[0].reasons
    )
    fill_report = pipe.step(
        {"NZDJPY": nzd[:21], "USDJPY": usdjpy[:21]},
        as_of=stamps[20],
        skip_staleness_check=True,
    )
    assert fill_report.fills
    opened = pipe.oms.list_positions()[0]
    assert opened.lots >= 0.01
    # Wrong FX=1.0 would size ~150x too small and drop the signal as below_min_lot.
    assert opened.lots < 5.0

    target = opened.target_price
    assert target is not None
    exit_src = nzd[21]
    nzd[21] = Bar(
        symbol="NZDJPY",
        timeframe=Timeframe.H4,
        timestamp=stamps[21],
        open=exit_src.open,
        high=max(exit_src.high, target + 0.05),
        low=exit_src.low,
        close=exit_src.close,
        volume=exit_src.volume,
    )
    equity_before = pipe.equity_usd
    exit_report = pipe.step(
        {"NZDJPY": nzd[:22], "USDJPY": usdjpy[:22]},
        as_of=stamps[21],
        skip_staleness_check=True,
    )
    assert pipe.oms.list_positions() == ()
    assert exit_report.reconciliation_ok is True
    expected_pnl = (target - opened.entry_price) * 100_000.0 * opened.lots / 150.0
    wrong_cross_pnl = (
        (target - opened.entry_price) * 100_000.0 * opened.lots / nzd[20].close
    )
    actual_pnl = exit_report.equity_usd - equity_before
    assert actual_pnl == pytest.approx(expected_pnl, rel=1e-6, abs=1e-4)
    assert actual_pnl != pytest.approx(wrong_cross_pnl, rel=1e-3)


@pytest.mark.integration
def test_usdjpy_cent_book_passes_risk_authority_without_missing_fx(
    tmp_path: Path,
) -> None:
    stamps = _weekday_h4_timestamps(24, datetime(2026, 6, 1, 0, 0, tzinfo=UTC))
    bars = _series("USDJPY", stamps, base=150.00, step=0.01, wick=0.02)
    entry_ts = stamps[19]
    strategy = _TimedSignalStrategy(
        "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        "USDJPY",
        Timeframe.H4,
        {entry_ts},
        stop_distance=0.20,
        target_distance=0.50,
    )
    cfg = _config(
        tmp_path,
        book_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        strategy_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        symbol="USDJPY",
        broker_profile="exness-standard-cent",
        equity=500.0,
    )
    pipe = ApexPipeline(cfg, strategy_registry=_registry(strategy))
    report = pipe.step(
        {"USDJPY": bars[:20]},
        as_of=entry_ts,
        skip_staleness_check=True,
    )
    assert report.dq_passed_by_symbol["USDJPY"] is True
    assert report.intents_proposed
    assert report.risk_decisions
    decision = report.risk_decisions[0]
    assert RiskReasonCode.MISSING_FX_RATE.value not in decision.reasons
    assert decision.is_approved is True
    assert report.orders_submitted
    assert report.fills == ()
    fill_report = pipe.step(
        {"USDJPY": bars[:21]},
        as_of=stamps[20],
        skip_staleness_check=True,
    )
    assert fill_report.fills
    assert fill_report.reconciliation_ok is True
    assert fill_report.halted is False
