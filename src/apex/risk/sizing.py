"""Fixed-fractional ATR position sizing, FX conversion, and margin math.

Matches `research/gate3/harness/src/apexbt/risk.py` and `apexbt/broker.py`
strictly: lot sizes are rounded DOWN to `lot_step`, missing broker specs or FX
rates fail closed, and minimum-lot violations reject the order.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from apex.brokers import BrokerProfile, SymbolSpec
from apex.domain import Position, RiskVetoError, Side
from apex.risk.reasons import RiskReasonCode

__all__ = [
    "SizingResult",
    "compute_notional_usd",
    "compute_position_risk_usd",
    "compute_required_margin_usd",
    "estimate_spread_cost_per_lot_usd",
    "min_stop_distance_price",
    "resolve_currency_to_usd",
    "round_volume_down",
    "size_fixed_fractional",
    "value_per_price_unit_per_lot_usd",
]


@dataclass(frozen=True, slots=True)
class SizingResult:
    """Outcome of fixed-fractional lot sizing for a candidate order."""

    approved: bool
    lots: float
    risk_usd: float
    stop_distance: float
    target_distance: float | None
    estimated_rt_cost_usd: float
    reason_code: RiskReasonCode
    detail: str = ""
    used_min_lot_exception: bool = False


def resolve_currency_to_usd(
    currency: str,
    fx_to_usd: Mapping[str, float],
) -> float:
    """Return USD value of 1 unit of `currency`, or raise `RiskVetoError`.

    Resolution order matches `apexbt.broker.resolve_ccy_to_usd`:
    1. USD -> 1.0, USC (US cents) -> 0.01
    2. Direct currency key in `fx_to_usd` (e.g. `{"JPY": 0.0067}`)
    3. Direct pair `{CCY}USD` (e.g. `EURUSD`)
    4. Inverse pair `USD{CCY}` (e.g. `USDJPY` -> `1 / USDJPY`)
    """
    ccy = currency.strip().upper()
    if not ccy:
        msg = "Empty currency code cannot be converted to USD"
        raise RiskVetoError(msg)
    if ccy == "USD":
        return 1.0
    if ccy == "USC":
        return 0.01

    if ccy in fx_to_usd:
        rate = float(fx_to_usd[ccy])
        if math.isfinite(rate) and rate > 0.0:
            return rate
        msg = f"Non-positive or non-finite FX rate for {ccy}: {rate}"
        raise RiskVetoError(msg)

    direct = f"{ccy}USD"
    if direct in fx_to_usd:
        rate = float(fx_to_usd[direct])
        if math.isfinite(rate) and rate > 0.0:
            return rate
        msg = f"Non-positive or non-finite FX rate for {direct}: {rate}"
        raise RiskVetoError(msg)

    inverse = f"USD{ccy}"
    if inverse in fx_to_usd:
        rate = float(fx_to_usd[inverse])
        if math.isfinite(rate) and rate > 0.0:
            return 1.0 / rate
        msg = f"Non-positive or non-finite FX rate for {inverse}: {rate}"
        raise RiskVetoError(msg)

    msg = f"Missing FX conversion rate from {ccy} to USD"
    raise RiskVetoError(msg)


def value_per_price_unit_per_lot_usd(
    spec: SymbolSpec,
    fx_to_usd: Mapping[str, float],
) -> float:
    """Return USD PnL for a 1.0 price move on 1.0 broker lot.

    Equals `contract_size * quote_ccy_to_usd`. Fails closed via
    `RiskVetoError` if contract_size is invalid or FX conversion is missing.
    """
    contract_size = float(spec.instrument.contract_size)
    if not math.isfinite(contract_size) or contract_size <= 0.0:
        msg = f"Invalid contract_size for {spec.canonical_symbol}: {contract_size}"
        raise RiskVetoError(msg)
    quote_to_usd = resolve_currency_to_usd(spec.instrument.quote_currency, fx_to_usd)
    return contract_size * quote_to_usd


def round_volume_down(
    raw_lots: float,
    lot_step: float,
    max_lot: float | None = None,
) -> float:
    """Round lot size strictly DOWN to `lot_step`, optionally capped at `max_lot`.

    Matches `apexbt.broker.BrokerProfile.round_volume_down`.
    """
    if not math.isfinite(raw_lots) or raw_lots <= 0.0:
        return 0.0
    if not math.isfinite(lot_step) or lot_step <= 0.0:
        msg = f"lot_step must be positive and finite, got {lot_step}"
        raise RiskVetoError(msg)
    steps = math.floor(raw_lots / lot_step + 1e-12)
    lots = steps * lot_step
    if max_lot is not None and lots > max_lot:
        max_steps = math.floor(max_lot / lot_step + 1e-12)
        lots = max_steps * lot_step
    decimals = max(0, -math.floor(math.log10(lot_step))) if lot_step < 1.0 else 0
    return round(lots, decimals + 2)


def min_stop_distance_price(
    spec: SymbolSpec,
    *,
    point_size_ratio: float = 0.1,
) -> float:
    """Return broker minimum stop distance in price units from `stops_level_points`.

    Standard 5-digit/3-digit brokers define 1 pip = 10 points (`point_size_ratio=0.1`).
    """
    if spec.stops_level_points <= 0:
        return 0.0
    point_size = (
        spec.point_size
        if spec.point_size is not None
        else spec.instrument.pip_size * point_size_ratio
    )
    return float(spec.stops_level_points) * point_size


def estimate_spread_cost_per_lot_usd(
    spec: SymbolSpec,
    val_per_price_lot_usd: float,
    *,
    bar_spread_price: float | None = None,
    slippage_spread_frac: float = 0.15,
    spread_stress_mult: float = 1.0,
) -> float:
    """Estimate round-trip transaction cost per 1.0 lot in USD.

    Combines spread (bar spread if supplied, else typical spread from broker
    spec), symmetric per-side slippage, and round-trip broker commission.
    """
    if (
        bar_spread_price is not None
        and math.isfinite(bar_spread_price)
        and bar_spread_price >= 0.0
    ):
        spread_price = float(bar_spread_price) * spread_stress_mult
    else:
        spread_price = (
            max(0.0, float(spec.typical_spread_pips))
            * float(spec.instrument.pip_size)
            * spread_stress_mult
        )
    slippage_rt_price = 2.0 * spread_price * max(0.0, slippage_spread_frac)
    spread_and_slip_usd = (spread_price + slippage_rt_price) * val_per_price_lot_usd
    commission_rt_usd = max(0.0, float(spec.commission_per_lot_usd))
    return spread_and_slip_usd + commission_rt_usd


def compute_position_risk_usd(
    position: Position,
    spec: SymbolSpec,
    fx_to_usd: Mapping[str, float],
) -> float:
    """Compute stop-loss risk in USD for an existing open `Position`."""
    stop = float(position.stop_price)
    entry = float(position.entry_price)
    stop_dist = abs(entry - stop)
    if not math.isfinite(stop_dist) or (stop_dist <= 0.0 and stop <= 0.0):
        msg = f"Open position {position.position_id} has invalid stop distance"
        raise RiskVetoError(msg)
    if stop > 0.0 and math.isfinite(stop) and math.isfinite(entry):
        # Breakeven or profit-locking stop: the stop cannot realise a loss, so
        # the position carries zero open risk (never negative).
        loss_dist = entry - stop if position.side is Side.LONG else stop - entry
        if loss_dist <= 0.0:
            return 0.0
    val_per_price_lot = value_per_price_unit_per_lot_usd(spec, fx_to_usd)
    return float(position.lots) * stop_dist * val_per_price_lot


def compute_notional_usd(
    lots: float,
    price: float,
    spec: SymbolSpec,
    fx_to_usd: Mapping[str, float],
) -> float:
    """Compute USD notional value of `lots` at `price` for `spec`."""
    if not math.isfinite(lots) or lots < 0.0:
        msg = f"Invalid lots for notional calculation: {lots}"
        raise RiskVetoError(msg)
    if not math.isfinite(price) or price <= 0.0:
        msg = f"Invalid price for notional calculation: {price}"
        raise RiskVetoError(msg)
    val_per_price_lot = value_per_price_unit_per_lot_usd(spec, fx_to_usd)
    return float(lots) * float(price) * val_per_price_lot


def compute_required_margin_usd(notional_usd: float, leverage: int) -> float:
    """Compute required margin in USD for `notional_usd` at `leverage`."""
    if leverage <= 0:
        msg = f"Broker leverage must be positive, got {leverage}"
        raise RiskVetoError(msg)
    return float(notional_usd) / float(leverage)


def size_fixed_fractional(
    *,
    symbol: str,
    equity_usd: float,
    current_open_risk_usd: float,
    stop_distance: float,
    target_distance: float | None,
    requested_lots: float | None,
    spec: SymbolSpec,
    profile: BrokerProfile,
    fx_to_usd: Mapping[str, float],
    max_risk_per_trade_frac: float,
    max_aggregate_risk_frac: float,
    strength: float = 1.0,
    vol_scale: float = 1.0,
    include_costs_in_risk_budget: bool = True,
    bar_spread_price: float | None = None,
    rt_cost_per_lot_override_usd: float | None = None,
    max_lot: float | None = None,
    allow_min_lot_exception: bool = False,
    min_lot_exception_max_risk_frac: float = 0.0,
    min_lot_exception_max_concurrent: int = 0,
    open_min_lot_exceptions: int = 0,
) -> SizingResult:
    """Compute fixed-fractional lot size rounded DOWN to `lot_step`.

    Reproduces `apexbt.risk.evaluate_and_size_order` sizing logic exactly.
    When `requested_lots` is provided (from an `OrderIntent`), the approved
    size is `min(requested_lots_rounded_down, budget_lots)` so the Risk
    Authority can approve as-is or resize down, but never size UP beyond what
    the intent requested.
    """
    _ = profile  # Reserved for profile-level overrides/validation.
    clamped_strength = min(1.0, max(0.0, float(strength)))
    clamped_vol = min(1.0, max(0.0, float(vol_scale)))
    if clamped_strength <= 0.0 or clamped_vol <= 0.0:
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            reason_code=RiskReasonCode.ZERO_SCALING,
            detail=(
                f"Zero scaling (strength={clamped_strength}, vol_scale={clamped_vol})"
            ),
        )

    per_trade_budget = (
        equity_usd * max_risk_per_trade_frac * clamped_strength * clamped_vol
    )
    max_agg_budget = equity_usd * max_aggregate_risk_frac
    remaining_agg_budget = max_agg_budget - current_open_risk_usd

    exception_enabled = (
        allow_min_lot_exception
        and min_lot_exception_max_concurrent >= 1
        and min_lot_exception_max_risk_frac > max_risk_per_trade_frac
    )

    if remaining_agg_budget <= 1e-9 and not exception_enabled:
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            reason_code=RiskReasonCode.AGGREGATE_RISK_CAP,
            detail=(
                f"Open risk USD {current_open_risk_usd:.2f} "
                f">= cap USD {max_agg_budget:.2f}"
            ),
        )

    try:
        val_per_price_lot = value_per_price_unit_per_lot_usd(spec, fx_to_usd)
    except RiskVetoError as exc:
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            reason_code=RiskReasonCode.MISSING_FX_RATE,
            detail=str(exc),
        )

    stop_risk_per_lot = stop_distance * val_per_price_lot
    if rt_cost_per_lot_override_usd is not None:
        rt_cost_per_lot = max(0.0, float(rt_cost_per_lot_override_usd))
    elif include_costs_in_risk_budget:
        rt_cost_per_lot = estimate_spread_cost_per_lot_usd(
            spec,
            val_per_price_lot,
            bar_spread_price=bar_spread_price,
        )
    else:
        rt_cost_per_lot = 0.0

    total_risk_per_lot = stop_risk_per_lot + rt_cost_per_lot
    min_lot = float(spec.instrument.min_lot)
    lot_step = float(spec.instrument.lot_step)
    min_lot_risk = min_lot * total_risk_per_lot
    effective_max_lot = max_lot if max_lot is not None else spec.max_lot

    # Owner minimum-lot risk exception (ADR-0012): when broker min_lot exceeds
    # the standard 1% per-trade budget, admit at most ONE concurrent exception
    # trade sized at exactly min_lot if min_lot_risk <= 3.5% of equity and
    # current_open_risk + min_lot_risk <= max(2.0%, 3.5% + 1.0%) = 4.5%.
    if min_lot_risk > per_trade_budget + 1e-9 and exception_enabled:
        exception_cap_usd = equity_usd * min_lot_exception_max_risk_frac
        if min_lot_risk > exception_cap_usd + 1e-9:
            return SizingResult(
                approved=False,
                lots=0.0,
                risk_usd=min_lot_risk,
                stop_distance=stop_distance,
                target_distance=target_distance,
                estimated_rt_cost_usd=min_lot * rt_cost_per_lot,
                reason_code=RiskReasonCode.MIN_LOT_EXCEEDS_BUDGET,
                detail=(
                    f"{symbol} min-lot risk USD {min_lot_risk:.2f} "
                    f"> exception cap USD {exception_cap_usd:.2f}"
                ),
            )
        if open_min_lot_exceptions >= min_lot_exception_max_concurrent:
            return SizingResult(
                approved=False,
                lots=0.0,
                risk_usd=min_lot_risk,
                stop_distance=stop_distance,
                target_distance=target_distance,
                estimated_rt_cost_usd=min_lot * rt_cost_per_lot,
                reason_code=RiskReasonCode.MIN_LOT_EXCEPTION_LIMIT_REACHED,
                detail=(
                    f"Open min-lot exception trades {open_min_lot_exceptions} "
                    f">= max {min_lot_exception_max_concurrent}"
                ),
            )
        exception_agg_cap_frac = max(
            max_aggregate_risk_frac,
            min_lot_exception_max_risk_frac + max_risk_per_trade_frac,
        )
        exception_agg_cap_usd = equity_usd * exception_agg_cap_frac
        if current_open_risk_usd + min_lot_risk > exception_agg_cap_usd + 1e-9:
            return SizingResult(
                approved=False,
                lots=0.0,
                risk_usd=min_lot_risk,
                stop_distance=stop_distance,
                target_distance=target_distance,
                estimated_rt_cost_usd=min_lot * rt_cost_per_lot,
                reason_code=RiskReasonCode.AGGREGATE_RISK_CAP,
                detail=(
                    f"Open risk USD {current_open_risk_usd:.2f} + exception "
                    f"USD {min_lot_risk:.2f} > exception aggregate cap "
                    f"USD {exception_agg_cap_usd:.2f}"
                ),
            )
        if requested_lots is not None:
            req_rounded = round_volume_down(
                requested_lots, lot_step, max_lot=effective_max_lot
            )
            if req_rounded < min_lot - 1e-12:
                return SizingResult(
                    approved=False,
                    lots=0.0,
                    risk_usd=0.0,
                    stop_distance=stop_distance,
                    target_distance=target_distance,
                    estimated_rt_cost_usd=0.0,
                    reason_code=RiskReasonCode.BELOW_MIN_LOT,
                    detail=f"Requested lots {req_rounded:.4f} < min_lot {min_lot:.4f}",
                )
        return SizingResult(
            approved=True,
            lots=min_lot,
            risk_usd=min_lot_risk,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=min_lot * rt_cost_per_lot,
            reason_code=RiskReasonCode.APPROVED_MIN_LOT_EXCEPTION,
            detail=(
                f"Min-lot exception {min_lot:.4f} lots (risk USD {min_lot_risk:.2f} / "
                f"exception cap USD {exception_cap_usd:.2f})"
            ),
            used_min_lot_exception=True,
        )

    if remaining_agg_budget <= 1e-9:
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            reason_code=RiskReasonCode.AGGREGATE_RISK_CAP,
            detail=(
                f"Open risk USD {current_open_risk_usd:.2f} "
                f">= cap USD {max_agg_budget:.2f}"
            ),
        )

    eff_budget = min(per_trade_budget, remaining_agg_budget)

    if min_lot_risk > eff_budget + 1e-9:
        reason = (
            RiskReasonCode.AGGREGATE_RISK_CAP
            if min_lot_risk <= per_trade_budget + 1e-9
            else RiskReasonCode.MIN_LOT_EXCEEDS_BUDGET
        )
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=min_lot_risk,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=min_lot * rt_cost_per_lot,
            reason_code=reason,
            detail=(
                f"{symbol} min-lot risk USD {min_lot_risk:.2f} "
                f"> budget USD {eff_budget:.2f}"
            ),
        )

    raw_budget_lots = (
        eff_budget / total_risk_per_lot if total_risk_per_lot > 0.0 else 0.0
    )
    budget_lots = round_volume_down(
        raw_budget_lots, lot_step, max_lot=effective_max_lot
    )

    if requested_lots is not None:
        req_rounded = round_volume_down(
            requested_lots, lot_step, max_lot=effective_max_lot
        )
        lots = min(budget_lots, req_rounded)
        resized = lots < requested_lots - 1e-12
    else:
        lots = budget_lots
        resized = False

    if lots < min_lot - 1e-12:
        return SizingResult(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=stop_distance,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            reason_code=RiskReasonCode.BELOW_MIN_LOT,
            detail=f"Rounded lots {lots:.4f} < min_lot {min_lot:.4f}",
        )

    actual_risk_usd = lots * total_risk_per_lot
    est_rt_cost = lots * rt_cost_per_lot
    code = RiskReasonCode.APPROVED_RESIZED if resized else RiskReasonCode.APPROVED
    return SizingResult(
        approved=True,
        lots=lots,
        risk_usd=actual_risk_usd,
        stop_distance=stop_distance,
        target_distance=target_distance,
        estimated_rt_cost_usd=est_rt_cost,
        reason_code=code,
        detail=(
            f"Sized {lots:.4f} lots (risk USD {actual_risk_usd:.2f} / "
            f"budget USD {eff_budget:.2f})"
        ),
    )
