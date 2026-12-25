"""Unit and failure-mode tests for apex.execution."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.config import ExecutionSafetyConfig
from apex.domain import (
    ApexError,
    BrokerError,
    ExecutionInterlockError,
    Fill,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
)
from apex.execution import (
    DefaultOrderManagementSystem,
    ExecutionInterlock,
    JsonOmsStateStore,
    Mt5LiveBrokerAdapter,
    OmsLifecycleState,
    RiskDecisionVerifier,
    compute_risk_decision_signature,
    generate_client_order_id,
    verify_audit_chain,
)
from apex.observability import MetricsRegistry

NOW = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)
SECRET = b"apex-test-risk-authority-hmac-key"


def _make_intent(
    intent_id: str = "int-001",
    *,
    symbol: str = "BTCUSD",
    side: Side = Side.LONG,
    lots: float = 0.10,
    order_type: OrderType = OrderType.MARKET,
    entry: float = 95_000.0,
    stop: float = 94_000.0,
    target: float | None = 97_500.0,
) -> OrderIntent:
    return OrderIntent(
        intent_id=intent_id,
        strategy_id="T09_BTC_H4",
        symbol=symbol,
        side=side,
        order_type=order_type,
        lots=lots,
        entry_price=entry,
        stop_price=stop,
        target_price=target,
        risk_usd=5.0,
        created_at=NOW,
        correlation_id="corr-1",
    )


def _make_decision(
    intent: OrderIntent,
    verifier: RiskDecisionVerifier | None = None,
    *,
    verdict: RiskVerdict = RiskVerdict.APPROVED,
    approved_lots: float | None = None,
    decided_at: datetime = NOW,
    sign: bool = True,
) -> RiskDecision:
    raw = RiskDecision(
        decision_id=f"dec-{intent.intent_id}",
        intent_id=intent.intent_id,
        verdict=verdict,
        decided_at=decided_at,
        reasons=() if verdict is RiskVerdict.APPROVED else ("limit_breached",),
        approved_lots=intent.lots if approved_lots is None else approved_lots,
    )
    if sign and verifier is not None:
        return verifier.sign(intent, raw)
    return raw


class _StubBroker:
    """Controllable broker stub for OMS unit tests."""

    def __init__(
        self,
        *,
        submit_status: OrderStatus = OrderStatus.SUBMITTED,
        raise_on_submit: bool = False,
        immediate_fills: Sequence[Fill] = (),
    ) -> None:
        self.submit_status = submit_status
        self.raise_on_submit = raise_on_submit
        self.immediate_fills = list(immediate_fills)
        self.submitted_orders: list[Order] = []
        self.cancelled_ids: list[str] = []

    def submit_order(self, order: Order) -> Order:
        self.submitted_orders.append(order)
        if self.raise_on_submit:
            msg = "simulated broker transport error"
            raise BrokerError(msg)
        return replace(
            order,
            status=self.submit_status,
            broker_order_id=f"brk-{order.order_id}",
        )

    def cancel_order(self, order_id: str) -> Order:
        self.cancelled_ids.append(order_id)
        orig = next(o for o in self.submitted_orders if o.order_id == order_id)
        return replace(orig, status=OrderStatus.CANCELLED)

    def fetch_fills(self, order_id: str) -> Sequence[Fill]:
        return [f for f in self.immediate_fills if f.order_id == order_id]

    def fetch_open_positions(self) -> Sequence[Position]:
        return ()


@pytest.mark.unit
def test_verifier_accepts_valid_signed_decision() -> None:
    verifier = RiskDecisionVerifier(SECRET)
    intent = _make_intent()
    decision = _make_decision(intent, verifier)
    verifier.verify(intent, decision, now=NOW + timedelta(seconds=10))


@pytest.mark.failure
def test_verifier_rejects_invalid_inputs_and_tampering() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        RiskDecisionVerifier(b"")
    with pytest.raises(ValueError, match="positive"):
        RiskDecisionVerifier(SECRET, max_decision_age_seconds=0.0)
    with pytest.raises(ValueError, match="non-empty"):
        compute_risk_decision_signature(
            _make_intent(),
            _make_decision(_make_intent(), sign=False),
            b"",
        )

    verifier = RiskDecisionVerifier(SECRET, max_decision_age_seconds=60.0)
    intent = _make_intent()

    # Unsigned decision
    unsigned = _make_decision(intent, verifier, sign=False)
    with pytest.raises(RiskVetoError, match="missing authority_signature"):
        verifier.verify(intent, unsigned, now=NOW)

    # Tampered signature
    valid = _make_decision(intent, verifier)
    tampered = replace(valid, authority_signature="0" * 64)
    with pytest.raises(RiskVetoError, match="HMAC-SHA256"):
        verifier.verify(intent, tampered, now=NOW)

    # Rejected verdict
    rejected = _make_decision(intent, verifier, verdict=RiskVerdict.REJECTED)
    with pytest.raises(RiskVetoError, match="limit_breached"):
        verifier.verify(intent, rejected, now=NOW)

    # Mismatched intent_id
    other_intent = _make_intent("int-other")
    with pytest.raises(RiskVetoError, match="mismatch"):
        verifier.verify(other_intent, valid, now=NOW)

    # Approved lots > intent lots
    oversized = _make_decision(intent, verifier, approved_lots=intent.lots * 2.0)
    with pytest.raises(RiskVetoError, match="out of bounds"):
        verifier.verify(intent, oversized, now=NOW)

    # Stale decision
    with pytest.raises(RiskVetoError, match="stale"):
        verifier.verify(intent, valid, now=NOW + timedelta(seconds=120))


@pytest.mark.unit
def test_oms_idempotency_and_full_lifecycle(tmp_path: Path) -> None:
    verifier = RiskDecisionVerifier(SECRET)
    broker = _StubBroker(submit_status=OrderStatus.SUBMITTED)
    store = JsonOmsStateStore(tmp_path / "oms_state.json")
    metrics = MetricsRegistry()
    oms = DefaultOrderManagementSystem(
        broker, verifier, store=store, metrics=metrics, clock=lambda: NOW
    )

    intent = _make_intent("int-lifecycle", lots=0.20)
    decision = _make_decision(intent, verifier)

    order1 = oms.submit_intent(intent, decision)
    assert order1.order_id == generate_client_order_id(intent)
    assert order1.status is OrderStatus.SUBMITTED
    assert oms.get_order(order1.order_id).lifecycle_state is OmsLifecycleState.ACCEPTED
    assert len(oms.list_open_orders()) == 1

    # Idempotent replay does NOT call broker twice
    order2 = oms.submit_intent(intent, decision)
    assert order2.order_id == order1.order_id
    assert len(broker.submitted_orders) == 1

    # Partial fill -> PARTIALLY_FILLED
    f1 = Fill(
        "f-1", order1.order_id, "BTCUSD", Side.LONG, 0.08, 95_010.0, 0.1, 0.2, NOW
    )
    o_part = oms.record_fill(order1.order_id, f1)
    assert o_part.status is OrderStatus.PARTIALLY_FILLED
    tracked = oms.get_order(order1.order_id)
    assert tracked.filled_lots == pytest.approx(0.08)
    assert tracked.remaining_lots == pytest.approx(0.12)
    assert tracked.avg_fill_price == pytest.approx(95_010.0)

    # Duplicate fill_id is ignored idempotently
    oms.record_fill(order1.order_id, f1)
    assert oms.get_order(order1.order_id).filled_lots == pytest.approx(0.08)

    # Second fill completes order -> FILLED
    f2 = Fill(
        "f-2", order1.order_id, "BTCUSD", Side.LONG, 0.12, 95_020.0, 0.15, 0.3, NOW
    )
    o_full = oms.record_fill(order1.order_id, f2)
    assert o_full.status is OrderStatus.FILLED
    assert oms.list_open_orders() == ()
    positions = oms.list_positions()
    assert len(positions) == 1
    assert positions[0].lots == pytest.approx(0.20)
    assert positions[0].entry_price == pytest.approx(
        (0.08 * 95_010 + 0.12 * 95_020) / 0.20
    )

    # Reload from JSON persistence into fresh OMS instance
    reloaded = DefaultOrderManagementSystem(
        broker, verifier, store=store, clock=lambda: NOW
    )
    assert len(reloaded.list_orders()) == 1
    assert len(reloaded.list_positions()) == 1
    assert verify_audit_chain(reloaded.audit_events()) is True

    # Tampering audit chain is detected
    bad_events = list(reloaded.audit_events())
    bad_events[0] = replace(bad_events[0], event_hash="f" * 64)
    assert verify_audit_chain(bad_events) is False


@pytest.mark.unit
def test_oms_cancel_expire_and_position_flip() -> None:
    verifier = RiskDecisionVerifier(SECRET)
    broker = _StubBroker(submit_status=OrderStatus.SUBMITTED)
    oms = DefaultOrderManagementSystem(broker, verifier, clock=lambda: NOW)

    # Cancel flow
    i_cancel = _make_intent("int-cancel", lots=0.05)
    o_cancel = oms.submit_intent(i_cancel, _make_decision(i_cancel, verifier))
    cancelled = oms.cancel_order(o_cancel.order_id, reason="user_request")
    assert cancelled.status is OrderStatus.CANCELLED
    assert (
        oms.get_order(o_cancel.order_id).lifecycle_state is OmsLifecycleState.CANCELLED
    )
    with pytest.raises(ApexError, match="terminal state"):
        oms.cancel_order(o_cancel.order_id)

    # Expire flow
    i_exp = _make_intent("int-expire", lots=0.05)
    o_exp = oms.submit_intent(i_exp, _make_decision(i_exp, verifier))
    expired = oms.expire_order(o_exp.order_id, reason="bar_ttl")
    assert expired.status is OrderStatus.CANCELLED
    assert oms.get_order(o_exp.order_id).lifecycle_state is OmsLifecycleState.EXPIRED
    with pytest.raises(ApexError, match="terminal state"):
        oms.expire_order(o_exp.order_id)

    # Position reduce, flip, and full close
    i_long = _make_intent("int-long", side=Side.LONG, lots=0.10)
    o_long = oms.submit_intent(i_long, _make_decision(i_long, verifier))
    oms.record_fill(
        o_long.order_id,
        Fill(
            "fl-1", o_long.order_id, "BTCUSD", Side.LONG, 0.10, 95_000.0, 0.0, 0.0, NOW
        ),
    )

    i_short_flip = _make_intent("int-short-flip", side=Side.SHORT, lots=0.15)
    o_sf = oms.submit_intent(i_short_flip, _make_decision(i_short_flip, verifier))
    oms.record_fill(
        o_sf.order_id,
        Fill(
            "fs-1", o_sf.order_id, "BTCUSD", Side.SHORT, 0.15, 95_500.0, 0.0, 0.0, NOW
        ),
    )
    pos = oms.list_positions()
    assert len(pos) == 1
    assert pos[0].side is Side.SHORT
    assert pos[0].lots == pytest.approx(0.05)

    i_close = _make_intent("int-close", side=Side.LONG, lots=0.05)
    o_close = oms.submit_intent(i_close, _make_decision(i_close, verifier))
    oms.record_fill(
        o_close.order_id,
        Fill(
            "fc-1", o_close.order_id, "BTCUSD", Side.LONG, 0.05, 95_200.0, 0.0, 0.0, NOW
        ),
    )
    assert oms.list_positions() == ()


@pytest.mark.failure
def test_oms_veto_and_broker_error_fail_closed() -> None:
    verifier = RiskDecisionVerifier(SECRET)
    broker = _StubBroker(raise_on_submit=True)
    oms = DefaultOrderManagementSystem(broker, verifier, clock=lambda: NOW)

    # Risk veto never touches broker
    intent = _make_intent("int-veto")
    bad_dec = _make_decision(intent, verifier, verdict=RiskVerdict.HALTED)
    with pytest.raises(RiskVetoError):
        oms.submit_intent(intent, bad_dec)
    assert len(broker.submitted_orders) == 0
    assert oms.audit_events()[-1].event_type == "ORDER_RISK_VETOED"

    # Broker error transitions order to REJECTED and re-raises
    intent2 = _make_intent("int-brk-err")
    good_dec = _make_decision(intent2, verifier)
    with pytest.raises(BrokerError, match="transport error"):
        oms.submit_intent(intent2, good_dec)
    oid = generate_client_order_id(intent2)
    assert oms.get_order(oid).lifecycle_state is OmsLifecycleState.REJECTED


class _MockReadOnlyBridge:
    def __init__(
        self, *, read_only: bool = True, positions: Sequence[Position] = ()
    ) -> None:
        self._read_only = read_only
        self._positions = tuple(positions)

    @property
    def is_read_only(self) -> bool:
        return self._read_only

    def fetch_open_positions(self) -> Sequence[Position]:
        return self._positions


@pytest.mark.failure
def test_mt5_live_adapter_hard_disabled_and_readonly_defense_in_depth() -> None:
    order = Order(
        "ord-live-1",
        "int-1",
        "dec-1",
        "BTCUSD",
        Side.LONG,
        OrderType.MARKET,
        0.01,
        OrderStatus.PENDING,
        NOW,
    )

    # 1. Default adapter raises ExecutionInterlockError on every mutating path
    default_adapter = Mt5LiveBrokerAdapter()
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        default_adapter.submit_order(order)
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        default_adapter.cancel_order("ord-live-1")
    assert default_adapter.fetch_fills("ord-live-1") == ()
    assert default_adapter.fetch_open_positions() == ()

    # 2. Even if interlock passes, read-only MT5 bridge rejects orders with BrokerError
    authorized_interlock = ExecutionInterlock(
        ExecutionSafetyConfig(
            live_broker_enabled=True,
            owner_authorization_ref="OWNER-TEST-AUTH",
        ),
        has_non_readonly_credentials=True,
    )
    ro_pos = Position("p-1", "s-1", "XAUUSD", Side.LONG, 0.01, 2650.0, NOW, 2620.0)
    ro_adapter = Mt5LiveBrokerAdapter(
        authorized_interlock,
        bridge=_MockReadOnlyBridge(read_only=True, positions=(ro_pos,)),
    )
    assert ro_adapter.interlock is authorized_interlock
    assert len(ro_adapter.fetch_open_positions()) == 1
    with pytest.raises(BrokerError, match="Read-only MT5 bridge"):
        ro_adapter.submit_order(order)
    with pytest.raises(BrokerError, match="Read-only MT5 bridge"):
        ro_adapter.cancel_order("ord-live-1")

    # 3. Even with a writable mock bridge, Wave 2 skeleton raises NotImplementedError
    rw_adapter = Mt5LiveBrokerAdapter(
        authorized_interlock,
        bridge=_MockReadOnlyBridge(read_only=False),
    )
    with pytest.raises(NotImplementedError, match="WP-11"):
        rw_adapter.submit_order(order)
    with pytest.raises(NotImplementedError, match="WP-11"):
        rw_adapter.cancel_order("ord-live-1")
