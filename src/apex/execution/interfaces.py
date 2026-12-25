"""Typed interfaces for the Order Management System and execution interlock (Layer 6).

Safety invariant: live/demo broker order execution is HARD-DISABLED by
`ExecutionInterlock`. Wave 2 executes exclusively against simulated brokers.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import Protocol

from apex.config import ExecutionSafetyConfig
from apex.domain import (
    ExecutionInterlockError,
    Fill,
    Order,
    OrderIntent,
    Position,
    RiskDecision,
)

__all__ = [
    "BrokerAdapter",
    "ExecutionInterlock",
    "ExecutionMode",
    "LiveBrokerAdapter",
    "OrderManagementSystem",
    "SimulatedBrokerAdapter",
]


class ExecutionMode(StrEnum):
    """Execution routing mode enforced by `ExecutionInterlock`."""

    SIMULATED = "SIMULATED"
    LIVE_BROKER = "LIVE_BROKER"


class ExecutionInterlock:
    """Hard safety interlock preventing accidental real/demo broker order routing.

    Live broker execution requires ALL of:
    1. `safety_config.live_broker_enabled is True`
    2. Non-empty `safety_config.owner_authorization_token`
    3. Explicit `has_non_readonly_credentials is True`
    """

    def __init__(
        self,
        safety_config: ExecutionSafetyConfig,
        *,
        has_non_readonly_credentials: bool = False,
    ) -> None:
        self._safety = safety_config
        self._has_non_readonly_credentials = has_non_readonly_credentials

    @property
    def mode(self) -> ExecutionMode:
        """Return the effective execution mode permitted by current settings."""
        if (
            self._safety.live_broker_enabled
            and bool(self._safety.owner_authorization_token.strip())
            and self._has_non_readonly_credentials
        ):
            return ExecutionMode.LIVE_BROKER
        return ExecutionMode.SIMULATED

    def assert_live_allowed(self) -> None:
        """Raise `ExecutionInterlockError` unless live execution is fully authorized."""
        if not self._safety.live_broker_enabled:
            msg = (
                "Live broker execution is hard-disabled "
                "(execution_safety.live_broker_enabled is False)."
            )
            raise ExecutionInterlockError(msg)
        if not self._safety.owner_authorization_token.strip():
            msg = (
                "Live broker execution requires an explicit owner_authorization_token."
            )
            raise ExecutionInterlockError(msg)
        if not self._has_non_readonly_credentials:
            msg = (
                "Live broker execution requires non-read-only broker credentials; "
                "read-only investor credentials cannot place orders."
            )
            raise ExecutionInterlockError(msg)


class BrokerAdapter(Protocol):
    """Common broker execution interface implemented by simulated and live adapters."""

    def submit_order(self, order: Order) -> Order:
        """Submit an approved order and return updated order status."""
        ...

    def cancel_order(self, order_id: str) -> Order:
        """Cancel an open order."""
        ...

    def fetch_fills(self, order_id: str) -> Sequence[Fill]:
        """Return fills associated with `order_id`."""
        ...

    def fetch_open_positions(self) -> Sequence[Position]:
        """Return currently open positions reported by the broker."""
        ...


class SimulatedBrokerAdapter(BrokerAdapter, Protocol):
    """Marker protocol for local simulated broker adapters (default in Wave 2)."""


class LiveBrokerAdapter(BrokerAdapter, Protocol):
    """Marker protocol for real/demo broker adapters gated by `ExecutionInterlock`."""

    @property
    def interlock(self) -> ExecutionInterlock:
        """Return the safety interlock guarding all live order methods."""
        ...


class OrderManagementSystem(Protocol):
    """OMS translating risk-approved intents into tracked broker orders."""

    def submit_intent(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
    ) -> Order:
        """Submit `intent` iff `decision.is_approved`; raises `RiskVetoError` else."""
        ...
