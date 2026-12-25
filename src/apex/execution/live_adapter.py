"""Hard-disabled MT5 LiveBrokerAdapter skeleton gated by ExecutionInterlock.

Safety invariants (defense in depth):
1. Every order mutation calls `self._interlock.assert_live_allowed()`, which raises
   `ExecutionInterlockError` in every default path (hard-disabled by default).
2. Even if the interlock passes, a read-only MT5 bridge rejects all order calls with
   `BrokerError`.
3. In Wave 2, live order routing is an unimplemented skeleton pending explicit owner
   authorization for WP-11 demo paper trading.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from apex.config import ExecutionSafetyConfig
from apex.domain import BrokerError, Fill, Order, Position
from apex.execution.interfaces import ExecutionInterlock
from apex.observability import get_logger

__all__ = [
    "Mt5LiveBrokerAdapter",
    "ReadOnlyMt5Bridge",
]

_LOGGER = get_logger("apex.execution.live_adapter")


class ReadOnlyMt5Bridge(Protocol):
    """Minimal read-only MT5 bridge interface (order methods forbidden)."""

    @property
    def is_read_only(self) -> bool:
        """Return True when the bridge refuses all order-mutating RPC calls."""
        ...

    def fetch_open_positions(self) -> Sequence[Position]:
        """Return open positions reported by the read-only MT5 bridge."""
        ...


class Mt5LiveBrokerAdapter:
    """MT5 live/demo broker adapter skeleton with multi-layer execution interlock."""

    def __init__(
        self,
        interlock: ExecutionInterlock | None = None,
        *,
        bridge: ReadOnlyMt5Bridge | None = None,
    ) -> None:
        self._interlock = (
            interlock
            if interlock is not None
            else ExecutionInterlock(ExecutionSafetyConfig())
        )
        self._bridge = bridge

    @property
    def interlock(self) -> ExecutionInterlock:
        """Return the safety interlock guarding all live order methods."""
        return self._interlock

    def submit_order(self, order: Order) -> Order:
        """Refuse live order submission unless interlock AND writable bridge pass."""
        self._interlock.assert_live_allowed()
        if self._bridge is None or self._bridge.is_read_only:
            _LOGGER.error(
                "Blocked order submission on read-only MT5 bridge",
                extra={"order_id": order.order_id, "symbol": order.symbol},
            )
            msg = (
                "Read-only MT5 bridge rejects order submission (order_send is blocked "
                "by bridge whitelist and investor-password policy)."
            )
            raise BrokerError(msg)
        msg = (
            "MT5 live order submission is intentionally not implemented in Wave 2 "
            "(pending explicit owner approval for WP-11 demo paper trading)."
        )
        raise NotImplementedError(msg)

    def cancel_order(self, order_id: str) -> Order:
        """Refuse live order cancellation unless interlock AND writable bridge pass."""
        self._interlock.assert_live_allowed()
        if self._bridge is None or self._bridge.is_read_only:
            _LOGGER.error(
                "Blocked order cancellation on read-only MT5 bridge",
                extra={"order_id": order_id},
            )
            msg = (
                "Read-only MT5 bridge rejects order cancellation (order operations are "
                "blocked by bridge whitelist)."
            )
            raise BrokerError(msg)
        msg = (
            "MT5 live order cancellation is intentionally not implemented in Wave 2 "
            "(pending explicit owner approval for WP-11 demo paper trading)."
        )
        raise NotImplementedError(msg)

    def fetch_fills(self, order_id: str) -> Sequence[Fill]:
        """Return fills for `order_id` (read-only; empty in Wave 2 skeleton)."""
        _ = order_id
        return ()

    def fetch_open_positions(self) -> Sequence[Position]:
        """Return open positions from the read-only bridge if attached."""
        if self._bridge is None:
            return ()
        return tuple(self._bridge.fetch_open_positions())
