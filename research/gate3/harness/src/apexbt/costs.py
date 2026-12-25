"""Transaction costs, spreads, slippage, swaps/financing, and weekend gap handling."""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from apexbt.broker import BrokerProfile
from apexbt.config import CostConfig, SwapRateConfig
from apexbt.types import Side

WEEKDAY_MAP: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def effective_spread_price(
    symbol: str,
    bar_spread: float | None,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> float:
    """Return full bid-ask spread in price units after applying spread_stress_mult."""
    base_spread: float
    if bar_spread is not None and math.isfinite(bar_spread) and bar_spread >= 0.0:
        base_spread = float(bar_spread)
    else:
        spec = profile.get_symbol(symbol)
        if spec is not None and spec.spread_typical is not None and spec.spread_typical >= 0.0:
            base_spread = float(spec.spread_typical)
        else:
            base_spread = float(cost_cfg.default_spread_price_units.get(symbol, 0.0))
    return base_spread * cost_cfg.spread_stress_mult


def slippage_per_side_price(
    symbol: str,
    spread_price: float,
    cost_cfg: CostConfig,
    is_weekend_gap: bool = False,
) -> float:
    """Return adverse slippage per side in price units."""
    if symbol in cost_cfg.slippage_price_units:
        base = float(cost_cfg.slippage_price_units[symbol])
    else:
        base = spread_price * cost_cfg.default_slippage_spread_frac
    mult = cost_cfg.weekend_gap_slippage_mult if is_weekend_gap else 1.0
    return max(0.0, base * mult)


def is_weekend_gap_bar(prev_ts: datetime | None, cur_ts: datetime) -> bool:
    """Detect whether a bar follows a weekend closure gap (>= 36h spanning Sat/Sun)."""
    if prev_ts is None:
        return False
    delta = cur_ts - prev_ts
    if delta >= timedelta(hours=36):
        d = prev_ts
        while d < cur_ts:
            if d.weekday() in (5, 6):
                return True
            d += timedelta(hours=12)
    return False


def apply_entry_fill_price(
    side: Side,
    mid_open: float,
    spread_price: float,
    slippage_price: float,
) -> float:
    """Compute realistic entry execution price from mid open, half-spread, and slippage."""
    adverse = 0.5 * spread_price + slippage_price
    if side == Side.LONG:
        return mid_open + adverse
    return mid_open - adverse


def apply_exit_fill_price(
    side: Side,
    mid_price: float,
    spread_price: float,
    slippage_price: float,
) -> float:
    """Compute realistic exit execution price from mid price, half-spread, and slippage."""
    adverse = 0.5 * spread_price + slippage_price
    if side == Side.LONG:
        return mid_price - adverse
    return mid_price + adverse


def round_trip_commission_usd(
    symbol: str,
    lots: float,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> float:
    """Return round-trip commission in USD."""
    if cost_cfg.commission_per_lot_per_side_override is not None:
        rt_acct = 2.0 * cost_cfg.commission_per_lot_per_side_override * lots
        return profile.account_ccy_to_usd(rt_acct)
    return profile.commission_round_trip_usd(symbol, lots)


def estimate_round_trip_cost_usd(
    symbol: str,
    lots: float,
    bar_spread: float | None,
    val_per_price_per_lot_usd: float,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> float:
    """Estimate round-trip spread + slippage + commission in USD for risk budgeting."""
    sp = effective_spread_price(symbol, bar_spread, profile, cost_cfg)
    slip = slippage_per_side_price(symbol, sp, cost_cfg, is_weekend_gap=False)
    price_cost_usd = (sp + 2.0 * slip) * val_per_price_per_lot_usd * lots
    comm_usd = round_trip_commission_usd(symbol, lots, profile, cost_cfg)
    return price_cost_usd + comm_usd


def triple_swap_weekday_for_symbol(
    symbol: str,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> int:
    """Resolve triple-swap weekday (0=Mon..6=Sun) from broker profile or CostConfig."""
    spec = profile.get_symbol(symbol)
    if spec is not None and spec.swap_rollover_3days:
        key = spec.swap_rollover_3days.strip().lower()
        if key in WEEKDAY_MAP:
            return WEEKDAY_MAP[key]
    return cost_cfg.triple_swap_weekday


def daily_swap_usd(
    symbol: str,
    side: Side,
    lots: float,
    mid_price: float,
    val_per_price_per_lot_usd: float,
    rollover_ts: datetime,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> float:
    """Compute overnight swap/financing PnL in USD for one rollover (positive = credit)."""
    swap_cfg: SwapRateConfig | None = cost_cfg.swaps.get(symbol)
    triple_day = triple_swap_weekday_for_symbol(symbol, profile, cost_cfg)
    mult = 3.0 if rollover_ts.weekday() == triple_day else 1.0

    if swap_cfg is not None:
        if swap_cfg.mode == "rate_diff":
            notional_usd = mid_price * val_per_price_per_lot_usd * lots
            diff = swap_cfg.base_rate_annual - swap_cfg.quote_rate_annual
            signed_rate = diff if side == Side.LONG else -diff
            net_annual_rate = signed_rate - abs(swap_cfg.broker_markup_annual)
            return notional_usd * (net_annual_rate / 365.0) * mult
        pts = swap_cfg.long_points_per_day if side == Side.LONG else swap_cfg.short_points_per_day
        return pts * val_per_price_per_lot_usd * lots * mult

    spec = profile.get_symbol(symbol)
    if spec is not None:
        raw_pts = spec.swap_long if side == Side.LONG else spec.swap_short
        if raw_pts is not None:
            pt = spec.point_size or 1.0
            return (raw_pts * pt) * val_per_price_per_lot_usd * lots * mult

    return 0.0
