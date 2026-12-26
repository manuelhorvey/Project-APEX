"""Execution cost, slippage, latency, price-basis, and swap models for WP-10.

Ports and extends the verified cost semantics from `apexbt.costs` with
deterministic seeded stochastic models for realistic execution simulation.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from apex.brokers import SymbolSpec
from apex.data.sessions import (
    SessionSchedule,
    is_bar_in_session,
    resolve_broker_session_schedule,
)
from apex.domain import Bar, Order, Side

__all__ = [
    "FixedLatencyModel",
    "InstrumentSimSpec",
    "LogNormalLatencyModel",
    "PriceBasis",
    "SpreadSlippageModel",
    "SwapCalculator",
    "SwapRateSpec",
    "apply_entry_fill_price",
    "apply_exit_fill_price",
    "is_weekend_bar",
    "is_weekend_gap",
    "quote_offsets",
    "stop_or_target_fill_price",
    "trigger_offset",
]


class PriceBasis(StrEnum):
    """Price basis of recorded OHLC bars."""

    MID = "mid"
    BID = "bid"
    ASK = "ask"


def quote_offsets(basis: PriceBasis, spread_price: float) -> tuple[float, float]:
    """Return `(bid - recorded, ask - recorded)` offsets for bars on `basis`."""
    if basis is PriceBasis.MID:
        return -0.5 * spread_price, 0.5 * spread_price
    if basis is PriceBasis.BID:
        return 0.0, spread_price
    return -spread_price, 0.0


def trigger_offset(side: Side, basis: PriceBasis, spread_price: float) -> float:
    """Offset added to recorded bar prices before comparing stop/target levels."""
    if basis is PriceBasis.MID:
        return 0.0
    bid_off, ask_off = quote_offsets(basis, spread_price)
    return bid_off if side is Side.LONG else ask_off


def apply_entry_fill_price(
    side: Side,
    recorded_price: float,
    spread_price: float,
    slippage_price: float,
    basis: PriceBasis = PriceBasis.MID,
) -> float:
    """Compute entry fill price (long buys ask + slip; short sells bid - slip)."""
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side is Side.LONG:
        return recorded_price + ask_off + slippage_price
    return recorded_price + bid_off - slippage_price


def apply_exit_fill_price(
    side: Side,
    recorded_price: float,
    spread_price: float,
    slippage_price: float,
    basis: PriceBasis = PriceBasis.MID,
) -> float:
    """Compute exit fill price (long sells bid - slip; short covers ask + slip)."""
    bid_off, ask_off = quote_offsets(basis, spread_price)
    if side is Side.LONG:
        return recorded_price + bid_off - slippage_price
    return recorded_price + ask_off + slippage_price


def stop_or_target_fill_price(
    side: Side,
    level_price: float,
    spread_price: float,
    slippage_price: float,
    basis: PriceBasis = PriceBasis.MID,
) -> float:
    """Compute fill price when an intrabar stop or target level is triggered."""
    if basis is PriceBasis.MID:
        return apply_exit_fill_price(
            side,
            level_price,
            spread_price,
            slippage_price,
            PriceBasis.MID,
        )
    if side is Side.LONG:
        return level_price - slippage_price
    return level_price + slippage_price


def is_weekend_bar(
    ts: datetime,
    *,
    symbol: str = "",
    bar_duration_hours: float = 0.0,
    schedule: SessionSchedule | None = None,
) -> bool:
    """Return True if `ts` falls inside the instrument's weekend closure (UTC)."""
    if schedule is not None or symbol:
        return not is_bar_in_session(
            symbol or "EURUSD",
            ts,
            bar_duration_hours=bar_duration_hours,
            schedule=schedule,
        )
    wd = ts.weekday()
    if wd == 5:
        return True
    if wd == 6 and ts.hour < 21:
        return True
    return wd == 4 and ts.hour >= 22


def is_weekend_gap(prev_ts: datetime | None, cur_ts: datetime) -> bool:
    """Detect whether `cur_ts` follows a weekend gap (>= 36h spanning Sat/Sun)."""
    if prev_ts is None:
        return False
    if cur_ts - prev_ts < timedelta(hours=36):
        return False
    cursor = prev_ts
    while cursor < cur_ts:
        if cursor.weekday() in (5, 6):
            return True
        cursor += timedelta(hours=12)
    return False


@dataclass(frozen=True, slots=True)
class SwapRateSpec:
    """Swap/financing configuration for a single instrument."""

    mode: str = "points"
    long_points_per_day: float = 0.0
    short_points_per_day: float = 0.0
    base_rate_annual: float = 0.0
    quote_rate_annual: float = 0.0
    broker_markup_annual: float = 0.0


@dataclass(frozen=True, slots=True)
class InstrumentSimSpec:
    """Broker and market microstructure specification for simulating one symbol."""

    symbol: str
    pip_size: float = 0.0001
    point_size: float = 0.00001
    contract_size: float = 100_000.0
    min_lot: float = 0.01
    lot_step: float = 0.01
    max_lot: float = 100.0
    stops_level_points: int = 0
    typical_spread: float = 0.0
    commission_per_lot_per_side_usd: float = 0.0
    val_per_price_per_lot_usd: float = 100_000.0
    trades_7_days: bool = False
    triple_swap_weekday: int = 2  # Wednesday
    price_basis: PriceBasis = PriceBasis.BID
    swap: SwapRateSpec = SwapRateSpec()
    max_fill_lots_per_bar: float | None = None
    session_schedule: SessionSchedule | None = None
    quote_currency: str = "USD"
    quote_to_usd: float = 1.0

    @classmethod
    def from_symbol_spec(
        cls,
        spec: SymbolSpec,
        *,
        point_size: float | None = None,
        max_lot: float | None = None,
        stops_level_points: int | None = None,
        trades_7_days: bool = False,
        price_basis: PriceBasis = PriceBasis.BID,
        val_per_price_per_lot_usd: float | None = None,
        swap: SwapRateSpec | None = None,
        max_fill_lots_per_bar: float | None = None,
        session_schedule: SessionSchedule | None = None,
        broker_name: str | None = None,
    ) -> InstrumentSimSpec:
        """Build an `InstrumentSimSpec` from a canonical `apex.brokers.SymbolSpec`."""
        inst = spec.instrument
        pt = (
            point_size
            if point_size is not None
            else (
                spec.point_size if spec.point_size is not None else inst.pip_size * 0.1
            )
        )
        resolved_max_lot = (
            max_lot
            if max_lot is not None
            else (spec.max_lot if spec.max_lot is not None else 100.0)
        )
        resolved_stops = (
            stops_level_points
            if stops_level_points is not None
            else spec.stops_level_points
        )
        vpp = (
            val_per_price_per_lot_usd
            if val_per_price_per_lot_usd is not None
            else inst.contract_size
        )
        return cls(
            symbol=spec.canonical_symbol,
            pip_size=inst.pip_size,
            point_size=pt,
            contract_size=inst.contract_size,
            min_lot=inst.min_lot,
            lot_step=inst.lot_step,
            max_lot=resolved_max_lot,
            stops_level_points=resolved_stops,
            typical_spread=spec.typical_spread_pips * inst.pip_size,
            commission_per_lot_per_side_usd=spec.commission_per_lot_usd * 0.5,
            val_per_price_per_lot_usd=vpp,
            quote_currency=inst.quote_currency,
            trades_7_days=trades_7_days,
            price_basis=price_basis,
            swap=swap if swap is not None else SwapRateSpec(),
            max_fill_lots_per_bar=max_fill_lots_per_bar,
            session_schedule=(
                session_schedule
                if session_schedule is not None
                else (
                    SessionSchedule(trades_24_7=True)
                    if trades_7_days
                    else resolve_broker_session_schedule(
                        spec.canonical_symbol, broker_name
                    )
                )
            ),
        )


class SpreadSlippageModel:
    """Deterministic slippage model with spread fraction, volatility, and jitter."""

    def __init__(
        self,
        *,
        seed: int = 42,
        spread_fraction: float = 0.25,
        volatility_fraction: float = 0.0,
        jitter_fraction: float = 0.0,
        weekend_gap_multiplier: float = 2.0,
        fallback_spread: float = 0.0,
    ) -> None:
        if spread_fraction < 0.0 or volatility_fraction < 0.0 or jitter_fraction < 0.0:
            msg = "Slippage fractions must be non-negative"
            raise ValueError(msg)
        self._rng = random.Random(seed)  # noqa: S311
        self._spread_fraction = spread_fraction
        self._volatility_fraction = volatility_fraction
        self._jitter_fraction = jitter_fraction
        self._weekend_gap_multiplier = weekend_gap_multiplier
        self._fallback_spread = fallback_spread

    def compute_slippage(
        self,
        order: Order,
        bar: Bar,
        *,
        effective_spread: float | None = None,
        is_weekend_gap_bar: bool = False,
    ) -> float:
        """Return adverse slippage (>= 0) in price units for `order` on `bar`."""
        _ = order
        spread = (
            effective_spread
            if effective_spread is not None and math.isfinite(effective_spread)
            else (
                bar.spread
                if bar.spread is not None
                and math.isfinite(bar.spread)
                and bar.spread > 0.0
                else self._fallback_spread
            )
        )
        bar_range = max(0.0, bar.high - bar.low)
        base = spread * self._spread_fraction + bar_range * self._volatility_fraction
        if self._jitter_fraction > 0.0 and base > 0.0:
            jitter = self._rng.uniform(0.0, self._jitter_fraction)
            base *= 1.0 + jitter
        if is_weekend_gap_bar:
            base *= self._weekend_gap_multiplier
        return max(0.0, base)


class FixedLatencyModel:
    """Deterministic constant-latency model (in milliseconds)."""

    def __init__(self, latency_ms: float = 50.0) -> None:
        if latency_ms < 0.0:
            msg = "latency_ms must be non-negative"
            raise ValueError(msg)
        self._latency_ms = latency_ms

    def sample_latency_ms(self, order: Order) -> float:
        """Return constant configured latency in milliseconds."""
        _ = order
        return self._latency_ms


class LogNormalLatencyModel:
    """Deterministic seeded log-normal round-trip latency model (milliseconds)."""

    def __init__(
        self,
        *,
        base_latency_ms: float = 50.0,
        sigma: float = 0.35,
        seed: int = 42,
        max_latency_ms: float = 2_000.0,
    ) -> None:
        if base_latency_ms <= 0.0:
            msg = "base_latency_ms must be strictly positive"
            raise ValueError(msg)
        if sigma < 0.0:
            msg = "sigma must be non-negative"
            raise ValueError(msg)
        self._base = base_latency_ms
        self._sigma = sigma
        self._max = max_latency_ms
        self._rng = random.Random(seed)  # noqa: S311

    def sample_latency_ms(self, order: Order) -> float:
        """Sample simulated round-trip latency in milliseconds."""
        _ = order
        if self._sigma == 0.0:
            return min(self._base, self._max)
        mu = math.log(self._base)
        sampled = self._rng.lognormvariate(mu, self._sigma)
        return min(max(1.0, sampled), self._max)


class SwapCalculator:
    """Computes overnight swap/financing PnL in USD (+credit, -cost).

    Handles 7-day markets (e.g. BTCUSD) without triple-swap double-charging,
    matching the audited Wave 1 cost-model fix in `apexbt.costs`.
    """

    def daily_swap_usd(
        self,
        *,
        spec: InstrumentSimSpec,
        side: Side,
        lots: float,
        mid_price: float,
        rollover_ts: datetime,
    ) -> float:
        """Compute swap PnL in USD for a single rollover at `rollover_ts`."""
        mult = 3.0 if rollover_ts.weekday() == spec.triple_swap_weekday else 1.0
        if mult != 1.0 and spec.trades_7_days:
            # 7-day symbols charge Sat/Sun individually; never triple-charge.
            mult = 1.0

        swap = spec.swap
        if swap.mode == "rate_diff":
            notional_usd = mid_price * spec.val_per_price_per_lot_usd * lots
            diff = swap.base_rate_annual - swap.quote_rate_annual
            signed_rate = diff if side is Side.LONG else -diff
            net_annual = signed_rate - abs(swap.broker_markup_annual)
            return notional_usd * (net_annual / 365.0) * mult

        pts = (
            swap.long_points_per_day if side is Side.LONG else swap.short_points_per_day
        )
        return (pts * spec.point_size) * spec.val_per_price_per_lot_usd * lots * mult
