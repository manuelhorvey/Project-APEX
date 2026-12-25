"""Unit and failure-mode tests for apex.reconciliation with fabricated mismatches."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from apex.domain import (
    Order,
    OrderStatus,
    OrderType,
    Position,
    ReconciliationError,
    Side,
)
from apex.observability import AlertDispatcher, AlertEvent, MetricsRegistry
from apex.reconciliation import (
    BrokerStateSnapshot,
    DefaultReconciler,
    DiscrepancySeverity,
    ReconciliationAction,
    ReconciliationThresholds,
    StaticBrokerSnapshotProvider,
)
from apex.risk import KillSwitchState

NOW = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)


class _RecordingAlertHook:
    def __init__(self) -> None:
        self.events: list[AlertEvent] = []

    def send(self, event: AlertEvent) -> None:
        self.events.append(event)


class _RecordingKillSwitch:
    def __init__(self) -> None:
        self.halted_reasons: list[str] = []

    def status(self) -> KillSwitchState:
        return KillSwitchState(bool(self.halted_reasons), "", NOW)

    def halt_all(self, reason: str) -> KillSwitchState:
        self.halted_reasons.append(reason)
        return KillSwitchState(True, reason, NOW)

    def release(self, reason: str) -> KillSwitchState:
        self.halted_reasons.clear()
        return KillSwitchState(False, reason, NOW)

    def suspend_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        return KillSwitchState(False, reason, NOW, frozenset({strategy_id}))

    def resume_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        return KillSwitchState(False, reason, NOW)


def _pos(
    symbol: str = "BTCUSD",
    side: Side = Side.LONG,
    lots: float = 0.10,
    entry: float = 95_000.0,
    stop: float = 93_000.0,
    strategy_id: str = "T09",
) -> Position:
    return Position(
        position_id=f"{strategy_id}:{symbol}",
        strategy_id=strategy_id,
        symbol=symbol,
        side=side,
        lots=lots,
        entry_price=entry,
        opened_at=NOW,
        stop_price=stop,
    )


def _ord(
    order_id: str = "ord-1",
    symbol: str = "XAUUSD",
    lots: float = 0.05,
    status: OrderStatus = OrderStatus.SUBMITTED,
) -> Order:
    return Order(
        order_id=order_id,
        intent_id="int-1",
        risk_decision_id="dec-1",
        symbol=symbol,
        side=Side.LONG,
        order_type=OrderType.LIMIT,
        lots=lots,
        status=status,
        created_at=NOW,
    )


@pytest.mark.unit
def test_reconciler_clean_state_produces_no_action() -> None:
    reconciler = DefaultReconciler(clock=lambda: NOW)
    p = _pos()
    o = _ord()
    report = reconciler.reconcile([p], [p], [o], [o], 500.0, 500.0)
    assert report.is_clean is True
    assert report.discrepancies == ()
    outcome = reconciler.evaluate_report(report)
    assert outcome.action is ReconciliationAction.NONE
    assert outcome.should_halt is False


@pytest.mark.failure
def test_reconciler_detects_fabricated_position_mismatches_and_halts() -> None:
    hook = _RecordingAlertHook()
    dispatcher = AlertDispatcher([hook])
    ks = _RecordingKillSwitch()
    metrics = MetricsRegistry()
    reconciler = DefaultReconciler(
        alert_dispatcher=dispatcher,
        kill_switch=ks,
        metrics=metrics,
        clock=lambda: NOW,
    )

    # 1. Ghost broker position (e.g. external manual trade on broker)
    r_ghost = reconciler.reconcile([], [_pos("XAUUSD", lots=1.5)], [], [], 500.0, 500.0)
    assert r_ghost.is_clean is False
    assert r_ghost.discrepancies[0].code == "GHOST_BROKER_POSITION"
    assert r_ghost.discrepancies[0].severity is DiscrepancySeverity.CRITICAL
    out = reconciler.evaluate_report(r_ghost)
    assert out.should_halt is True
    assert len(ks.halted_reasons) == 1
    assert len(hook.events) == 1

    # 2. Missing broker position + raise_on_halt
    r_missing = reconciler.reconcile([_pos("BTCUSD")], [], [], [], 500.0, 500.0)
    assert r_missing.discrepancies[0].code == "MISSING_BROKER_POSITION"
    with pytest.raises(ReconciliationError, match="MISSING_BROKER_POSITION"):
        reconciler.evaluate_report(r_missing, raise_on_halt=True)

    # 3. Side mismatch
    r_side = reconciler.reconcile(
        [_pos("BTCUSD", side=Side.LONG)],
        [_pos("BTCUSD", side=Side.SHORT)],
        [],
        [],
        500.0,
        500.0,
    )
    assert r_side.discrepancies[0].code == "POSITION_SIDE_MISMATCH"

    # 4. Lot size mismatch + price drift + stop mismatch
    r_size = reconciler.reconcile(
        [_pos("BTCUSD", lots=0.10, entry=95_000.0, stop=93_000.0)],
        [_pos("BTCUSD", lots=0.20, entry=96_000.0, stop=91_000.0)],
        [],
        [],
        500.0,
        500.0,
    )
    codes = {d.code for d in r_size.discrepancies}
    assert {
        "POSITION_SIZE_MISMATCH",
        "POSITION_PRICE_DRIFT",
        "POSITION_STOP_MISMATCH",
    } <= codes


@pytest.mark.failure
@pytest.mark.parametrize("broker_stop", [0.0, -1.0, float("nan")])
def test_reconciler_flags_broker_sl_zero_as_unprotected_and_halts(
    broker_stop: float,
) -> None:
    hook = _RecordingAlertHook()
    dispatcher = AlertDispatcher([hook])
    ks = _RecordingKillSwitch()
    reconciler = DefaultReconciler(
        alert_dispatcher=dispatcher,
        kill_switch=ks,
        clock=lambda: NOW,
    )
    local = _pos(stop=93_000.0)
    broker = replace(local, stop_price=broker_stop)
    report = reconciler.reconcile([local], [broker], [], [], 500.0, 500.0)
    codes = {d.code for d in report.discrepancies}
    assert "UNPROTECTED_POSITION" in codes
    unprotected = next(
        d for d in report.discrepancies if d.code == "UNPROTECTED_POSITION"
    )
    assert unprotected.severity is DiscrepancySeverity.CRITICAL
    assert report.is_clean is False
    outcome = reconciler.evaluate_report(report)
    assert outcome.should_halt is True
    assert ks.halted_reasons
    assert hook.events


@pytest.mark.failure
def test_reconciler_flags_local_missing_stop_as_unprotected() -> None:
    reconciler = DefaultReconciler(clock=lambda: NOW)
    local = _pos(stop=0.0)
    broker = _pos(stop=93_000.0)
    report = reconciler.reconcile([local], [broker], [], [], 500.0, 500.0)
    unprotected = [d for d in report.discrepancies if d.code == "UNPROTECTED_POSITION"]
    assert unprotected
    assert all(d.severity is DiscrepancySeverity.CRITICAL for d in unprotected)
    outcome = reconciler.evaluate_report(report)
    assert outcome.should_halt is True


@pytest.mark.failure
def test_reconciler_detects_order_and_equity_mismatches() -> None:
    reconciler = DefaultReconciler(
        thresholds=ReconciliationThresholds(halt_on_critical=False),
        clock=lambda: NOW,
    )

    r_orders = reconciler.reconcile(
        [],
        [],
        [
            _ord("ord-missing", status=OrderStatus.SUBMITTED),
            _ord("ord-pending", status=OrderStatus.PENDING),
            _ord("ord-diff", lots=0.05, status=OrderStatus.SUBMITTED),
        ],
        [
            _ord("ord-ghost"),
            replace(_ord("ord-diff", lots=0.08, status=OrderStatus.PARTIALLY_FILLED)),
        ],
        local_equity_usd=500.0,
        broker_equity_usd=450.0,  # 10% critical equity drift
    )
    codes = {d.code for d in r_orders.discrepancies}
    assert {
        "UNKNOWN_BROKER_ORDER",
        "MISSING_BROKER_ORDER",
        "ORDER_SIZE_MISMATCH",
        "ORDER_STATUS_MISMATCH",
        "EQUITY_DRIFT_CRITICAL",
    } <= codes
    # halt_on_critical=False downgrades action to ALERT
    out = reconciler.evaluate_report(r_orders)
    assert out.action is ReconciliationAction.ALERT
    assert out.should_halt is False

    # Warning and Info equity drift tiers
    r_warn = reconciler.reconcile([], [], [], [], 500.0, 492.0)
    assert r_warn.discrepancies[0].code == "EQUITY_DRIFT_WARNING"
    assert r_warn.discrepancies[0].severity is DiscrepancySeverity.WARNING

    r_info = reconciler.reconcile([], [], [], [], 500.0, 499.0)
    assert r_info.is_clean is True  # INFO alone does not fail cleanliness
    assert r_info.discrepancies[0].code == "EQUITY_DRIFT_INFO"

    # Static snapshot provider
    snap = BrokerStateSnapshot(NOW, (_pos(),), (), 500.0, 500.0, source="static")
    prov = StaticBrokerSnapshotProvider(snap)
    assert prov.fetch_snapshot() == snap
