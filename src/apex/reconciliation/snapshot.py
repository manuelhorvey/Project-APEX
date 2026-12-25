"""Read-only broker state snapshot interfaces for reconciliation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from apex.domain import Order, Position
from apex.execution import BrokerAdapter

__all__ = [
    "AdapterBrokerSnapshotProvider",
    "BrokerSnapshotProvider",
    "BrokerStateSnapshot",
    "StaticBrokerSnapshotProvider",
]


@dataclass(frozen=True, slots=True)
class BrokerStateSnapshot:
    """Point-in-time read-only snapshot of broker-reported positions, orders, equity."""

    captured_at: datetime
    positions: tuple[Position, ...] = ()
    open_orders: tuple[Order, ...] = ()
    equity_usd: float = 0.0
    balance_usd: float = 0.0
    source: str = "broker"


class BrokerSnapshotProvider(Protocol):
    """Strictly read-only interface for capturing broker state truth."""

    def fetch_snapshot(self) -> BrokerStateSnapshot:
        """Capture and return a read-only `BrokerStateSnapshot`."""
        ...


class StaticBrokerSnapshotProvider:
    """Static read-only snapshot provider for deterministic tests and replay."""

    def __init__(self, snapshot: BrokerStateSnapshot) -> None:
        self._snapshot = snapshot

    def fetch_snapshot(self) -> BrokerStateSnapshot:
        """Return the configured immutable snapshot."""
        return self._snapshot


class AdapterBrokerSnapshotProvider:
    """Read-only snapshot provider backed by any `BrokerAdapter`."""

    def __init__(
        self,
        adapter: BrokerAdapter,
        *,
        open_orders_fn: Callable[[], tuple[Order, ...]] | None = None,
        equity_fn: Callable[[], float] | None = None,
        source: str = "broker_adapter",
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._adapter = adapter
        self._open_orders_fn = open_orders_fn
        self._equity_fn = equity_fn
        self._source = source
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    def fetch_snapshot(self) -> BrokerStateSnapshot:
        """Read positions, open orders, and equity without mutating broker state."""
        positions = tuple(self._adapter.fetch_open_positions())
        orders = self._open_orders_fn() if self._open_orders_fn is not None else ()
        equity = self._equity_fn() if self._equity_fn is not None else 0.0
        return BrokerStateSnapshot(
            captured_at=self._clock().astimezone(UTC),
            positions=positions,
            open_orders=orders,
            equity_usd=equity,
            balance_usd=equity,
            source=self._source,
        )
