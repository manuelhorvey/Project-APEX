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
        live_med = (
            spec.spread_observed_median
            if spec is not None and cost_cfg.spread_source == "median_live"
            else None
        )
        if live_med is not None and live_med >= 0.0:
            base_spread = float(live_med)
        elif spec is not None and spec.spread_typical is not None and spec.spread_typical >= 0.0:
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


PRICE_BASES: tuple[str, ...] = ("mid", "bid", "ask")


def price_basis_for_symbol(symbol: str, cost_cfg: CostConfig) -> str:
    """Price basis of ``symbol``'s bars: per-symbol override, else the global setting."""
    basis = cost_cfg.price_basis_by_symbol.get(symbol, cost_cfg.price_basis)
    if basis not in PRICE_BASES:
        raise ValueError(f"price basis must be one of {PRICE_BASES}, got {basis!r} ({symbol})")
    return basis


def quote_offsets(basis: str, spread_price: float) -> tuple[float, float]:
    """Return (bid - recorded, ask - recorded) for bars stored on ``basis``.

    mid: (-s/2, +s/2); bid: (0, +s); ask: (-s, 0).
    """
    if basis == "mid":
        return -0.5 * spread_price, 0.5 * spread_price
    if basis == "bid":
        return 0.0, spread_price
    if basis == "ask":
        return -spread_price, 0.0
    raise ValueError(f"price basis must be one of {PRICE_BASES}, got {basis!r}")


def trigger_offset(side: Side, basis: str, spread_price: float) -> float:
    """Offset added to recorded bar prices before comparing with stop/target levels.

    Long positions close on the bid, short positions on the ask. With the legacy "mid" basis
    the offset is zero for both sides (bars compared directly, as in published results).
    """
    if basis == "mid":
        return 0.0
    bid_off, ask_off = quote_offsets(basis, spread_price)
    return bid_off if side == Side.LONG else ask_off


def apply_entry_fill_price(
    side: Side,
    mid_open: float,
    spread_price: float,
    slippage_price: float,
    basis: str = "mid",
) -> float:
    """Entry execution price from the recorded bar open, spread, slippage and price basis.

    Longs buy at the ask, shorts sell at the bid, plus adverse slippage.
    """
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side == Side.LONG:
        return mid_open + ask_off + slippage_price
    return mid_open + bid_off - slippage_price


def apply_exit_fill_price(
    side: Side,
    mid_price: float,
    spread_price: float,
    slippage_price: float,
    basis: str = "mid",
) -> float:
    """Exit execution price from a recorded bar price (open/close), spread, slippage, basis.

    Longs sell at the bid, shorts buy back at the ask, minus/plus adverse slippage.
    """
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side == Side.LONG:
        return mid_price + bid_off - slippage_price
    return mid_price + ask_off + slippage_price


def stop_or_target_fill_price(
    side: Side,
    level_price: float,
    spread_price: float,
    slippage_price: float,
    basis: str = "mid",
) -> float:
    """Fill price when a stop/target level is touched intrabar.

    Legacy "mid": the level is treated as a mid price and the exit pays half the spread.
    "bid"/"ask": the level is expressed on the side that triggers it (bid for longs, ask for
    shorts), so only slippage is added.
    """
    if basis == "mid":
        return apply_exit_fill_price(side, level_price, spread_price, slippage_price, "mid")
    if side == Side.LONG:
        return level_price - slippage_price
    return level_price + slippage_price


def entry_adverse_price(
    side: Side, spread_price: float, slippage_price: float, basis: str = "mid"
) -> float:
    """Adverse distance between the recorded open and the entry fill (for cost reporting)."""
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side == Side.LONG:
        return ask_off + slippage_price
    return -bid_off + slippage_price


def exit_adverse_price(
    side: Side, spread_price: float, slippage_price: float, basis: str = "mid"
) -> float:
    """Adverse distance between the recorded price and a signal/flatten exit fill."""
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side == Side.LONG:
        return -bid_off + slippage_price
    return ask_off + slippage_price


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


def is_seven_day_swap_symbol(
    symbol: str,
    profile: BrokerProfile,
    cost_cfg: CostConfig,
) -> bool:
    """Whether swap is charged every calendar day (seven-day market such as crypto)."""
    if cost_cfg.seven_day_swap_symbols is not None:
        return symbol in cost_cfg.seven_day_swap_symbols
    spec = profile.get_symbol(symbol)
    return bool(spec is not None and spec.trades_7_days)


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
    if mult != 1.0 and is_seven_day_swap_symbol(symbol, profile, cost_cfg):
        # Seven-day markets charge Saturday and Sunday individually: no triple day.
        mult = 1.0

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
