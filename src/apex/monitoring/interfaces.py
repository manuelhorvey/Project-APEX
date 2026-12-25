"""Typed interfaces for ledger, drift monitoring, and supervision (Layer 7)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from apex.domain import LedgerEvent

__all__ = [
    "DriftMonitor",
    "ForecastBand",
    "HealthCheckResult",
    "HealthStatus",
    "LedgerStore",
    "ServiceSupervisor",
]


class HealthStatus(StrEnum):
    """Operational health status for a supervised APEX component."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"


@dataclass(frozen=True, slots=True)
class ForecastBand:
    """Pre-registered forward performance band for live shadow/paper monitoring."""

    strategy_id: str
    horizon_days: int
    metric_name: str
    lower_bound: float
    upper_bound: float


@dataclass(frozen=True, slots=True)
class HealthCheckResult:
    """Point-in-time health check result for a component."""

    component: str
    status: HealthStatus
    checked_at: datetime
    detail: str = ""


class LedgerStore(Protocol):
    """Append-only, hash-chained ledger with verification and off-box anchoring."""

    def append(self, event: LedgerEvent) -> LedgerEvent:
        """Append `event` and return the hash-chained persisted record."""
        ...

    def verify_chain(self) -> bool:
        """Verify cryptographic hash-chain integrity across all stored events."""
        ...


class DriftMonitor(Protocol):
    """Compares live performance metrics against pre-registered forecast bands."""

    def evaluate(
        self,
        band: ForecastBand,
        observed_value: float,
    ) -> bool:
        """Return True if `observed_value` lies within `band`."""
        ...


class ServiceSupervisor(Protocol):
    """Monitors liveness of APEX services and triggers controlled restarts."""

    def check_health(self) -> tuple[HealthCheckResult, ...]:
        """Run health checks across all supervised components."""
        ...
