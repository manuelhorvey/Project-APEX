"""Unit tests for PositionStateMachine, PositionStateStore, and protection."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.domain import Bar, RiskVerdict, Side, Timeframe
from apex.trade_management import (
    BrokerPositionView,
    BrokerSpecView,
    EmergencyAction,
    EmergencyConfig,
    EmergencyProtectionController,
    ManagementAction,
    ManagementProposal,
    ModificationRiskGate,
    PositionMgmtState,
    PositionStateMachine,
    PositionStateStore,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    QuoteView,
    StateCorruptionError,
    make_proposal_id,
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


@pytest.mark.unit
def test_state_machine_full_lifecycle_and_persistence(tmp_path: Path) -> None:
    sm = PositionStateMachine()
    pos, open_ev = sm.create_initial(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=115.0,
        opened_at=T0,
        accrued_cost_price=0.20,
    )
    assert pos.state is PositionMgmtState.PENDING_PROTECTION
    assert open_ev.event_type == "TM_POSITION_OPENED"

    # Confirm initial protection -> OPEN_INITIAL
    b1 = BrokerPositionView("p1", "XAUUSD", Side.LONG, 0.10, 100.0, 95.0, 115.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, b1, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    assert pos.state is PositionMgmtState.OPEN_INITIAL
    assert pos.confirmed_stop == 95.0

    # Causal bar extremes update
    bar = Bar(
        "XAUUSD", Timeframe.H4, T0 + timedelta(hours=4), 100.0, 108.0, 99.0, 107.0
    )
    pos = sm.update_bar_extremes(pos, bar)
    assert pos.bars_held == 1 and pos.mfe_r == pytest.approx(1.6)

    # Confirm BE -> BREAKEVEN
    b2 = BrokerPositionView(
        "p1", "XAUUSD", Side.LONG, 0.10, 100.0, 100.20, 115.0, T0 + timedelta(hours=4)
    )
    pos, _ = sm.on_broker_snapshot(
        pos, b2, ProtectionStatus.PROTECTED, T0 + timedelta(hours=4), tick_size=0.01
    )
    assert pos.state is PositionMgmtState.BREAKEVEN

    # Confirm trail beyond BE -> TRAILING
    b3 = BrokerPositionView(
        "p1", "XAUUSD", Side.LONG, 0.10, 100.0, 104.0, 115.0, T0 + timedelta(hours=8)
    )
    pos, _ = sm.on_broker_snapshot(
        pos, b3, ProtectionStatus.PROTECTED, T0 + timedelta(hours=8), tick_size=0.01
    )
    assert pos.state is PositionMgmtState.TRAILING

    # Confirm partial close -> PARTIAL_TAKEN
    b4 = BrokerPositionView(
        "p1", "XAUUSD", Side.LONG, 0.05, 100.0, 104.0, 115.0, T0 + timedelta(hours=12)
    )
    pos, _ = sm.on_broker_snapshot(
        pos, b4, ProtectionStatus.PROTECTED, T0 + timedelta(hours=12), tick_size=0.01
    )
    assert pos.state is PositionMgmtState.PARTIAL_TAKEN
    assert pos.partials_done == 1 and pos.confirmed_lots == pytest.approx(0.05)

    # Persist & reload with integrity check
    store = PositionStateStore(tmp_path / "tm_state.json")
    digest = store.save({"p1": pos})
    assert len(digest) == 64
    reloaded = store.load()
    assert reloaded["p1"] == pos

    # Tamper detection
    raw = json.loads((tmp_path / "tm_state.json").read_text(encoding="utf-8"))
    raw["positions"]["p1"]["confirmed_stop"] = 50.0
    (tmp_path / "tm_state.json").write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(StateCorruptionError):
        store.load()


@pytest.mark.unit
def test_protection_verifier_sl_zero_gap_and_emergency_default() -> None:
    sm = PositionStateMachine()
    verifier = ProtectionVerifierAdapter()
    ctrl = EmergencyProtectionController(
        config=EmergencyConfig(max_replace_attempts=2, replace_timeout_seconds=15.0),
        state_machine=sm,
    )
    pos, _ = sm.create_initial(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=115.0,
        opened_at=T0,
    )
    # Broker reports sl=0.0 -> MUST be classified UNPROTECTED (reconciler gap closed)
    b_zero = BrokerPositionView("p1", "XAUUSD", Side.LONG, 0.10, 100.0, 0.0, 115.0, T0)
    status = verifier.verify_position(pos, b_zero, spec=SPEC)
    assert status is ProtectionStatus.UNPROTECTED

    # Attempt 1 -> REPLACE_STOP
    r1 = ctrl.handle_position_protection(
        pos, b_zero, status, now=T0 + timedelta(seconds=1), tick_size=0.01
    )
    assert r1.action is EmergencyAction.REPLACE_STOP
    assert r1.proposal is not None and r1.proposal.requested_stop == 95.0
    assert not r1.halt_new_entries
    assert r1.position is not None

    # Attempt 2 -> REPLACE_STOP
    r2 = ctrl.handle_position_protection(
        r1.position, b_zero, status, now=T0 + timedelta(seconds=5), tick_size=0.01
    )
    assert r2.action is EmergencyAction.REPLACE_STOP
    assert r2.position is not None

    # Attempt 3 (exhausted) -> FLATTEN_AND_HALT
    r3 = ctrl.handle_position_protection(
        r2.position, b_zero, status, now=T0 + timedelta(seconds=8), tick_size=0.01
    )
    assert r3.action is EmergencyAction.FLATTEN_AND_HALT
    assert r3.halt_new_entries is True
    assert r3.proposal is not None and r3.proposal.action is ManagementAction.CLOSE
    assert r3.alert_severity == "CRITICAL"


@pytest.mark.unit
def test_modification_risk_gate_signatures_idempotency_and_rules() -> None:
    gate = ModificationRiskGate(max_proposal_age_seconds=300.0)
    sm = PositionStateMachine()
    pos, _ = sm.create_initial(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        lots=0.10,
        entry_price=100.0,
        initial_stop=95.0,
        initial_target=115.0,
        opened_at=T0,
    )
    b1 = BrokerPositionView("p1", "XAUUSD", Side.LONG, 0.10, 100.0, 95.0, 115.0, T0)
    pos, _ = sm.on_broker_snapshot(
        pos, b1, ProtectionStatus.PROTECTED, T0, tick_size=0.01
    )
    q = QuoteView(bid=108.0, ask=108.05, ts=T0 + timedelta(seconds=30))

    # Profit-side stop IS approved (unlike entry validation)
    pid = make_proposal_id(
        position_id="p1",
        decided_at=T0,
        rule_id="be",
        action=ManagementAction.MOVE_STOP,
        requested_stop=102.0,
        requested_target=None,
        close_lots=None,
    )
    prop = ManagementProposal(
        proposal_id=pid,
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        action=ManagementAction.MOVE_STOP,
        requested_stop=102.0,
        requested_target=None,
        close_lots=None,
        reason_code="TRAIL",
        rule_id="be",
        policy_id="pol",
        policy_version="1.0.0",
        decided_at=T0,
        based_on_confirmed_stop=95.0,
    )
    dec = gate.evaluate_modification(prop, pos, q, SPEC, T0 + timedelta(seconds=30))
    assert dec.is_approved and gate.verify_signature(dec)

    # Duplicate proposal returns identical cached decision
    dec_dup = gate.evaluate_modification(prop, pos, q, SPEC, T0 + timedelta(seconds=40))
    assert dec_dup == dec

    # Stop loosening rejected
    bad_prop = ManagementProposal(
        proposal_id="bad-loosen",
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        action=ManagementAction.MOVE_STOP,
        requested_stop=90.0,
        requested_target=None,
        close_lots=None,
        reason_code="BAD",
        rule_id="bad",
        policy_id="pol",
        policy_version="1.0.0",
        decided_at=T0,
        based_on_confirmed_stop=95.0,
    )
    bad_dec = gate.evaluate_modification(
        bad_prop, pos, q, SPEC, T0 + timedelta(seconds=30)
    )
    assert bad_dec.verdict is RiskVerdict.REJECTED

    # Stale proposal rejected
    stale_prop = ManagementProposal(
        proposal_id="stale-1",
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        action=ManagementAction.MOVE_STOP,
        requested_stop=101.0,
        requested_target=None,
        close_lots=None,
        reason_code="STALE",
        rule_id="r",
        policy_id="pol",
        policy_version="1.0.0",
        decided_at=T0,
        based_on_confirmed_stop=95.0,
    )
    stale_dec = gate.evaluate_modification(
        stale_prop, pos, q, SPEC, T0 + timedelta(seconds=999)
    )
    assert stale_dec.verdict is RiskVerdict.REJECTED
    assert "STALE_PROPOSAL" in stale_dec.reasons
