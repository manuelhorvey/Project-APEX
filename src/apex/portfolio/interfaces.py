"""Typed interfaces for portfolio construction and risk-budget allocation (Layer 4)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType
from typing import Protocol

from apex.domain import OrderIntent, Position, Signal
from apex.selection import SelectionWeights

__all__ = [
    "PortfolioAllocation",
    "PortfolioConstructor",
    "PortfolioState",
]


@dataclass(frozen=True, slots=True)
class PortfolioState:
    """Point-in-time snapshot of portfolio equity and open positions."""

    timestamp: datetime
    equity_usd: float
    peak_equity_usd: float
    open_positions: tuple[Position, ...] = ()
    daily_pnl_usd: float = 0.0
    rolling_5d_dd_pct: float = 0.0
    rolling_20d_dd_pct: float = 0.0
    mark_prices: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True, slots=True)
class PortfolioAllocation:
    """Candidate order intents produced by portfolio construction prior to risk."""

    timestamp: datetime
    intents: tuple[OrderIntent, ...]
    slot_weights: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )


class PortfolioConstructor(Protocol):
    """Translates signals and selection weights into pre-risk `OrderIntent` objects."""

    def build_intents(
        self,
        signals: Sequence[Signal],
        weights: SelectionWeights,
        state: PortfolioState,
    ) -> PortfolioAllocation:
        """Construct candidate order intents for independent risk evaluation."""
        ...
