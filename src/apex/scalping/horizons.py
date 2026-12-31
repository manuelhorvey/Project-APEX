"""Multi-horizon portfolio allocation & zero-authority shadow switcher (ADR-0009).

Integrates SCALPING as an additional horizon alongside SWING (D1/H4/H1) and
INTRADAY (M15) inside the same PortfolioState and IndependentRiskAuthority
(shared 4 concurrent positions, shared 2% aggregate open risk, no conflicting
positions on the same symbol across horizons).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

__all__ = [
    "AdaptiveHorizonChallenger",
    "EqualWeightHorizonAllocator",
    "HorizonAllocation",
    "HorizonAllocator",
    "HorizonBudgetConfig",
    "TradingHorizon",
]


class TradingHorizon(StrEnum):
    """Canonical APEX trading horizons sharing one portfolio and risk authority."""

    SWING = "SWING"
    INTRADAY = "INTRADAY"
    SCALPING = "SCALPING"


@dataclass(frozen=True, slots=True)
class HorizonBudgetConfig:
    """Per-horizon risk & slot budgets bounded by the shared charter ceilings."""

    total_max_concurrent_positions: int = 4
    total_max_aggregate_risk_pct: float = 2.0
    max_risk_pct_by_horizon: Mapping[TradingHorizon, float] = field(
        default_factory=lambda: MappingProxyType(
            {
                TradingHorizon.SWING: 1.0,
                TradingHorizon.INTRADAY: 1.0,
                TradingHorizon.SCALPING: 1.0,
            }
        )
    )

    def budget_for(self, horizon: TradingHorizon) -> float:
        """Return max aggregate risk percent permitted for a single horizon."""
        return min(
            self.max_risk_pct_by_horizon.get(horizon, 0.0),
            self.total_max_aggregate_risk_pct,
        )


@dataclass(frozen=True, slots=True)
class HorizonAllocation:
    """Risk-budget weights across horizons (sum <= 1.0)."""

    weights: Mapping[TradingHorizon, float]
    allocator_name: str
    is_shadow_only: bool = False


class HorizonAllocator(Protocol):
    """Clean interface for regimes/selection to allocate risk across horizons."""

    def allocate(
        self,
        *,
        active_horizons: tuple[TradingHorizon, ...],
        regime_by_horizon: Mapping[TradingHorizon, str] | None = None,
    ) -> HorizonAllocation:
        """Return normalized risk weights across active trading horizons."""
        ...


class EqualWeightHorizonAllocator:
    """Evidence-backed equal-weight horizon allocator (current live default)."""

    def allocate(
        self,
        *,
        active_horizons: tuple[TradingHorizon, ...] = (
            TradingHorizon.SWING,
            TradingHorizon.INTRADAY,
            TradingHorizon.SCALPING,
        ),
        regime_by_horizon: Mapping[TradingHorizon, str] | None = None,
    ) -> HorizonAllocation:
        """Assign equal risk weight across all active horizons."""
        _ = regime_by_horizon
        unique = tuple(dict.fromkeys(active_horizons))
        if not unique:
            return HorizonAllocation(
                weights=MappingProxyType({}),
                allocator_name="equal_weight",
                is_shadow_only=False,
            )
        w = round(1.0 / len(unique), 6)
        return HorizonAllocation(
            weights=MappingProxyType(dict.fromkeys(unique, w)),
            allocator_name="equal_weight",
            is_shadow_only=False,
        )


class AdaptiveHorizonChallenger:
    """Zero-authority shadow challenger for regime-conditioned horizon switching.

    Strictly shadow-only (is_shadow_only=True): never modifies live risk budgets
    until it prospectively outperforms EqualWeightHorizonAllocator out-of-sample.
    """

    def allocate(
        self,
        *,
        active_horizons: tuple[TradingHorizon, ...] = (
            TradingHorizon.SWING,
            TradingHorizon.INTRADAY,
            TradingHorizon.SCALPING,
        ),
        regime_by_horizon: Mapping[TradingHorizon, str] | None = None,
    ) -> HorizonAllocation:
        """Compute hypothetical shadow weights conditioned on market regimes."""
        unique = tuple(dict.fromkeys(active_horizons))
        if not unique:
            return HorizonAllocation(
                weights=MappingProxyType({}),
                allocator_name="adaptive_shadow_challenger",
                is_shadow_only=True,
            )
        regimes = regime_by_horizon or {}
        raw: dict[TradingHorizon, float] = {}
        for h in unique:
            reg = regimes.get(h, "UNKNOWN")
            if h is TradingHorizon.SWING and reg in ("TREND_UP", "TREND_DOWN"):
                raw[h] = 1.4
            elif h is TradingHorizon.SCALPING and reg == "VOLATILE_EXPANSION":
                raw[h] = 1.3
            elif reg == "RANGE":
                raw[h] = 0.8
            else:
                raw[h] = 1.0
        total = sum(raw.values())
        norm = {h: round(v / total, 6) for h, v in raw.items()}
        return HorizonAllocation(
            weights=MappingProxyType(norm),
            allocator_name="adaptive_shadow_challenger",
            is_shadow_only=True,
        )
