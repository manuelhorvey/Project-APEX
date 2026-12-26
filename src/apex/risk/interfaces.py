"""Typed interfaces for the INDEPENDENT Risk Authority (Layer 5).

Architectural invariant: `apex.risk` is an independent authority decoupled from
strategies and execution. It holds unconditional veto power over every
`OrderIntent`, enforces all owner limits (1% per trade, 2% aggregate, 2.5%
daily DD, 6% 5-day / 8% 20-day rolling DD soft-scale at 0.5x, 1:2.5 min R:R),
correlation/exposure/margin caps, and the global kill switch.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from apex.domain import OrderIntent, RiskDecision
from apex.portfolio import PortfolioState

__all__ = [
    "KillSwitch",
    "KillSwitchState",
    "RiskAuthority",
    "RiskState",
    "RiskStateStore",
]


@dataclass(frozen=True, slots=True)
class KillSwitchState:
    """Persistent state of the global kill switch and per-strategy suspensions."""

    global_halted: bool
    reason: str
    updated_at: datetime
    suspended_strategies: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class RiskState:
    """Durable state tracked by the independent risk authority."""

    as_of: datetime
    equity_usd: float
    daily_start_equity_usd: float
    rolling_5d_peak_equity_usd: float
    rolling_20d_peak_equity_usd: float
    open_risk_usd: float
    kill_switch: KillSwitchState


class RiskAuthority(Protocol):
    """Independent risk gate with binding veto power over every `OrderIntent`."""

    def evaluate(
        self,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
    ) -> RiskDecision:
        """Return an approved or rejected `RiskDecision` for `intent`."""
        ...


class KillSwitch(Protocol):
    """Operational emergency halt controlling global and per-strategy trading."""

    def status(self) -> KillSwitchState:
        """Return the current kill-switch state (fail-closed if unreadable)."""
        ...

    def halt_all(self, reason: str) -> KillSwitchState:
        """Immediately engage the global kill switch."""
        ...

    def release(self, reason: str) -> KillSwitchState:
        """Release the global kill switch with an audit reason."""
        ...

    def suspend_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        """Suspend new entries for a single strategy."""
        ...

    def resume_strategy(self, strategy_id: str, reason: str) -> KillSwitchState:
        """Resume new entries for a previously suspended strategy."""
        ...


class RiskStateStore(Protocol):
    """Atomic durable storage for risk-authority state."""

    def load(self) -> RiskState:
        """Load persisted risk state or fail closed."""
        ...

    def save(self, state: RiskState) -> None:
        """Atomically persist updated risk state."""
        ...
