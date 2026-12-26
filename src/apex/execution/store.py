"""Durable OMS state persistence and hash-chained audit ledger."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from apex.domain import (
    Fill,
    LedgerEvent,
    Order,
    OrderStatus,
    OrderType,
    Position,
    Side,
)

__all__ = [
    "InMemoryOmsStateStore",
    "JsonOmsStateStore",
    "OmsSnapshot",
    "OmsStateStore",
    "build_audit_event",
    "verify_audit_chain",
]

GENESIS_HASH = "0" * 64


def _compute_event_hash(
    sequence: int,
    event_type: str,
    timestamp: datetime,
    payload: Mapping[str, object],
    prev_hash: str,
    correlation_id: str,
) -> str:
    canonical = json.dumps(
        {
            "sequence": sequence,
            "event_type": event_type,
            "timestamp": timestamp.astimezone(UTC).isoformat(),
            "payload": dict(payload),
            "prev_hash": prev_hash,
            "correlation_id": correlation_id,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def build_audit_event(
    *,
    sequence: int,
    event_type: str,
    timestamp: datetime,
    payload: Mapping[str, object],
    prev_hash: str,
    correlation_id: str = "",
) -> LedgerEvent:
    """Create a hash-chained immutable `LedgerEvent`."""
    frozen_payload: Mapping[str, object] = MappingProxyType(dict(payload))
    event_hash = _compute_event_hash(
        sequence=sequence,
        event_type=event_type,
        timestamp=timestamp,
        payload=frozen_payload,
        prev_hash=prev_hash,
        correlation_id=correlation_id,
    )
    return LedgerEvent(
        sequence=sequence,
        event_type=event_type,
        timestamp=timestamp.astimezone(UTC),
        payload=frozen_payload,
        prev_hash=prev_hash,
        event_hash=event_hash,
        correlation_id=correlation_id,
    )


def verify_audit_chain(events: Sequence[LedgerEvent]) -> bool:
    """Verify sequential numbering and SHA-256 hash linkage of `events`."""
    prev = GENESIS_HASH
    for idx, evt in enumerate(events):
        if evt.sequence != idx:
            return False
        if evt.prev_hash != prev:
            return False
        expected = _compute_event_hash(
            sequence=evt.sequence,
            event_type=evt.event_type,
            timestamp=evt.timestamp,
            payload=evt.payload,
            prev_hash=evt.prev_hash,
            correlation_id=evt.correlation_id,
        )
        if evt.event_hash != expected:
            return False
        prev = evt.event_hash
    return True


@dataclass(frozen=True, slots=True)
class OmsSnapshot:
    """Serializable point-in-time snapshot of OMS state."""

    orders: tuple[Order, ...] = ()
    client_order_ids: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    intent_to_order_id: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    lifecycle_states: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    order_strategy_ids: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )
    fills: tuple[Fill, ...] = ()
    positions: tuple[Position, ...] = ()
    audit_events: tuple[LedgerEvent, ...] = ()


class OmsStateStore(Protocol):
    """Atomic persistence contract for OMS orders, positions, and audit events."""

    def load(self) -> OmsSnapshot:
        """Load persisted OMS state (empty snapshot if uninitialized)."""
        ...

    def save(self, snapshot: OmsSnapshot) -> None:
        """Atomically persist `snapshot`."""
        ...


class InMemoryOmsStateStore:
    """In-memory OMS store for unit tests and ephemeral simulations."""

    def __init__(self, initial: OmsSnapshot | None = None) -> None:
        self._snapshot = initial if initial is not None else OmsSnapshot()

    def load(self) -> OmsSnapshot:
        """Return the latest in-memory snapshot."""
        return self._snapshot

    def save(self, snapshot: OmsSnapshot) -> None:
        """Store `snapshot` in memory."""
        self._snapshot = snapshot


class JsonOmsStateStore:
    """Atomic JSON file persistence for OMS open orders, positions, and audit events."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        """Return the backing JSON file path."""
        return self._path

    def load(self) -> OmsSnapshot:
        """Load OMS state from disk, returning an empty snapshot if missing."""
        if not self._path.exists():
            return OmsSnapshot()
        raw = json.loads(self._path.read_text(encoding="utf-8"))
        orders = tuple(_deserialize_order(item) for item in raw.get("orders", []))
        fills = tuple(_deserialize_fill(item) for item in raw.get("fills", []))
        positions = tuple(
            _deserialize_position(item) for item in raw.get("positions", [])
        )
        events = tuple(_deserialize_event(item) for item in raw.get("audit_events", []))
        return OmsSnapshot(
            orders=orders,
            client_order_ids=MappingProxyType(dict(raw.get("client_order_ids", {}))),
            intent_to_order_id=MappingProxyType(
                dict(raw.get("intent_to_order_id", {}))
            ),
            lifecycle_states=MappingProxyType(dict(raw.get("lifecycle_states", {}))),
            order_strategy_ids=MappingProxyType(
                dict(raw.get("order_strategy_ids", {}))
            ),
            fills=fills,
            positions=positions,
            audit_events=events,
        )

    def save(self, snapshot: OmsSnapshot) -> None:
        """Atomically persist `snapshot` via temp file + `os.replace`."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "orders": [_serialize_order(o) for o in snapshot.orders],
            "client_order_ids": dict(snapshot.client_order_ids),
            "intent_to_order_id": dict(snapshot.intent_to_order_id),
            "lifecycle_states": dict(snapshot.lifecycle_states),
            "order_strategy_ids": dict(snapshot.order_strategy_ids),
            "fills": [_serialize_fill(f) for f in snapshot.fills],
            "positions": [_serialize_position(p) for p in snapshot.positions],
            "audit_events": [_serialize_event(e) for e in snapshot.audit_events],
        }
        tmp_path = self._path.with_suffix(f"{self._path.suffix}.tmp.{os.getpid()}")
        tmp_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        tmp_path.replace(self._path)


def _serialize_order(order: Order) -> dict[str, object]:
    return {
        "order_id": order.order_id,
        "intent_id": order.intent_id,
        "risk_decision_id": order.risk_decision_id,
        "symbol": order.symbol,
        "side": order.side.value,
        "order_type": order.order_type.value,
        "lots": order.lots,
        "status": order.status.value,
        "created_at": order.created_at.astimezone(UTC).isoformat(),
        "broker_order_id": order.broker_order_id,
        "stop_price": order.stop_price,
        "target_price": order.target_price,
        "signal_id": order.signal_id,
        "portfolio_weight": order.portfolio_weight,
        "strategy_id": order.strategy_id,
    }


def _deserialize_order(data: Mapping[str, object]) -> Order:
    stop_raw = data.get("stop_price")
    target_raw = data.get("target_price")
    broker_id = data.get("broker_order_id")
    return Order(
        order_id=str(data["order_id"]),
        intent_id=str(data["intent_id"]),
        risk_decision_id=str(data["risk_decision_id"]),
        symbol=str(data["symbol"]),
        side=Side(str(data["side"])),
        order_type=OrderType(str(data["order_type"])),
        lots=_as_float(data["lots"]),
        status=OrderStatus(str(data["status"])),
        created_at=datetime.fromisoformat(str(data["created_at"])),
        broker_order_id=str(broker_id) if broker_id is not None else None,
        stop_price=_as_float(stop_raw) if stop_raw is not None else None,
        target_price=_as_float(target_raw) if target_raw is not None else None,
        signal_id=str(data.get("signal_id", "")),
        portfolio_weight=_as_float(data.get("portfolio_weight", 0.0)),
        strategy_id=str(data.get("strategy_id", "")),
    )


def _serialize_fill(fill: Fill) -> dict[str, object]:
    return {
        "fill_id": fill.fill_id,
        "order_id": fill.order_id,
        "symbol": fill.symbol,
        "side": fill.side.value,
        "lots": fill.lots,
        "fill_price": fill.fill_price,
        "commission_usd": fill.commission_usd,
        "slippage_usd": fill.slippage_usd,
        "filled_at": fill.filled_at.astimezone(UTC).isoformat(),
        "signal_id": fill.signal_id,
        "intent_id": fill.intent_id,
        "risk_decision_id": fill.risk_decision_id,
        "portfolio_weight": fill.portfolio_weight,
    }


def _deserialize_fill(data: Mapping[str, object]) -> Fill:
    return Fill(
        fill_id=str(data["fill_id"]),
        order_id=str(data["order_id"]),
        symbol=str(data["symbol"]),
        side=Side(str(data["side"])),
        lots=_as_float(data["lots"]),
        fill_price=_as_float(data["fill_price"]),
        commission_usd=_as_float(data["commission_usd"]),
        slippage_usd=_as_float(data["slippage_usd"]),
        filled_at=datetime.fromisoformat(str(data["filled_at"])),
        signal_id=str(data.get("signal_id", "")),
        intent_id=str(data.get("intent_id", "")),
        risk_decision_id=str(data.get("risk_decision_id", "")),
        portfolio_weight=_as_float(data.get("portfolio_weight", 0.0)),
    )


def _serialize_position(pos: Position) -> dict[str, object]:
    return {
        "position_id": pos.position_id,
        "strategy_id": pos.strategy_id,
        "symbol": pos.symbol,
        "side": pos.side.value,
        "lots": pos.lots,
        "entry_price": pos.entry_price,
        "opened_at": pos.opened_at.astimezone(UTC).isoformat(),
        "stop_price": pos.stop_price,
        "target_price": pos.target_price,
        "unrealized_pnl_usd": pos.unrealized_pnl_usd,
        "accumulated_swap_usd": pos.accumulated_swap_usd,
        "signal_id": pos.signal_id,
        "intent_id": pos.intent_id,
        "risk_decision_id": pos.risk_decision_id,
        "fill_id": pos.fill_id,
        "portfolio_weight": pos.portfolio_weight,
    }


def _deserialize_position(data: Mapping[str, object]) -> Position:
    target_raw = data.get("target_price")
    return Position(
        position_id=str(data["position_id"]),
        strategy_id=str(data["strategy_id"]),
        symbol=str(data["symbol"]),
        side=Side(str(data["side"])),
        lots=_as_float(data["lots"]),
        entry_price=_as_float(data["entry_price"]),
        opened_at=datetime.fromisoformat(str(data["opened_at"])),
        stop_price=_as_float(data["stop_price"]),
        target_price=_as_float(target_raw) if target_raw is not None else None,
        unrealized_pnl_usd=_as_float(data.get("unrealized_pnl_usd", 0.0)),
        accumulated_swap_usd=_as_float(data.get("accumulated_swap_usd", 0.0)),
        signal_id=str(data.get("signal_id", "")),
        intent_id=str(data.get("intent_id", "")),
        risk_decision_id=str(data.get("risk_decision_id", "")),
        fill_id=str(data.get("fill_id", "")),
        portfolio_weight=_as_float(data.get("portfolio_weight", 0.0)),
    )


def _serialize_event(event: LedgerEvent) -> dict[str, object]:
    return {
        "sequence": event.sequence,
        "event_type": event.event_type,
        "timestamp": event.timestamp.astimezone(UTC).isoformat(),
        "payload": dict(event.payload),
        "prev_hash": event.prev_hash,
        "event_hash": event.event_hash,
        "correlation_id": event.correlation_id,
    }


def _deserialize_event(data: Mapping[str, object]) -> LedgerEvent:
    payload_raw = data.get("payload", {})
    payload_dict = dict(payload_raw) if isinstance(payload_raw, Mapping) else {}
    return LedgerEvent(
        sequence=_as_int(data["sequence"]),
        event_type=str(data["event_type"]),
        timestamp=datetime.fromisoformat(str(data["timestamp"])),
        payload=MappingProxyType(payload_dict),
        prev_hash=str(data.get("prev_hash", "")),
        event_hash=str(data.get("event_hash", "")),
        correlation_id=str(data.get("correlation_id", "")),
    )


def _as_float(val: object) -> float:
    if isinstance(val, (int, float)):
        return float(val)
    return float(str(val))


def _as_int(val: object) -> int:
    if isinstance(val, int):
        return val
    return int(str(val))
