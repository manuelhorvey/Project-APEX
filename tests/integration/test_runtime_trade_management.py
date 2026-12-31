"""Runtime wiring tests for default-OFF trade management and sl=0 halt."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment, RiskLimitsConfig
from apex.domain import (
    AssetClass,
    Bar,
    Instrument,
    Position,
    Signal,
    Timeframe,
)
from apex.governance import LifecycleStatus
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    CycleReport,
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
from apex.trade_management import ProtectionStatus


class _DeterministicSignalStrategy:
    """Test strategy emitting a configurable causal Signal on the latest bar."""

    def __init__(
        self,
        strategy_id: str,
        symbol: str,
        *,
        direction: int = 1,
        stop_distance: float = 0.0050,
        target_distance: float | None = 0.0150,
    ) -> None:
        self._meta = StrategyMetadata(
            strategy_id=strategy_id,
            name=strategy_id,
            version="1.0.0",
            symbols=(symbol,),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="test-hash",
        )
        self._direction = direction
        self._stop_distance = stop_distance
        self._target_distance = target_distance

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars or self._direction == 0:
            return None
        last = context.bars[-1]
        return Signal(
            strategy_id=self._meta.strategy_id,
            symbol=context.symbol,
            timeframe=self._meta.timeframe,
            timestamp=last.timestamp,
            direction=self._direction,
            strength=1.0,
            stop_distance=self._stop_distance,
            target_distance=self._target_distance,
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


def _make_bars(
    n: int = 30,
    *,
    start: datetime | None = None,
    base_price: float = 1.1000,
    drift: float = 0.0005,
) -> list[Bar]:
    t0 = start or datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    bars: list[Bar] = []
    px = base_price
    for i in range(n):
        ts = t0 + timedelta(hours=4 * i)
        while ts.weekday() == 5 or (ts.weekday() == 6 and ts.hour < 21):
            ts += timedelta(hours=4)
        open_px = px
        close_px = px + drift
        bars.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                timestamp=ts,
                open=open_px,
                high=max(open_px, close_px) + 0.0010,
                low=min(open_px, close_px) - 0.0010,
                close=close_px,
                volume=100.0,
            )
        )
        px = close_px
    return bars


def _make_config(
    tmp_path: Path,
    *,
    trade_management_enabled: bool = False,
) -> RuntimeConfig:
    return RuntimeConfig(
        # These historical scenarios test other behaviour without a calendar.
        calendar=CalendarRuntimeConfig(enabled=False),
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-exness",
        trade_management_enabled=trade_management_enabled,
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


def _report_fingerprint(report: CycleReport) -> tuple[object, ...]:
    return (
        report.bars_ingested,
        dict(report.dq_passed_by_symbol),
        tuple(sig.strategy_id for sig in report.signals_emitted),
        tuple(intent.lots for intent in report.intents_proposed),
        tuple(dec.verdict.value for dec in report.risk_decisions),
        tuple(order.lots for order in report.orders_submitted),
        tuple(fill.lots for fill in report.fills),
        report.reconciliation_ok,
        tuple(d.code for d in report.reconciliation_discrepancies),
        round(report.equity_usd, 6),
        report.halted,
    )


def _open_position(pipe: ApexPipeline, bars: list[Bar]) -> Position:
    sub = pipe.step({"EURUSD": bars[:19]}, skip_staleness_check=True)
    assert sub.halted is False
    report = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert report.halted is False
    positions = pipe.oms.list_positions()
    assert len(positions) == 1
    return positions[0]


@pytest.mark.integration
def test_runtime_config_defaults_trade_management_off(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    assert cfg.trade_management_enabled is False


@pytest.mark.integration
def test_trade_management_default_off_parity(tmp_path: Path) -> None:
    bars = _make_bars(25)
    default_cfg = _make_config(tmp_path / "default")
    explicit_cfg = _make_config(tmp_path / "explicit", trade_management_enabled=False)
    pipe_default = ApexPipeline(
        default_cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )
    pipe_explicit = ApexPipeline(
        explicit_cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )
    assert pipe_default._trade_manager is None
    assert pipe_explicit._trade_manager is None

    rep_default = pipe_default.step({"EURUSD": bars}, skip_staleness_check=True)
    rep_explicit = pipe_explicit.step({"EURUSD": bars}, skip_staleness_check=True)
    assert _report_fingerprint(rep_default) == _report_fingerprint(rep_explicit)
    assert not (tmp_path / "default" / "state" / "trade_management_state.json").exists()
    assert not (
        tmp_path / "explicit" / "state" / "trade_management_state.json"
    ).exists()
    ledger = (tmp_path / "default" / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "trade_management" not in ledger


@pytest.mark.integration
def test_trade_management_enabled_shadow_policy_and_protection(
    tmp_path: Path,
) -> None:
    cfg = _make_config(tmp_path, trade_management_enabled=True)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )
    assert pipe._trade_manager is not None
    bars = _make_bars(28, drift=0.0015)
    pipe.step({"EURUSD": bars[:19]}, skip_staleness_check=True)
    first = pipe.step({"EURUSD": bars[:20]}, skip_staleness_check=True)
    assert first.halted is False
    assert first.reconciliation_ok is True
    assert len(pipe.oms.list_positions()) == 1
    managed = pipe._trade_manager.managed_positions
    assert managed
    pos = next(iter(managed.values()))
    assert pos.protection is ProtectionStatus.PROTECTED
    assert pos.confirmed_stop is not None and pos.confirmed_stop > 0.0

    second = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert second.reconciliation_ok is True
    managed_after = pipe._trade_manager.managed_positions
    assert managed_after
    ledger = (tmp_path / "state" / "ledgers" / "PORTFOLIO.jsonl").read_text(
        encoding="utf-8"
    )
    assert "trade_management" in ledger
    assert (tmp_path / "state" / "trade_management_state.json").exists()
    # Policy evaluation ran; a favourable drift may tighten the stop to breakeven.
    live = pipe.oms.list_positions()
    if live:
        assert live[0].stop_price > 0.0
        broker_pos = pipe.broker._positions.get("EURUSD")
        assert broker_pos is not None
        assert broker_pos.stop_price == pytest.approx(live[0].stop_price)


@pytest.mark.failure
def test_pipeline_halts_when_broker_stop_is_zero(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, trade_management_enabled=False)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )
    bars = _make_bars(24)
    opened = _open_position(pipe, bars)
    broker_pos = pipe.broker._positions["EURUSD"]
    pipe.broker._positions["EURUSD"] = replace(broker_pos, stop_price=0.0)

    report = pipe.step({"EURUSD": bars[:22]}, skip_staleness_check=True)
    codes = {d.code for d in report.reconciliation_discrepancies}
    assert "UNPROTECTED_POSITION" in codes
    assert report.reconciliation_ok is False
    assert report.halted is True
    assert pipe.kill_switch.status().global_halted is True
    assert opened.stop_price > 0.0


@pytest.mark.integration
def test_enabled_trade_management_replaces_broker_sl_zero(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, trade_management_enabled=True)
    pipe = ApexPipeline(
        cfg,
        broker_profile=_test_profile(),
        strategy_registry=_registry(),
    )
    bars = _make_bars(24)
    opened = _open_position(pipe, bars)
    broker_pos = pipe.broker._positions["EURUSD"]
    pipe.broker._positions["EURUSD"] = replace(broker_pos, stop_price=0.0)

    report = pipe.step({"EURUSD": bars[:22]}, skip_staleness_check=True)
    restored = pipe.broker._positions.get("EURUSD")
    assert restored is not None
    assert restored.stop_price > 0.0
    assert restored.stop_price == pytest.approx(opened.stop_price)
    assert report.reconciliation_ok is True
    assert report.halted is False
