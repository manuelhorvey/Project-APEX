"""Order Management System (OMS) implementation with risk-decision enforcement.

Translates risk-approved `OrderIntent` objects into idempotently tracked broker
orders, manages full lifecycle transitions, updates local positions, persists
state atomically, and records hash-chained audit events.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from apex.execution.order_audit import OrderAuditLog

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from apex.domain import (
    ApexError,
    BrokerError,
    Fill,
    LedgerEvent,
    Order,
    OrderIntent,
    OrderStatus,
    Position,
    RiskDecision,
    RiskVetoError,
    Side,
)
from apex.execution.interfaces import BrokerAdapter
from apex.execution.store import (
    GENESIS_HASH,
    InMemoryOmsStateStore,
    JsonOmsStateStore,
    OmsSnapshot,
    OmsStateStore,
    build_audit_event,
    verify_audit_chain,
)
from apex.execution.verification import RiskDecisionVerifier
from apex.observability import (
    MetricsRegistry,
    get_correlation_id,
    get_logger,
)

__all__ = [
    "DefaultOrderManagementSystem",
    "FlattenReport",
    "OmsLifecycleState",
    "TrackedOrder",
    "flatten_persisted_oms_positions",
    "generate_client_order_id",
]

_LOGGER = get_logger("apex.execution.oms")


class OmsLifecycleState(StrEnum):
    """Full 7-state OMS order lifecycle (maps onto frozen domain `OrderStatus`)."""

    NEW = "NEW"
    ACCEPTED = "ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


_TERMINAL_STATES: frozenset[OmsLifecycleState] = frozenset(
    {
        OmsLifecycleState.FILLED,
        OmsLifecycleState.CANCELLED,
        OmsLifecycleState.REJECTED,
        OmsLifecycleState.EXPIRED,
    }
)

_LIFECYCLE_TO_DOMAIN: Mapping[OmsLifecycleState, OrderStatus] = MappingProxyType(
    {
        OmsLifecycleState.NEW: OrderStatus.PENDING,
        OmsLifecycleState.ACCEPTED: OrderStatus.SUBMITTED,
        OmsLifecycleState.PARTIALLY_FILLED: OrderStatus.PARTIALLY_FILLED,
        OmsLifecycleState.FILLED: OrderStatus.FILLED,
        OmsLifecycleState.CANCELLED: OrderStatus.CANCELLED,
        OmsLifecycleState.REJECTED: OrderStatus.REJECTED,
        OmsLifecycleState.EXPIRED: OrderStatus.EXPIRED,
    }
)

_DOMAIN_TO_LIFECYCLE: Mapping[OrderStatus, OmsLifecycleState] = MappingProxyType(
    {
        OrderStatus.PENDING: OmsLifecycleState.NEW,
        OrderStatus.SUBMITTED: OmsLifecycleState.ACCEPTED,
        OrderStatus.PARTIALLY_FILLED: OmsLifecycleState.PARTIALLY_FILLED,
        OrderStatus.FILLED: OmsLifecycleState.FILLED,
        OrderStatus.CANCELLED: OmsLifecycleState.CANCELLED,
        OrderStatus.REJECTED: OmsLifecycleState.REJECTED,
    }
)


@dataclass(frozen=True, slots=True)
class TrackedOrder:
    """Rich OMS view of a tracked order, its lifecycle state, and fills."""

    order: Order
    client_order_id: str
    lifecycle_state: OmsLifecycleState
    strategy_id: str
    fills: tuple[Fill, ...] = ()

    @property
    def filled_lots(self) -> float:
        """Total filled lot volume across all recorded fills."""
        return round(sum(f.lots for f in self.fills), 8)

    @property
    def remaining_lots(self) -> float:
        """Remaining unfilled lot volume."""
        return max(0.0, round(self.order.lots - self.filled_lots, 8))

    @property
    def avg_fill_price(self) -> float | None:
        """Volume-weighted average fill price, or None if unfilled."""
        total_lots = self.filled_lots
        if total_lots <= 0.0:
            return None
        weighted = sum(f.fill_price * f.lots for f in self.fills)
        return weighted / total_lots


@dataclass(frozen=True, slots=True)
class FlattenReport:
    """Outcome of flattening persisted simulated OMS positions."""

    positions_flattened: tuple[Position, ...]
    oms_state_path: str
    audit_event_written: bool
    remaining_positions: int


def _lineage_fill(fill: Fill, order: Order) -> Fill:
    """Copy order lineage onto a fill when the broker omitted those fields."""
    if (
        fill.signal_id
        and fill.intent_id
        and fill.risk_decision_id
        and fill.portfolio_weight
    ):
        return fill
    return replace(
        fill,
        signal_id=fill.signal_id or order.signal_id,
        intent_id=fill.intent_id or order.intent_id,
        risk_decision_id=fill.risk_decision_id or order.risk_decision_id,
        portfolio_weight=(
            fill.portfolio_weight if fill.portfolio_weight else order.portfolio_weight
        ),
    )


def generate_client_order_id(intent: OrderIntent) -> str:
    """Derive a deterministic, idempotent client order ID from `intent`."""
    raw = f"{intent.intent_id}|{intent.strategy_id}|{intent.symbol}|{intent.side.value}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"apex-{digest}"


class DefaultOrderManagementSystem:
    """Production Order Management System enforcing verified risk approval.

    Invariants:
    - Refuses any `OrderIntent` without an approved, HMAC-verified `RiskDecision`.
    - Idempotent on `intent.intent_id` (deterministic `client_order_id`).
    - Persists orders, positions, and hash-chained audit events atomically.
    """

    def __init__(
        self,
        broker: BrokerAdapter,
        verifier: RiskDecisionVerifier,
        *,
        store: OmsStateStore | None = None,
        metrics: MetricsRegistry | None = None,
        clock: Callable[[], datetime] | None = None,
        audit_log: OrderAuditLog | None = None,
    ) -> None:
        self._broker = broker
        self._audit_log = audit_log
        self._verifier = verifier
        self._store = store if store is not None else InMemoryOmsStateStore()
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

        snapshot = self._store.load()
        self._orders: dict[str, Order] = {o.order_id: o for o in snapshot.orders}
        self._client_order_ids: dict[str, str] = dict(snapshot.client_order_ids)
        self._intent_to_order_id: dict[str, str] = dict(snapshot.intent_to_order_id)
        self._lifecycle_states: dict[str, OmsLifecycleState] = {
            oid: OmsLifecycleState(state)
            for oid, state in snapshot.lifecycle_states.items()
        }
        self._order_strategy_ids: dict[str, str] = dict(snapshot.order_strategy_ids)
        self._fills_by_order: dict[str, list[Fill]] = {}
        for fill in snapshot.fills:
            self._fills_by_order.setdefault(fill.order_id, []).append(fill)
        self._positions: dict[str, Position] = {
            p.position_id: p for p in snapshot.positions
        }
        self._audit_events: list[LedgerEvent] = list(snapshot.audit_events)

    def submit_intent(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> Order:
        """Validate `decision`, create/route an idempotent order, and persist state."""
        now = self._clock().astimezone(UTC)
        corr_id = intent.correlation_id or get_correlation_id() or ""

        # 1. Fail-closed cryptographic risk verification before touching broker.
        try:
            self._verifier.verify(intent, decision, now=now)
        except RiskVetoError as exc:
            self._metrics.inc("oms.risk_vetoes")
            self._append_audit(
                "ORDER_RISK_VETOED",
                {
                    "intent_id": intent.intent_id,
                    "decision_id": decision.decision_id,
                    "verdict": decision.verdict.value,
                    "reason": str(exc),
                },
                now=now,
                correlation_id=corr_id,
            )
            self._persist()
            _LOGGER.warning(
                "OMS rejected intent due to risk veto",
                extra={"intent_id": intent.intent_id, "reason": str(exc)},
            )
            raise

        # 2. Idempotency: same intent_id returns existing order without re-sending.
        existing_id = self._intent_to_order_id.get(intent.intent_id)
        if existing_id is not None:
            self._metrics.inc("oms.idempotent_replays")
            existing = self._orders[existing_id]
            self._append_audit(
                "ORDER_IDEMPOTENT_REPLAY",
                {"intent_id": intent.intent_id, "order_id": existing.order_id},
                now=now,
                correlation_id=corr_id,
            )
            self._persist()
            return existing

        # 3. Create NEW order with deterministic client_order_id.
        client_order_id = generate_client_order_id(intent)
        new_order = Order(
            order_id=client_order_id,
            intent_id=intent.intent_id,
            risk_decision_id=decision.decision_id,
            symbol=intent.symbol,
            side=intent.side,
            order_type=intent.order_type,
            lots=decision.approved_lots,
            status=OrderStatus.PENDING,
            created_at=now,
            stop_price=intent.stop_price,
            target_price=intent.target_price,
            signal_id=intent.signal_id,
            portfolio_weight=intent.portfolio_weight,
            strategy_id=intent.strategy_id,
        )
        self._orders[new_order.order_id] = new_order
        self._client_order_ids[new_order.order_id] = client_order_id
        self._intent_to_order_id[intent.intent_id] = new_order.order_id
        self._lifecycle_states[new_order.order_id] = OmsLifecycleState.NEW
        self._order_strategy_ids[new_order.order_id] = intent.strategy_id
        self._append_audit(
            "ORDER_CREATED",
            {
                "order_id": new_order.order_id,
                "client_order_id": client_order_id,
                "intent_id": intent.intent_id,
                "risk_decision_id": decision.decision_id,
                "symbol": intent.symbol,
                "side": intent.side.value,
                "lots": new_order.lots,
            },
            now=now,
            correlation_id=corr_id,
        )

        # 4. Route to broker adapter (fail-closed on broker errors).
        try:
            updated = self._broker.submit_order(new_order)
        except BrokerError as exc:
            rejected = replace(new_order, status=OrderStatus.REJECTED)
            self._orders[new_order.order_id] = rejected
            self._lifecycle_states[new_order.order_id] = OmsLifecycleState.REJECTED
            self._metrics.inc("oms.orders.rejected")
            self._append_audit(
                "ORDER_BROKER_ERROR",
                {"order_id": new_order.order_id, "error": str(exc)},
                now=now,
                correlation_id=corr_id,
            )
            self._persist()
            raise

        self._orders[new_order.order_id] = updated
        lifecycle = _DOMAIN_TO_LIFECYCLE[updated.status]
        self._lifecycle_states[new_order.order_id] = lifecycle
        self._metrics.inc("oms.orders.submitted")
        if lifecycle is OmsLifecycleState.REJECTED:
            self._metrics.inc("oms.orders.rejected")

        self._append_audit(
            f"ORDER_{lifecycle.value}",
            {
                "order_id": updated.order_id,
                "broker_order_id": updated.broker_order_id,
                "status": updated.status.value,
            },
            now=now,
            correlation_id=corr_id,
        )

        # 5. Pull any immediate fills produced synchronously by the adapter.
        fills = self._broker.fetch_fills(updated.order_id)
        for fill in fills:
            self._apply_fill_internal(
                updated.order_id, fill, now=now, correlation_id=corr_id
            )

        self._persist()
        return self._orders[updated.order_id]

    def record_fill(self, order_id: str, fill: Fill) -> Order:
        """Record an execution fill against `order_id` and update positions."""
        if order_id not in self._orders:
            msg = f"Unknown order_id: {order_id!r}"
            raise ApexError(msg)
        if fill.order_id != order_id:
            msg = f"Fill order_id {fill.order_id!r} does not match {order_id!r}"
            raise ApexError(msg)
        now = self._clock().astimezone(UTC)
        corr_id = get_correlation_id() or ""
        self._apply_fill_internal(order_id, fill, now=now, correlation_id=corr_id)
        self._persist()
        return self._orders[order_id]

    def cancel_order(self, order_id: str, *, reason: str = "requested") -> Order:
        """Cancel an open order through the broker adapter."""
        self._require_order(order_id)
        state = self._lifecycle_states[order_id]
        if state in _TERMINAL_STATES:
            msg = f"Cannot cancel order {order_id!r} in terminal state {state.value}"
            raise ApexError(msg)

        now = self._clock().astimezone(UTC)
        corr_id = get_correlation_id() or ""
        cancelled = self._broker.cancel_order(order_id)
        if cancelled.status is not OrderStatus.CANCELLED:
            cancelled = replace(cancelled, status=OrderStatus.CANCELLED)

        self._orders[order_id] = cancelled
        self._lifecycle_states[order_id] = OmsLifecycleState.CANCELLED
        self._metrics.inc("oms.orders.cancelled")
        self._append_audit(
            "ORDER_CANCELLED",
            {"order_id": order_id, "reason": reason},
            now=now,
            correlation_id=corr_id,
        )
        self._persist()
        return cancelled

    def expire_order(self, order_id: str, *, reason: str = "ttl_expired") -> Order:
        """Transition a non-terminal order to EXPIRED (domain status: EXPIRED)."""
        order = self._require_order(order_id)
        state = self._lifecycle_states[order_id]
        if state in _TERMINAL_STATES:
            msg = f"Cannot expire order {order_id!r} in terminal state {state.value}"
            raise ApexError(msg)

        now = self._clock().astimezone(UTC)
        corr_id = get_correlation_id() or ""
        # Notify broker to cancel any resting order if accepted/partially filled.
        if state in (OmsLifecycleState.ACCEPTED, OmsLifecycleState.PARTIALLY_FILLED):
            self._broker.cancel_order(order_id)

        expired = replace(order, status=_LIFECYCLE_TO_DOMAIN[OmsLifecycleState.EXPIRED])
        self._orders[order_id] = expired
        self._lifecycle_states[order_id] = OmsLifecycleState.EXPIRED
        self._metrics.inc("oms.orders.expired")
        self._append_audit(
            "ORDER_EXPIRED",
            {"order_id": order_id, "reason": reason},
            now=now,
            correlation_id=corr_id,
        )
        self._persist()
        return expired

    def get_order(self, order_id: str) -> TrackedOrder:
        """Return full `TrackedOrder` metadata for `order_id`."""
        order = self._require_order(order_id)
        return TrackedOrder(
            order=order,
            client_order_id=self._client_order_ids[order_id],
            lifecycle_state=self._lifecycle_states[order_id],
            strategy_id=self._order_strategy_ids.get(order_id, ""),
            fills=tuple(self._fills_by_order.get(order_id, ())),
        )

    def list_orders(self) -> tuple[Order, ...]:
        """Return all tracked orders."""
        return tuple(self._orders.values())

    def list_open_orders(self) -> tuple[Order, ...]:
        """Return orders currently in non-terminal lifecycle states."""
        return tuple(
            order
            for oid, order in self._orders.items()
            if self._lifecycle_states[oid] not in _TERMINAL_STATES
        )

    def list_positions(self) -> tuple[Position, ...]:
        """Return all currently open local positions."""
        return tuple(self._positions.values())

    def flatten_all_positions(
        self, *, reason: str = "kill_switch_flatten"
    ) -> tuple[Position, ...]:
        """Close every local OMS position and append a hash-chained audit event."""
        flattened = tuple(self._positions.values())
        if not flattened:
            return ()
        now = self._clock().astimezone(UTC)
        self._positions.clear()
        self._append_audit(
            "POSITIONS_FLATTENED",
            {
                "reason": reason,
                "positions_flattened": len(flattened),
                "position_ids": [pos.position_id for pos in flattened],
                "symbols": [pos.symbol for pos in flattened],
            },
            now=now,
            correlation_id=get_correlation_id() or "",
        )
        self._metrics.inc("oms.positions.flattened", len(flattened))
        self._persist()
        return flattened

    def audit_events(self) -> tuple[LedgerEvent, ...]:
        """Return the immutable hash-chained OMS audit ledger."""
        return tuple(self._audit_events)

    def _require_order(self, order_id: str) -> Order:
        if order_id not in self._orders:
            msg = f"Unknown order_id: {order_id!r}"
            raise ApexError(msg)
        return self._orders[order_id]

    def _apply_fill_internal(
        self,
        order_id: str,
        fill: Fill,
        *,
        now: datetime,
        correlation_id: str,
    ) -> None:
        existing_fills = self._fills_by_order.setdefault(order_id, [])
        if any(f.fill_id == fill.fill_id for f in existing_fills):
            return
        if fill.lots <= 0.0:
            msg = f"Fill {fill.fill_id!r} lots must be positive, got {fill.lots}"
            raise ApexError(msg)

        order = self._orders[order_id]
        fill = _lineage_fill(fill, order)
        existing_fills.append(fill)
        total_filled = round(sum(f.lots for f in existing_fills), 8)
        if total_filled >= order.lots - 1e-9:
            new_state = OmsLifecycleState.FILLED
            self._metrics.inc("oms.orders.filled")
        else:
            new_state = OmsLifecycleState.PARTIALLY_FILLED
            self._metrics.inc("oms.orders.partially_filled")

        updated_order = replace(order, status=_LIFECYCLE_TO_DOMAIN[new_state])
        self._orders[order_id] = updated_order
        self._lifecycle_states[order_id] = new_state

        self._update_position_from_fill(
            order=updated_order,
            strategy_id=self._order_strategy_ids.get(order_id, ""),
            fill=fill,
        )
        self._append_audit(
            "ORDER_FILL",
            {
                "order_id": order_id,
                "fill_id": fill.fill_id,
                "symbol": fill.symbol,
                "side": fill.side.value,
                "lots": fill.lots,
                "fill_price": fill.fill_price,
                "commission_usd": fill.commission_usd,
                "slippage_usd": fill.slippage_usd,
                "lifecycle_state": new_state.value,
            },
            now=now,
            correlation_id=correlation_id,
        )

    def _update_position_from_fill(
        self,
        *,
        order: Order,
        strategy_id: str,
        fill: Fill,
    ) -> None:
        pos_key = f"{strategy_id}:{fill.symbol}" if strategy_id else fill.symbol
        existing = self._positions.get(pos_key)
        stop_price = (
            order.stop_price if order.stop_price is not None else fill.fill_price
        )

        if existing is None:
            self._positions[pos_key] = Position(
                position_id=pos_key,
                strategy_id=strategy_id,
                symbol=fill.symbol,
                side=fill.side,
                lots=round(fill.lots, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
                signal_id=fill.signal_id or order.signal_id,
                intent_id=fill.intent_id or order.intent_id,
                risk_decision_id=fill.risk_decision_id or order.risk_decision_id,
                fill_id=fill.fill_id,
                portfolio_weight=fill.portfolio_weight or order.portfolio_weight,
            )
            return

        if existing.side is fill.side:
            new_lots = round(existing.lots + fill.lots, 8)
            avg_price = (
                existing.entry_price * existing.lots + fill.fill_price * fill.lots
            ) / new_lots
            self._positions[pos_key] = replace(
                existing,
                lots=new_lots,
                entry_price=avg_price,
                stop_price=stop_price,
                target_price=order.target_price
                if order.target_price is not None
                else existing.target_price,
            )
            return

        # Opposite side fill: reduce, close, or flip position.
        diff = round(existing.lots - fill.lots, 8)
        if abs(diff) <= 1e-9:
            del self._positions[pos_key]
        elif diff > 0.0:
            self._positions[pos_key] = replace(existing, lots=diff)
        else:
            flipped_side = Side.LONG if fill.side is Side.LONG else Side.SHORT
            self._positions[pos_key] = Position(
                position_id=pos_key,
                strategy_id=strategy_id,
                symbol=fill.symbol,
                side=flipped_side,
                lots=round(-diff, 8),
                entry_price=fill.fill_price,
                opened_at=fill.filled_at,
                stop_price=stop_price,
                target_price=order.target_price,
                signal_id=fill.signal_id or order.signal_id,
                intent_id=fill.intent_id or order.intent_id,
                risk_decision_id=fill.risk_decision_id or order.risk_decision_id,
                fill_id=fill.fill_id,
                portfolio_weight=fill.portfolio_weight or order.portfolio_weight,
            )

    def _append_audit(
        self,
        event_type: str,
        payload: Mapping[str, object],
        *,
        now: datetime,
        correlation_id: str,
    ) -> None:
        prev_hash = (
            self._audit_events[-1].event_hash if self._audit_events else GENESIS_HASH
        )
        event = build_audit_event(
            sequence=len(self._audit_events),
            event_type=event_type,
            timestamp=now,
            payload=payload,
            prev_hash=prev_hash,
            correlation_id=correlation_id,
        )
        self._audit_events.append(event)
        if self._audit_log is not None:
            self._audit_log.append(
                event.event_type,
                {
                    "oms_sequence": event.sequence,
                    "oms_event_hash": event.event_hash,
                    **dict(event.payload),
                },
                source="oms",
                correlation_id=correlation_id,
            )

    def _persist(self) -> None:
        all_fills = tuple(
            fill for fills in self._fills_by_order.values() for fill in fills
        )
        snapshot = OmsSnapshot(
            orders=tuple(self._orders.values()),
            client_order_ids=MappingProxyType(dict(self._client_order_ids)),
            intent_to_order_id=MappingProxyType(dict(self._intent_to_order_id)),
            lifecycle_states=MappingProxyType(
                {oid: st.value for oid, st in self._lifecycle_states.items()}
            ),
            order_strategy_ids=MappingProxyType(dict(self._order_strategy_ids)),
            fills=all_fills,
            positions=tuple(self._positions.values()),
            audit_events=tuple(self._audit_events),
        )
        self._store.save(snapshot)


def flatten_persisted_oms_positions(
    oms_state_path: Path,
    *,
    reason: str,
    actor: str = "cli",
) -> FlattenReport:
    """Flatten positions recorded in a JSON OMS state file and persist the audit.

    Fail-closed: a corrupt or tampered OMS snapshot raises `ApexError` and is
    left unmodified.
    """
    path = Path(oms_state_path)
    if not path.exists():
        return FlattenReport(
            positions_flattened=(),
            oms_state_path=str(path),
            audit_event_written=False,
            remaining_positions=0,
        )

    store = JsonOmsStateStore(path)
    try:
        snapshot = store.load()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        msg = f"OMS state unreadable; flatten refused (fail-closed): {exc}"
        raise ApexError(msg) from exc

    if snapshot.audit_events and not verify_audit_chain(snapshot.audit_events):
        msg = f"OMS audit chain invalid at {path}; flatten refused (fail-closed)"
        raise ApexError(msg)

    flattened = snapshot.positions
    if not flattened:
        return FlattenReport(
            positions_flattened=(),
            oms_state_path=str(path),
            audit_event_written=False,
            remaining_positions=0,
        )

    now = datetime.now(UTC)
    prev_hash = (
        snapshot.audit_events[-1].event_hash if snapshot.audit_events else GENESIS_HASH
    )
    event = build_audit_event(
        sequence=len(snapshot.audit_events),
        event_type="POSITIONS_FLATTENED",
        timestamp=now,
        payload={
            "reason": reason,
            "actor": actor,
            "positions_flattened": len(flattened),
            "position_ids": [pos.position_id for pos in flattened],
            "symbols": [pos.symbol for pos in flattened],
        },
        prev_hash=prev_hash,
    )
    store.save(
        OmsSnapshot(
            orders=snapshot.orders,
            client_order_ids=snapshot.client_order_ids,
            intent_to_order_id=snapshot.intent_to_order_id,
            lifecycle_states=snapshot.lifecycle_states,
            order_strategy_ids=snapshot.order_strategy_ids,
            fills=snapshot.fills,
            positions=(),
            audit_events=(*snapshot.audit_events, event),
        )
    )
    reloaded = store.load()
    if reloaded.positions:
        msg = f"OMS flatten failed to clear positions in {path}"
        raise ApexError(msg)
    return FlattenReport(
        positions_flattened=flattened,
        oms_state_path=str(path),
        audit_event_written=True,
        remaining_positions=len(reloaded.positions),
    )
