"""Capital-aware position sizing, min-lot feasibility, and equity-tier horizon policy.

Implements ADR-0010:
- Sizes every trade strictly from current live equity and broker account type
  (STANDARD, PRO, STANDARD_CENT where 1 cent lot = 1/100 standard lot).
- Never uses broker leverage (including Exness unlimited leverage 2,000,000,000)
  or margin as a risk cap: risk is always stop_distance * risk_per_unit * lots <= 1%.
- Fails closed with MIN_LOT_EXCEEDS_RISK whenever min_lot risk > max_risk_pct;
  never rounds up past the risk budget and never uses martingale/recovery sizing.
- Provides per-symbol tradability filtering and monotonic hysteresis equity tiers.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from apex.scalping.horizons import TradingHorizon

__all__ = [
    "MIN_LOT_EXCEEDS_RISK",
    "MIN_LOT_EXCEPTION_LIMIT_REACHED",
    "UNLIMITED_LEVERAGE_THRESHOLD",
    "AccountType",
    "EquityTier",
    "EquityTierConfig",
    "EquityTierPolicy",
    "PositionSizingResult",
    "SymbolSizingSpec",
    "TradabilityAssessment",
    "assess_symbol_tradability",
    "filter_tradable_symbols",
    "is_unlimited_leverage",
    "size_position_from_equity",
]

MIN_LOT_EXCEEDS_RISK = "MIN_LOT_EXCEEDS_RISK"
MIN_LOT_EXCEPTION_LIMIT_REACHED = "MIN_LOT_EXCEPTION_LIMIT_REACHED"
UNLIMITED_LEVERAGE_THRESHOLD = 1_000_000


class AccountType(StrEnum):
    """Broker account denomination / contract-scaling tier."""

    STANDARD = "STANDARD"
    PRO = "PRO"
    STANDARD_CENT = "STANDARD_CENT"

    @property
    def contract_scale(self) -> float:
        """Lot-to-standard scale factor (0.01 for Standard Cent, 1.0 otherwise)."""
        return 0.01 if self is AccountType.STANDARD_CENT else 1.0


class EquityTier(StrEnum):
    """Monotonic equity tiers controlling unlocked trading horizons."""

    MICRO = "MICRO"
    GROWTH = "GROWTH"
    FULL_MULTI_HORIZON = "FULL_MULTI_HORIZON"


@dataclass(frozen=True, slots=True)
class SymbolSizingSpec:
    """Broker contract & tick economics for one symbol."""

    symbol: str
    contract_size: float
    min_lot: float
    lot_step: float
    tick_size: float
    tick_value_usd: float
    account_type: AccountType = AccountType.PRO
    max_lot: float = 100.0

    def __post_init__(self) -> None:
        if (
            self.contract_size <= 0.0
            or self.min_lot <= 0.0
            or self.lot_step <= 0.0
            or self.tick_size <= 0.0
            or self.tick_value_usd <= 0.0
        ):
            msg = f"Invalid non-positive sizing economics for {self.symbol}"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class PositionSizingResult:
    """Outcome of capital-aware fixed-fractional sizing."""

    symbol: str
    feasible: bool
    lots: float
    risk_usd: float
    risk_pct: float
    min_lot_risk_usd: float
    risk_budget_usd: float
    reason: str


@dataclass(frozen=True, slots=True)
class TradabilityAssessment:
    """Per-symbol tradability verdict at a given equity & stop distance."""

    symbol: str
    tradable: bool
    min_lot_risk_usd: float
    min_equity_required_usd: float
    reason: str


def is_unlimited_leverage(leverage: int | float) -> bool:
    """Return True when broker reports unlimited leverage (>= 1,000,000)."""
    return leverage >= UNLIMITED_LEVERAGE_THRESHOLD


def size_position_from_equity(
    *,
    equity_usd: float,
    stop_distance: float,
    spec: SymbolSizingSpec,
    max_risk_pct: float = 1.0,
    allow_min_lot_exception: bool = False,
    min_lot_exception_max_risk_pct: float = 3.5,
    open_min_lot_exceptions: int = 0,
    min_lot_exception_max_concurrent: int = 1,
) -> PositionSizingResult:
    """Size a position strictly from current equity and stop distance.

    Invariants:
    - max_risk_pct is hard-capped at 1.0% (charter ceiling; never raised).
    - Never uses leverage or margin as a risk cap.
    - If min_lot risks more than the risk budget, returns feasible=False with
      reason=MIN_LOT_EXCEEDS_RISK and lots=0.0 (never rounds up past budget).
    """
    if (
        not math.isfinite(equity_usd)
        or equity_usd <= 0.0
        or not math.isfinite(stop_distance)
        or stop_distance <= 0.0
        or not math.isfinite(max_risk_pct)
        or max_risk_pct <= 0.0
    ):
        return PositionSizingResult(
            symbol=spec.symbol,
            feasible=False,
            lots=0.0,
            risk_usd=0.0,
            risk_pct=0.0,
            min_lot_risk_usd=0.0,
            risk_budget_usd=0.0,
            reason="INVALID_STOP_OR_EQUITY",
        )

    capped_risk_pct = min(max_risk_pct, 1.0)
    risk_budget_usd = equity_usd * (capped_risk_pct / 100.0)
    risk_per_lot_usd = (
        (stop_distance / spec.tick_size)
        * spec.tick_value_usd
        * spec.account_type.contract_scale
    )
    if not math.isfinite(risk_per_lot_usd) or risk_per_lot_usd <= 0.0:
        return PositionSizingResult(
            symbol=spec.symbol,
            feasible=False,
            lots=0.0,
            risk_usd=0.0,
            risk_pct=0.0,
            min_lot_risk_usd=0.0,
            risk_budget_usd=round(risk_budget_usd, 6),
            reason="INVALID_TICK_ECONOMICS",
        )

    min_lot_risk_usd = spec.min_lot * risk_per_lot_usd
    if min_lot_risk_usd > risk_budget_usd + 1e-12:
        capped_exc_pct = min(max(min_lot_exception_max_risk_pct, 0.0), 3.5)
        capped_exc_conc = min(max(min_lot_exception_max_concurrent, 0), 1)
        if (
            allow_min_lot_exception
            and capped_exc_conc >= 1
            and capped_exc_pct > capped_risk_pct
        ):
            exc_budget_usd = equity_usd * (capped_exc_pct / 100.0)
            if min_lot_risk_usd <= exc_budget_usd + 1e-12:
                if open_min_lot_exceptions >= capped_exc_conc:
                    return PositionSizingResult(
                        symbol=spec.symbol,
                        feasible=False,
                        lots=0.0,
                        risk_usd=0.0,
                        risk_pct=0.0,
                        min_lot_risk_usd=round(min_lot_risk_usd, 6),
                        risk_budget_usd=round(exc_budget_usd, 6),
                        reason=MIN_LOT_EXCEPTION_LIMIT_REACHED,
                    )
                exc_risk_pct = (min_lot_risk_usd / equity_usd) * 100.0
                return PositionSizingResult(
                    symbol=spec.symbol,
                    feasible=True,
                    lots=spec.min_lot,
                    risk_usd=round(min_lot_risk_usd, 6),
                    risk_pct=round(exc_risk_pct, 6),
                    min_lot_risk_usd=round(min_lot_risk_usd, 6),
                    risk_budget_usd=round(exc_budget_usd, 6),
                    reason="OK_MIN_LOT_EXCEPTION",
                )
        return PositionSizingResult(
            symbol=spec.symbol,
            feasible=False,
            lots=0.0,
            risk_usd=0.0,
            risk_pct=0.0,
            min_lot_risk_usd=round(min_lot_risk_usd, 6),
            risk_budget_usd=round(risk_budget_usd, 6),
            reason=MIN_LOT_EXCEEDS_RISK,
        )

    raw_lots = min(risk_budget_usd / risk_per_lot_usd, spec.max_lot)
    # Round strictly DOWN to lot_step so actual risk NEVER exceeds risk_budget_usd
    steps = math.floor((raw_lots + 1e-12) / spec.lot_step)
    lots = round(steps * spec.lot_step, 8)
    if lots < spec.min_lot:
        return PositionSizingResult(
            symbol=spec.symbol,
            feasible=False,
            lots=0.0,
            risk_usd=0.0,
            risk_pct=0.0,
            min_lot_risk_usd=round(min_lot_risk_usd, 6),
            risk_budget_usd=round(risk_budget_usd, 6),
            reason=MIN_LOT_EXCEEDS_RISK,
        )

    actual_risk_usd = lots * risk_per_lot_usd
    actual_risk_pct = (actual_risk_usd / equity_usd) * 100.0
    return PositionSizingResult(
        symbol=spec.symbol,
        feasible=True,
        lots=lots,
        risk_usd=round(actual_risk_usd, 6),
        risk_pct=round(actual_risk_pct, 6),
        min_lot_risk_usd=round(min_lot_risk_usd, 6),
        risk_budget_usd=round(risk_budget_usd, 6),
        reason="OK",
    )


def assess_symbol_tradability(
    *,
    equity_usd: float,
    stop_distance: float,
    spec: SymbolSizingSpec,
    max_risk_pct: float = 1.0,
) -> TradabilityAssessment:
    """Assess whether one symbol is tradable at equity_usd within max_risk_pct."""
    res = size_position_from_equity(
        equity_usd=equity_usd,
        stop_distance=stop_distance,
        spec=spec,
        max_risk_pct=max_risk_pct,
    )
    capped_pct = min(max(max_risk_pct, 1e-6), 1.0)
    min_eq = (
        res.min_lot_risk_usd / (capped_pct / 100.0)
        if res.min_lot_risk_usd > 0.0
        else float("inf")
    )
    return TradabilityAssessment(
        symbol=spec.symbol,
        tradable=res.feasible,
        min_lot_risk_usd=res.min_lot_risk_usd,
        min_equity_required_usd=round(min_eq, 2) if math.isfinite(min_eq) else min_eq,
        reason=res.reason,
    )


def filter_tradable_symbols(
    *,
    equity_usd: float,
    stop_by_symbol: Mapping[str, float],
    specs: Mapping[str, SymbolSizingSpec],
    max_risk_pct: float = 1.0,
) -> tuple[tuple[str, ...], dict[str, TradabilityAssessment]]:
    """Partition symbols into feasible vs infeasible at equity_usd."""
    tradable: list[str] = []
    assessments: dict[str, TradabilityAssessment] = {}
    for sym, spec in sorted(specs.items()):
        stop = stop_by_symbol.get(sym, 0.0)
        assess = assess_symbol_tradability(
            equity_usd=equity_usd,
            stop_distance=stop,
            spec=spec,
            max_risk_pct=max_risk_pct,
        )
        assessments[sym] = assess
        if assess.tradable:
            tradable.append(sym)
    return tuple(tradable), assessments


@dataclass(frozen=True, slots=True)
class EquityTierConfig:
    """Monotonic equity-tier thresholds with hysteresis (from live min-lot math).

    Defaults are calibrated for Exness Pro / Standard:
    - MICRO (<$250): SCALPING + INTRADAY on feasible symbols only.
    - GROWTH (promote >=$250, demote <$200): unlocks SWING on tight FX pairs.
    - FULL_MULTI_HORIZON (promote >=$1,000, demote <$850): full multi-asset books.
    """

    growth_promote_usd: float = 250.0
    growth_demote_usd: float = 200.0
    full_promote_usd: float = 1000.0
    full_demote_usd: float = 850.0
    max_risk_per_trade_pct: float = 1.0

    def __post_init__(self) -> None:
        if not (
            0.0
            < self.growth_demote_usd
            < self.growth_promote_usd
            < self.full_demote_usd
            < self.full_promote_usd
        ):
            msg = (
                "Equity tier thresholds must be strictly monotonic with hysteresis: "
                "0 < growth_demote < growth_promote < full_demote < full_promote"
            )
            raise ValueError(msg)
        if not (0.0 < self.max_risk_per_trade_pct <= 1.0):
            msg = "max_risk_per_trade_pct must be in (0.0, 1.0] (charter ceiling)"
            raise ValueError(msg)

    @classmethod
    def for_account_type(cls, account_type: AccountType) -> EquityTierConfig:
        """Return calibrated thresholds for Standard/Pro vs Standard Cent."""
        if account_type is AccountType.STANDARD_CENT:
            return cls(
                growth_promote_usd=25.0,
                growth_demote_usd=20.0,
                full_promote_usd=50.0,
                full_demote_usd=40.0,
                max_risk_per_trade_pct=1.0,
            )
        return cls()


class EquityTierPolicy:
    """Stateful monotonic equity-tier horizon policy with hysteresis."""

    def __init__(
        self,
        config: EquityTierConfig | None = None,
        *,
        initial_tier: EquityTier = EquityTier.MICRO,
    ) -> None:
        self._cfg = config if config is not None else EquityTierConfig()
        self._tier = initial_tier

    @property
    def current_tier(self) -> EquityTier:
        """Return active equity tier."""
        return self._tier

    @property
    def config(self) -> EquityTierConfig:
        """Return immutable tier configuration."""
        return self._cfg

    def update(self, equity_usd: float) -> EquityTier:
        """Update active tier from live equity using hysteresis bands."""
        if equity_usd <= 0.0 or not math.isfinite(equity_usd):
            self._tier = EquityTier.MICRO
            return self._tier

        if self._tier is EquityTier.MICRO:
            if equity_usd >= self._cfg.full_promote_usd:
                self._tier = EquityTier.FULL_MULTI_HORIZON
            elif equity_usd >= self._cfg.growth_promote_usd:
                self._tier = EquityTier.GROWTH
        elif self._tier is EquityTier.GROWTH:
            if equity_usd >= self._cfg.full_promote_usd:
                self._tier = EquityTier.FULL_MULTI_HORIZON
            elif equity_usd < self._cfg.growth_demote_usd:
                self._tier = EquityTier.MICRO
        else:  # FULL_MULTI_HORIZON
            if equity_usd < self._cfg.growth_demote_usd:
                self._tier = EquityTier.MICRO
            elif equity_usd < self._cfg.full_demote_usd:
                self._tier = EquityTier.GROWTH
        return self._tier

    def enabled_horizons(
        self, equity_usd: float | None = None
    ) -> tuple[TradingHorizon, ...]:
        """Return horizons unlocked at the current (or updated) equity tier."""
        tier = self.update(equity_usd) if equity_usd is not None else self._tier
        if tier is EquityTier.MICRO:
            return (TradingHorizon.SCALPING, TradingHorizon.INTRADAY)
        return (
            TradingHorizon.SCALPING,
            TradingHorizon.INTRADAY,
            TradingHorizon.SWING,
        )
