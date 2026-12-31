"""Unit tests for next-bar-open simulated fill timing (no same-bar look-ahead)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest
from test_demo_trading_runner import (
    _demo_config,
    _FakeMt5Module,
    _make_bridge,
    _OneShotStrategy,
    _pro_profile,
)
from test_demo_trading_runner import _make_bars as _make_demo_bars

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment, RiskLimitsConfig
from apex.domain import (
    AssetClass,
    Bar,
    Instrument,
    OrderStatus,
    Signal,
    Timeframe,
)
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
from apex.strategies import InMemoryStrategyRegistry, StrategyContext, StrategyMetadata


class _SingleBarLongStrategy:
    """Emits one LONG signal on `trigger_ts` only."""

    def __init__(self, strategy_id: str, symbol: str, trigger_ts: datetime) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="fill-timing-test",
        )
        self._trigger_ts = trigger_ts

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        if last.timestamp != self._trigger_ts:
            return None
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=1,
            strength=1.0,
            stop_distance=500.0,
            target_distance=1500.0,
            tag="fill_timing_test",
        )


def _btc_profile() -> BrokerProfile:
    spec = SymbolSpec(
        canonical_symbol="BTCUSD",
        broker_symbol="BTCUSD",
        instrument=Instrument(
            symbol="BTCUSD",
            asset_class=AssetClass.CRYPTO,
            base_currency="BTC",
            quote_currency="USD",
            pip_size=1.0,
            contract_size=1.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=0.0,
        commission_per_lot_usd=0.0,
    )
    return BrokerProfile(
        profile_id="test-btc",
        broker_name="Test BTC",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"BTCUSD": spec}),
    )


def _sim_config(tmp_path: Path) -> RuntimeConfig:
    return RuntimeConfig(
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-btc",
        trade_management_enabled=False,
        risk=RiskRuntimeConfig(limits=RiskLimitsConfig()),
        simulation=SimulationRuntimeConfig(
            seed=42,
            enforce_market_hours=False,
            spread_stress_mult=1.0,
        ),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=(
            BookRuntimeConfig(
                book_id="BOOK_BTC_H4",
                strategy_id="STRAT_BTC_H4",
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
                broker_profile="test-btc",
                priority=1,
                slot_risk_pct=0.01,
            ),
        ),
    )


def _make_btc_bars(count: int) -> list[Bar]:
    start = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    for i in range(count):
        ts = start + timedelta(hours=4 * i)
        px = 50_000.0 + i * 10.0
        bars.append(
            Bar(
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=px,
                high=px + 50.0,
                low=px - 50.0,
                close=px + 5.0,
                volume=100.0,
                spread=0.0,
            )
        )
    return bars


def test_simulated_market_order_fills_at_next_bar_open_not_signal_bar_open(
    tmp_path: Path,
) -> None:
    """Signal on bar t queues SUBMITTED order; fills at bar t+1 open, never bar t."""
    bars = _make_btc_bars(22)
    # Give bar t (idx 19) and bar t+1 (idx 20) unmistakably different opens.
    bar_t = bars[19]
    bars[19] = Bar(
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=bar_t.timestamp,
        open=50_000.0,
        high=50_200.0,
        low=49_950.0,
        close=50_150.0,
        volume=100.0,
        spread=0.0,
    )
    bar_t1 = bars[20]
    bars[20] = Bar(
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=bar_t1.timestamp,
        open=50_400.0,
        high=50_500.0,
        low=50_300.0,
        close=50_450.0,
        volume=100.0,
        spread=0.0,
    )

    reg = InMemoryStrategyRegistry()
    reg.register(_SingleBarLongStrategy("STRAT_BTC_H4", "BTCUSD", bar_t.timestamp))
    pipe = ApexPipeline(
        _sim_config(tmp_path), broker_profile=_btc_profile(), strategy_registry=reg
    )

    # Cycle t: signal emitted, order submitted as SUBMITTED, 0 fills on bar t.
    rep_t = pipe.step(
        {"BTCUSD": bars[:20]}, as_of=bar_t.timestamp, skip_staleness_check=True
    )
    assert len(rep_t.signals_emitted) == 1
    assert len(rep_t.orders_submitted) == 1
    assert rep_t.orders_submitted[0].status is OrderStatus.SUBMITTED
    assert rep_t.fills == ()
    assert pipe.oms.list_positions() == ()
    assert rep_t.reconciliation_ok is True

    # Repeating step() with the same bar t must NOT prematurely fill the order.
    rep_same = pipe.step(
        {"BTCUSD": bars[:20]}, as_of=bar_t.timestamp, skip_staleness_check=True
    )
    assert rep_same.fills == ()
    assert pipe.oms.list_positions() == ()
    assert rep_same.reconciliation_ok is True

    # Cycle t+1: pending order fills at bar_{t+1}.open (50_400), stamped bar_{t+1}.ts.
    rep_t1 = pipe.step(
        {"BTCUSD": bars[:21]}, as_of=bar_t1.timestamp, skip_staleness_check=True
    )
    assert len(rep_t1.fills) == 1
    fill = rep_t1.fills[0]
    assert bar_t1.timestamp <= fill.filled_at < bar_t1.timestamp + timedelta(seconds=5)
    assert fill.fill_price == pytest.approx(50_400.0, abs=15.0)
    assert abs(fill.fill_price - 50_000.0) > 300.0
    assert len(pipe.oms.list_positions()) == 1
    assert rep_t1.reconciliation_ok is True


def test_simulated_stop_exit_checked_after_next_bar_open_fill(tmp_path: Path) -> None:
    """A position filled at bar t+1 open can be stopped out on bar t+1 intrabar low."""
    bars = _make_btc_bars(22)
    bar_t = bars[19]
    bar_t1 = bars[20]
    # Stop is ~bar_t.close - 500. Make bar_t1 open normal, low well below stop.
    bars[20] = Bar(
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        timestamp=bar_t1.timestamp,
        open=bar_t.close,
        high=bar_t.close + 50.0,
        low=bar_t.close - 1_000.0,
        close=bar_t.close - 800.0,
        volume=100.0,
        spread=0.0,
    )

    reg = InMemoryStrategyRegistry()
    reg.register(_SingleBarLongStrategy("STRAT_BTC_H4", "BTCUSD", bar_t.timestamp))
    pipe = ApexPipeline(
        _sim_config(tmp_path), broker_profile=_btc_profile(), strategy_registry=reg
    )

    rep_t = pipe.step(
        {"BTCUSD": bars[:20]}, as_of=bar_t.timestamp, skip_staleness_check=True
    )
    assert len(rep_t.orders_submitted) == 1
    assert rep_t.fills == ()

    rep_t1 = pipe.step(
        {"BTCUSD": bars[:21]}, as_of=bar_t1.timestamp, skip_staleness_check=True
    )
    assert len(rep_t1.fills) == 1
    assert pipe.oms.list_positions() == ()
    assert rep_t1.reconciliation_ok is True


def test_demo_mode_order_routing_unaffected_by_simulated_fill_deferral(
    tmp_path: Path,
) -> None:
    """Demo mode still routes immediately to DemoExecutionCoordinator at live tick."""
    fake = _FakeMt5Module(equity=504.55)
    cfg = _demo_config(tmp_path)
    reg = InMemoryStrategyRegistry()
    reg.register(_OneShotStrategy("T09_BTC_H4_CENT", direction=1))
    pipe = ApexPipeline(
        cfg,
        broker_profile=_pro_profile(),
        strategy_registry=reg,
        signing_key=b"demo-runner-test-signing-key-32b",
        demo_bridge=_make_bridge(fake),
        demo_env_getter=lambda k: "1" if k == "APEX_DEMO_ORDERS_ENABLED" else None,
    )
    bars = _make_demo_bars("BTCUSD")
    rep = pipe.step(
        {"BTCUSD": bars}, as_of=bars[-1].timestamp, skip_staleness_check=True
    )
    assert len(rep.orders_submitted) == 1
    assert len(rep.fills) == 1
    assert rep.fills[0].fill_price == pytest.approx(50_004.0)
    assert rep.reconciliation_ok is True
