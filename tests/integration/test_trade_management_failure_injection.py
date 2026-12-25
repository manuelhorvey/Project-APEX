"""Failure-injection integration tests for all 12 Brief §12 scenarios."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.domain import Bar, Position, Side, Timeframe
from apex.simulation import FaultInjectionConfig, TradeManagedSimulatedBroker
from apex.trade_management import (
    AtrTrailRule,
    BreakEvenRule,
    BrokerSpecView,
    CompositeTradeManagementPolicy,
    DynamicTargetRule,
    EmergencyAction,
    EmergencyConfig,
    PartialCloseRule,
    PositionMgmtState,
    PositionStateStore,
    ProtectionStatus,
    QuoteView,
    RMultipleActivation,
    VolatilityRegimeExitRule,
)

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
SPEC = BrokerSpecView(
    tick_size=0.01,
    digits=2,
    stops_level_price=0.10,
    freeze_level_price=0.05,
    min_lot=0.01,
    lot_step=0.01,
)


def _bar(ts: datetime, o: float, h: float, lo: float, c: float) -> Bar:
    return Bar("XAUUSD", Timeframe.H4, ts, o, h, lo, c, 100.0)


def _make_harness(
    tmp_path: Path | None = None,
    faults: FaultInjectionConfig | None = None,
    rules: tuple[object, ...] | None = None,
) -> TradeManagedSimulatedBroker:
    policy = CompositeTradeManagementPolicy(
        policy_id="fail-test",
        policy_version="1.0.0",
        rules=(
            BreakEvenRule(
                activation=RMultipleActivation(min_r=1.0), cost_buffered=True
            ),
            AtrTrailRule(atr_mult=1.5),
            PartialCloseRule(
                activation=RMultipleActivation(min_r=1.2), close_fraction=0.5
            ),
            DynamicTargetRule(base_atr_mult=3.0),
            VolatilityRegimeExitRule(spread_spike_threshold=3.0, close_on_trigger=True),
        )
        if rules is None
        else rules,  # type: ignore[arg-type]
    )
    store = PositionStateStore(tmp_path / "tm_state.json") if tmp_path else None
    return TradeManagedSimulatedBroker(
        policy=policy,
        emergency_config=EmergencyConfig(
            max_replace_attempts=1, replace_timeout_seconds=10.0
        ),
        state_store=store,
        faults=faults,
    )


@pytest.mark.integration
def test_s01_stop_modification_rejected() -> None:
    """Brief §12.1: Stop modification rejected -> old confirmed stop stays intact."""
    h = _make_harness(faults=FaultInjectionConfig(reject_modify=True))
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    b = _bar(T0 + timedelta(hours=4), 100.0, 107.0, 99.5, 106.5)
    h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(106.5, 106.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    pos = h.managed_positions["p1"]
    assert pos.confirmed_stop == 95.0
    assert pos.state is PositionMgmtState.OPEN_INITIAL
    assert any(ev.event_type == "TM_MODIFY_REJECTED" for ev in h.audit_log)


@pytest.mark.integration
def test_s02_stop_modification_delayed() -> None:
    """Brief §12.2: Delayed modify -> stays MODIFY_PENDING until confirmed."""
    h = _make_harness(
        faults=FaultInjectionConfig(delay_modify_steps=1),
        rules=(BreakEvenRule(activation=RMultipleActivation(min_r=1.0)),),
    )
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    b1 = _bar(T0 + timedelta(hours=4), 100.0, 106.0, 99.5, 105.5)
    h.step_bar(
        bar=b1,
        closed_bars=(b1,),
        atr=2.0,
        quote=QuoteView(105.5, 105.55, b1.timestamp),
        spec=SPEC,
        now=b1.timestamp,
    )
    # Not yet confirmed on broker
    assert h.managed_positions["p1"].state is PositionMgmtState.MODIFY_PENDING
    assert h.managed_positions["p1"].confirmed_stop == 95.0

    # Next bar flushes delayed modification and confirms on broker snapshot
    b2 = _bar(T0 + timedelta(hours=8), 105.5, 106.5, 105.0, 106.0)
    h.step_bar(
        bar=b2,
        closed_bars=(b1, b2),
        atr=2.0,
        quote=QuoteView(106.0, 106.05, b2.timestamp),
        spec=SPEC,
        now=b2.timestamp,
    )
    pos_after = h.managed_positions["p1"]
    assert pos_after.state is PositionMgmtState.BREAKEVEN
    assert pos_after.confirmed_stop == pytest.approx(100.0)


@pytest.mark.integration
def test_s03_position_closed_externally() -> None:
    """Brief §12.3: Position closed externally -> local adopts CLOSED truth."""
    h = _make_harness()
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    h.inject_external_close("p1")
    b = _bar(T0 + timedelta(hours=4), 101.0, 102.0, 100.0, 101.5)
    h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert h.managed_positions["p1"].state is PositionMgmtState.CLOSED
    assert any(sev == "WARNING" for sev, _ in h.alerts)


@pytest.mark.integration
def test_s04_broker_disconnected() -> None:
    """Brief §12.4: Broker disconnected -> UNVERIFIED -> FLATTEN_AND_HALT."""
    h = _make_harness()
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    h.faults.broker_disconnected = True
    b = _bar(T0 + timedelta(hours=4), 101.0, 102.0, 100.0, 101.5)
    resps = h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert any(r.action is EmergencyAction.FLATTEN_AND_HALT for r in resps)
    assert h.entries_halted is True


@pytest.mark.integration
def test_s05_terminal_restarted(tmp_path: Path) -> None:
    """Brief §12.5: Terminal restart -> exact managed state restored from disk."""
    h = _make_harness(tmp_path=tmp_path)
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    before = h.managed_positions["p1"]
    h.simulate_restart()
    assert h.managed_positions["p1"] == before


@pytest.mark.integration
def test_s06_data_feed_stale() -> None:
    """Brief §12.6: Stale feed -> UNVERIFIED, emergency flatten & halt."""
    h = _make_harness()
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    h.faults.feed_stale = True
    b = _bar(T0 + timedelta(hours=4), 101.0, 102.0, 100.0, 101.5)
    resps = h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert any(r.action is EmergencyAction.FLATTEN_AND_HALT for r in resps)
    assert h.entries_halted is True


@pytest.mark.integration
def test_s07_price_gaps_through_stop() -> None:
    """Brief §12.7: Price gaps through stop -> broker closes, local adopts CLOSED."""
    h = _make_harness()
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    gap_bar = _bar(T0 + timedelta(hours=4), 92.0, 93.0, 91.0, 92.5)
    h.step_bar(
        bar=gap_bar,
        closed_bars=(gap_bar,),
        atr=2.0,
        quote=QuoteView(92.5, 92.55, gap_bar.timestamp),
        spec=SPEC,
        now=gap_bar.timestamp,
    )
    assert "p1" not in h.broker_positions
    assert h.managed_positions["p1"].state is PositionMgmtState.CLOSED


@pytest.mark.integration
def test_s08_spread_suddenly_expands() -> None:
    """Brief §12.8: Spread spike -> VolatilityRegimeExitRule closes position."""
    h = _make_harness(faults=FaultInjectionConfig(spread_spike_mult=4.0))
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    b = _bar(T0 + timedelta(hours=4), 101.0, 102.0, 100.5, 101.5)
    h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert h.managed_positions["p1"].state is PositionMgmtState.CLOSED


@pytest.mark.integration
def test_s09_partial_closure_fails() -> None:
    """Brief §12.9: Partial closure fails -> volume unchanged, protection intact."""
    h = _make_harness(
        faults=FaultInjectionConfig(partial_close_fails=True),
        rules=(PartialCloseRule(activation=RMultipleActivation(min_r=1.0)),),
    )
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    b = _bar(T0 + timedelta(hours=4), 100.0, 107.0, 99.5, 106.5)
    h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(106.5, 106.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert h.managed_positions["p1"].confirmed_lots == pytest.approx(0.10)
    assert any(ev.reason_code == "PARTIAL_CLOSE_FAILED" for ev in h.audit_log)


@pytest.mark.integration
def test_s10_internal_vs_broker_state_mismatch_sl_zero() -> None:
    """Brief §12.10: Broker sl=0 -> replace stop, then flatten+halt if rejected."""
    h = _make_harness(faults=FaultInjectionConfig(reject_modify=True))
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    # Broker drops stop to 0.0
    h.inject_broker_stop_override("p1", 0.0)
    b1 = _bar(T0 + timedelta(seconds=2), 101.0, 102.0, 100.5, 101.5)
    r1 = h.step_bar(
        bar=b1,
        closed_bars=(b1,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b1.timestamp),
        spec=SPEC,
        now=b1.timestamp,
    )
    assert r1[0].action is EmergencyAction.REPLACE_STOP

    # Next check: still sl=0 (because reject_modify=True) -> FLATTEN_AND_HALT
    h.faults.reject_modify = False
    b2 = _bar(T0 + timedelta(seconds=5), 101.5, 102.0, 100.5, 101.5)
    r2 = h.step_bar(
        bar=b2,
        closed_bars=(b1, b2),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b2.timestamp),
        spec=SPEC,
        now=b2.timestamp,
    )
    assert r2[0].action is EmergencyAction.FLATTEN_AND_HALT
    assert h.entries_halted is True
    assert "p1" not in h.broker_positions


@pytest.mark.integration
def test_s11_unexpected_position_exposure() -> None:
    """Brief §12.11: Unexpected exposure -> FLATTEN_AND_HALT + CRITICAL alert."""
    h = _make_harness()
    ghost = Position(
        position_id="ghost-99",
        strategy_id="UNKNOWN",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.50,
        entry_price=100.0,
        opened_at=T0,
        stop_price=0.0,
    )
    h.inject_unexpected_position(ghost)
    b = _bar(T0 + timedelta(hours=4), 101.0, 102.0, 100.5, 101.5)
    resps = h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(101.5, 101.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    assert any(r.action is EmergencyAction.FLATTEN_AND_HALT for r in resps)
    assert h.entries_halted is True
    assert "ghost-99" not in h.broker_positions
    assert any(sev == "CRITICAL" for sev, _ in h.alerts)


@pytest.mark.integration
def test_s12_daily_loss_limit_reached() -> None:
    """Brief §12.12: Daily loss limit blocks non-protective mods, allows SL."""
    h = _make_harness(
        faults=FaultInjectionConfig(daily_loss_limit_reached=True),
        rules=(
            BreakEvenRule(
                activation=RMultipleActivation(min_r=1.0), cost_buffered=False
            ),
            PartialCloseRule(
                activation=RMultipleActivation(min_r=1.0), close_fraction=0.5
            ),
            DynamicTargetRule(base_atr_mult=3.0),
        ),
    )
    h.open_position(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=120.0,
        opened_at=T0,
        spec=SPEC,
    )
    b = _bar(T0 + timedelta(hours=4), 100.0, 107.0, 99.5, 106.5)
    h.step_bar(
        bar=b,
        closed_bars=(b,),
        atr=2.0,
        quote=QuoteView(106.5, 106.55, b.timestamp),
        spec=SPEC,
        now=b.timestamp,
    )
    pos = h.managed_positions["p1"]
    # Protective stop move IS allowed even under daily loss limit
    assert pos.confirmed_stop == pytest.approx(100.0)
    # Non-protective partial close and target move are blocked
    assert pos.confirmed_lots == pytest.approx(0.10)
    assert pos.confirmed_target == pytest.approx(120.0)
    assert pos.protection is ProtectionStatus.PROTECTED
