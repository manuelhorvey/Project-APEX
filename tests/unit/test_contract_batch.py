"""Tests for the Wave 2 contract batch (PR A)."""

from __future__ import annotations

import warnings
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import AssetClass, Instrument, OrderStatus, Side, Signal, Timeframe
from apex.monitoring.controls import ShadowKillSwitchAdapter
from apex.portfolio import (
    EqualWeightPortfolioConstructor,
    PortfolioState,
    SlotSpec,
)
from apex.risk import (
    ExtendedRiskLimits,
    FileKillSwitch,
    IndependentRiskAuthority,
    KillSwitch,
    min_stop_distance_price,
    size_fixed_fractional,
)
from apex.selection import SelectionWeights
from apex.simulation import InstrumentSimSpec

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _eurusd_spec(
    *, point_size: float | None = 0.00001, max_lot: float | None = 5.0
) -> SymbolSpec:
    inst = Instrument(
        symbol="EURUSD",
        asset_class=AssetClass.FX,
        base_currency="EUR",
        quote_currency="USD",
        pip_size=0.0001,
        contract_size=100_000.0,
        min_lot=0.01,
        lot_step=0.01,
    )
    return SymbolSpec(
        canonical_symbol="EURUSD",
        broker_symbol="EURUSD",
        instrument=inst,
        typical_spread_pips=0.8,
        stops_level_points=25,
        point_size=point_size,
        max_lot=max_lot,
    )


@pytest.mark.unit
def test_order_status_includes_expired() -> None:
    assert OrderStatus.EXPIRED.value == "EXPIRED"


@pytest.mark.unit
def test_risk_limits_config_wires_into_independent_risk_authority(
    tmp_path: Path,
) -> None:
    spec = _eurusd_spec()
    profile = BrokerProfile(
        profile_id="test",
        broker_name="Test",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": spec}),
    )
    limits = RiskLimitsConfig(
        daily_reset_hour_utc=21,
        max_currency_risk_pct=1.2,
        max_correlated_risk_pct=1.1,
        max_margin_utilization_pct=40.0,
        max_effective_leverage=15.0,
        max_clock_skew_seconds=120.0,
        require_target_for_rr=True,
    )
    ks = FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW)
    auth = IndependentRiskAuthority(
        limits=limits,
        broker_profile=profile,
        kill_switch=ks,
        clock=lambda: NOW,
    )
    assert auth._ext.daily_reset_hour_utc == 21
    assert auth._ext.max_currency_risk_pct == 1.2
    assert auth._ext.max_correlated_risk_pct == 1.1
    assert auth._ext.max_margin_utilization_pct == 40.0
    assert auth._ext.max_effective_leverage == 15.0
    assert auth._ext.max_clock_skew_seconds == 120.0
    assert auth._ext.require_target_for_rr is True

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        IndependentRiskAuthority(
            limits=limits,
            broker_profile=profile,
            kill_switch=ks,
            extended_limits=ExtendedRiskLimits(max_effective_leverage=10.0),
            clock=lambda: NOW,
        )
    assert any(issubclass(w.category, DeprecationWarning) for w in caught)


@pytest.mark.unit
def test_symbol_spec_point_size_and_max_lot_used_by_risk_and_sim() -> None:
    spec = _eurusd_spec(point_size=0.00002, max_lot=0.50)
    assert min_stop_distance_price(spec) == pytest.approx(25 * 0.00002)

    profile = BrokerProfile(
        profile_id="test",
        broker_name="Test",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": spec}),
    )
    sized = size_fixed_fractional(
        symbol="EURUSD",
        equity_usd=100_000.0,
        current_open_risk_usd=0.0,
        stop_distance=0.0020,
        target_distance=0.0060,
        requested_lots=None,
        spec=spec,
        profile=profile,
        fx_to_usd={"USD": 1.0},
        max_risk_per_trade_frac=0.01,
        max_aggregate_risk_frac=0.02,
        include_costs_in_risk_budget=False,
    )
    assert sized.approved is True
    assert sized.lots == pytest.approx(0.50)

    sim_spec = InstrumentSimSpec.from_symbol_spec(spec)
    assert sim_spec.point_size == pytest.approx(0.00002)
    assert sim_spec.max_lot == pytest.approx(0.50)
    assert sim_spec.stops_level_points == 25


@pytest.mark.unit
def test_portfolio_state_mark_prices_feeds_constructor() -> None:
    spec = _eurusd_spec()
    slot = SlotSpec(
        slot_id="slot_1",
        strategy_id="S1",
        symbol="EURUSD",
        instrument=spec.instrument,
        priority=1,
        slot_risk_pct=0.01,
    )
    constructor = EqualWeightPortfolioConstructor([slot])
    sig = Signal(
        strategy_id="S1",
        symbol="EURUSD",
        timeframe=Timeframe.H4,
        timestamp=NOW,
        direction=1,
        strength=1.0,
        stop_distance=0.0050,
        target_distance=0.0150,
    )
    state = PortfolioState(
        timestamp=NOW,
        equity_usd=10_000.0,
        peak_equity_usd=10_000.0,
        mark_prices=MappingProxyType({"EURUSD": 1.1000}),
    )
    weights = SelectionWeights(
        selector_id="equal_weight",
        timestamp=NOW,
        weights=MappingProxyType({"S1": 1.0}),
        has_authority=True,
    )
    alloc = constructor.build_intents([sig], weights, state)
    assert len(alloc.intents) == 1
    assert alloc.intents[0].side is Side.LONG
    assert alloc.intents[0].entry_price == pytest.approx(1.1000)


@pytest.mark.unit
def test_kill_switch_protocol_release_and_resume(tmp_path: Path) -> None:
    ks: KillSwitch = FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW)
    assert ks.halt_all("test halt").global_halted is True
    assert ks.release("resolved").global_halted is False
    st = ks.suspend_strategy("S1", "drift")
    assert "S1" in st.suspended_strategies
    st2 = ks.resume_strategy("S1", "ok")
    assert "S1" not in st2.suspended_strategies

    adapter: KillSwitch = ShadowKillSwitchAdapter(tmp_path / "shadow")
    assert adapter.halt_all("ops halt").global_halted is True
    assert adapter.release("ops ok").global_halted is False
    assert "S2" in adapter.suspend_strategy("S2", "check").suspended_strategies
    assert "S2" not in adapter.resume_strategy("S2", "done").suspended_strategies
