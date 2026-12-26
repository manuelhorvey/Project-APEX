"""Portfolio-level exposure, correlation/concentration, and margin checks.

Implements the audit-requested risk controls (CODE-14) on top of the owner
limits from `apex.config.RiskLimitsConfig`:
- Per-currency exposure caps
- Correlation / concentration group caps
- Margin utilization and effective leverage checks against `BrokerProfile`
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import AssetClass, Instrument, Position, RiskVetoError
from apex.risk.reasons import RiskReasonCode
from apex.risk.sizing import (
    compute_notional_usd,
    compute_position_risk_usd,
    compute_required_margin_usd,
)

__all__ = [
    "ExposureCheckResult",
    "ExtendedRiskLimits",
    "check_correlation_concentration",
    "check_currency_exposure",
    "check_margin_and_leverage",
    "default_correlation_group",
]


@dataclass(frozen=True, slots=True)
class ExtendedRiskLimits:
    """Enterprise risk parameters complementing frozen `RiskLimitsConfig`.

    All percentage fields use the same percent convention as `RiskLimitsConfig`
    (e.g. `1.5` means `1.5%`, `50.0` means `50.0%`).
    """

    daily_reset_hour_utc: int = 22
    rolling_breakers_enabled: bool = True
    rolling_drawdown_action: str = "soft"
    rolling_drawdown_soft_risk_multiplier: float = 0.5
    enforce_stops_level: bool = True
    point_size_ratio: float = 0.1
    include_costs_in_risk_budget: bool = True
    require_target_for_rr: bool = False
    max_currency_risk_pct: float = 1.5
    max_correlated_risk_pct: float = 1.5
    max_margin_utilization_pct: float = 50.0
    max_effective_leverage: float = 20.0
    max_clock_skew_seconds: float = 300.0
    correlation_groups: Mapping[str, str] = field(
        default_factory=lambda: MappingProxyType({})
    )

    def __post_init__(self) -> None:
        if not 0 <= self.daily_reset_hour_utc <= 23:
            msg = (
                "daily_reset_hour_utc must be in [0, 23], "
                f"got {self.daily_reset_hour_utc}"
            )
            raise ValueError(msg)
        if self.max_currency_risk_pct <= 0.0:
            msg = "max_currency_risk_pct must be positive"
            raise ValueError(msg)
        if self.max_correlated_risk_pct <= 0.0:
            msg = "max_correlated_risk_pct must be positive"
            raise ValueError(msg)
        if not 0.0 < self.max_margin_utilization_pct <= 100.0:
            msg = "max_margin_utilization_pct must be in (0, 100]"
            raise ValueError(msg)
        if self.max_effective_leverage <= 0.0:
            msg = "max_effective_leverage must be positive"
            raise ValueError(msg)
        if self.max_clock_skew_seconds < 0.0:
            msg = "max_clock_skew_seconds must be non-negative"
            raise ValueError(msg)
        if self.rolling_drawdown_action not in ("soft", "hard"):
            msg = (
                "rolling_drawdown_action must be 'soft' or 'hard', "
                f"got {self.rolling_drawdown_action!r}"
            )
            raise ValueError(msg)
        if not 0.0 < self.rolling_drawdown_soft_risk_multiplier <= 1.0:
            msg = (
                "rolling_drawdown_soft_risk_multiplier must be in (0, 1], "
                f"got {self.rolling_drawdown_soft_risk_multiplier}"
            )
            raise ValueError(msg)

    @classmethod
    def from_config(cls, limits: RiskLimitsConfig) -> ExtendedRiskLimits:
        """Build extended risk limits from `apex.config.RiskLimitsConfig`."""
        return cls(
            daily_reset_hour_utc=limits.daily_reset_hour_utc,
            rolling_drawdown_action=limits.rolling_drawdown_action,
            rolling_drawdown_soft_risk_multiplier=(
                limits.rolling_drawdown_soft_risk_multiplier
            ),
            require_target_for_rr=limits.require_target_for_rr,
            max_currency_risk_pct=limits.max_currency_risk_pct,
            max_correlated_risk_pct=limits.max_correlated_risk_pct,
            max_margin_utilization_pct=limits.max_margin_utilization_pct,
            max_effective_leverage=limits.max_effective_leverage,
            max_clock_skew_seconds=limits.max_clock_skew_seconds,
        )


@dataclass(frozen=True, slots=True)
class ExposureCheckResult:
    """Result of a portfolio-level exposure, correlation, or margin check."""

    passed: bool
    reason_code: RiskReasonCode | None = None
    detail: str = ""


def default_correlation_group(instrument: Instrument) -> str:
    """Assign an instrument to its default correlation/concentration cluster."""
    base = instrument.base_currency.upper()
    quote = instrument.quote_currency.upper()
    if instrument.asset_class is AssetClass.CRYPTO:
        return "CRYPTO"
    if instrument.asset_class is AssetClass.METAL:
        return "METALS"
    if instrument.asset_class is AssetClass.ENERGY:
        return "ENERGY"
    if instrument.asset_class is AssetClass.INDEX:
        return "INDEX"
    # FX sub-clusters by dominant funding / commodity / safe-haven leg
    if "JPY" in (base, quote):
        return "FX_JPY"
    if "CHF" in (base, quote):
        return "FX_CHF"
    if "AUD" in (base, quote) or "NZD" in (base, quote):
        return "FX_ANTIPODEAN"
    if "USD" in (base, quote):
        return "FX_USD_MAJORS"
    return f"FX_{base}_{quote}"


def _resolve_group(
    symbol: str,
    spec: SymbolSpec,
    overrides: Mapping[str, str],
) -> str:
    if symbol in overrides:
        return overrides[symbol]
    return default_correlation_group(spec.instrument)


def _position_risk_or_fail(
    position: Position,
    profile: BrokerProfile,
    fx_to_usd: Mapping[str, float],
) -> tuple[SymbolSpec, float]:
    spec = profile.symbols.get(position.symbol)
    if spec is None:
        msg = f"Missing broker symbol spec for open position {position.symbol}"
        raise RiskVetoError(msg)
    risk_usd = compute_position_risk_usd(position, spec, fx_to_usd)
    return spec, risk_usd


def check_currency_exposure(
    *,
    candidate_symbol: str,
    candidate_spec: SymbolSpec,
    candidate_risk_usd: float,
    open_positions: Sequence[Position],
    equity_usd: float,
    profile: BrokerProfile,
    fx_to_usd: Mapping[str, float],
    max_currency_risk_pct: float,
) -> ExposureCheckResult:
    """Enforce per-currency aggregate open-risk cap across base and quote legs."""
    cap_usd = equity_usd * (max_currency_risk_pct / 100.0)
    exposure_by_ccy: dict[str, float] = defaultdict(float)

    for pos in open_positions:
        pos_spec, pos_risk = _position_risk_or_fail(pos, profile, fx_to_usd)
        for ccy in {
            pos_spec.instrument.base_currency.upper(),
            pos_spec.instrument.quote_currency.upper(),
        }:
            exposure_by_ccy[ccy] += pos_risk

    cand_ccys = {
        candidate_spec.instrument.base_currency.upper(),
        candidate_spec.instrument.quote_currency.upper(),
    }
    for ccy in sorted(cand_ccys):
        projected = exposure_by_ccy[ccy] + candidate_risk_usd
        if projected > cap_usd + 1e-9:
            return ExposureCheckResult(
                passed=False,
                reason_code=RiskReasonCode.CURRENCY_EXPOSURE_CAP,
                detail=(
                    f"{candidate_symbol} currency {ccy} projected risk "
                    f"USD {projected:.2f} > cap USD {cap_usd:.2f} "
                    f"({max_currency_risk_pct:.2f}%)"
                ),
            )
    return ExposureCheckResult(passed=True)


def check_correlation_concentration(
    *,
    candidate_symbol: str,
    candidate_spec: SymbolSpec,
    candidate_risk_usd: float,
    open_positions: Sequence[Position],
    equity_usd: float,
    profile: BrokerProfile,
    fx_to_usd: Mapping[str, float],
    max_correlated_risk_pct: float,
    correlation_groups: Mapping[str, str] = MappingProxyType({}),
) -> ExposureCheckResult:
    """Enforce maximum aggregate open risk within any correlation cluster."""
    cap_usd = equity_usd * (max_correlated_risk_pct / 100.0)
    group_risk: dict[str, float] = defaultdict(float)

    for pos in open_positions:
        pos_spec, pos_risk = _position_risk_or_fail(pos, profile, fx_to_usd)
        grp = _resolve_group(pos.symbol, pos_spec, correlation_groups)
        group_risk[grp] += pos_risk

    cand_group = _resolve_group(candidate_symbol, candidate_spec, correlation_groups)
    projected = group_risk[cand_group] + candidate_risk_usd
    if projected > cap_usd + 1e-9:
        return ExposureCheckResult(
            passed=False,
            reason_code=RiskReasonCode.CORRELATION_CONCENTRATION_CAP,
            detail=(
                f"{candidate_symbol} cluster {cand_group} projected risk "
                f"USD {projected:.2f} > cap USD {cap_usd:.2f} "
                f"({max_correlated_risk_pct:.2f}%)"
            ),
        )
    return ExposureCheckResult(passed=True)


def check_margin_and_leverage(
    *,
    candidate_symbol: str,
    candidate_spec: SymbolSpec,
    candidate_lots: float,
    candidate_entry_price: float,
    open_positions: Sequence[Position],
    equity_usd: float,
    profile: BrokerProfile,
    fx_to_usd: Mapping[str, float],
    max_margin_utilization_pct: float,
    max_effective_leverage: float,
) -> ExposureCheckResult:
    """Verify projected margin and effective leverage against broker limits."""
    total_notional = compute_notional_usd(
        candidate_lots,
        candidate_entry_price,
        candidate_spec,
        fx_to_usd,
    )
    for pos in open_positions:
        pos_spec = profile.symbols.get(pos.symbol)
        if pos_spec is None:
            msg = f"Missing broker symbol spec for open position {pos.symbol}"
            raise RiskVetoError(msg)
        total_notional += compute_notional_usd(
            pos.lots,
            pos.entry_price,
            pos_spec,
            fx_to_usd,
        )

    effective_leverage = (
        total_notional / equity_usd if equity_usd > 0.0 else float("inf")
    )
    leverage_cap = min(float(profile.leverage), max_effective_leverage)
    if effective_leverage > leverage_cap + 1e-9:
        return ExposureCheckResult(
            passed=False,
            reason_code=RiskReasonCode.LEVERAGE_EXCEEDED,
            detail=(
                f"{candidate_symbol} projected leverage {effective_leverage:.2f}x "
                f"> cap {leverage_cap:.2f}x (broker {profile.leverage}x)"
            ),
        )

    required_margin = compute_required_margin_usd(total_notional, profile.leverage)
    max_margin_usd = equity_usd * (max_margin_utilization_pct / 100.0)
    if required_margin > max_margin_usd + 1e-9:
        return ExposureCheckResult(
            passed=False,
            reason_code=RiskReasonCode.MARGIN_INSUFFICIENT,
            detail=(
                f"{candidate_symbol} required margin USD {required_margin:.2f} "
                f"> limit USD {max_margin_usd:.2f} ({max_margin_utilization_pct:.1f}%)"
            ),
        )

    return ExposureCheckResult(passed=True)
