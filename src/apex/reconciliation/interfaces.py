"""Typed interfaces for local-vs-broker state reconciliation (Layer 6)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from apex.domain import Order, Position

__all__ = [
    "DiscrepancySeverity",
    "Reconciler",
    "ReconciliationDiscrepancy",
    "ReconciliationReport",
]


class DiscrepancySeverity(StrEnum):
    """Severity of a mismatch between local OMS state and broker state."""

    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True)
class ReconciliationDiscrepancy:
    """Single mismatch discovered during reconciliation."""

    code: str
    severity: DiscrepancySeverity
    symbol: str
    description: str


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """Summary of a full reconciliation cycle."""

    checked_at: datetime
    is_clean: bool
    discrepancies: tuple[ReconciliationDiscrepancy, ...] = ()
    local_equity_usd: float = 0.0
    broker_equity_usd: float = 0.0


class Reconciler(Protocol):
    """Compares local OMS positions/orders against broker-reported truth."""

    def reconcile(
        self,
        local_positions: Sequence[Position],
        broker_positions: Sequence[Position],
        local_orders: Sequence[Order],
        broker_orders: Sequence[Order],
        local_equity_usd: float,
        broker_equity_usd: float,
    ) -> ReconciliationReport:
        """Compute discrepancies and return a `ReconciliationReport`."""
        ...
