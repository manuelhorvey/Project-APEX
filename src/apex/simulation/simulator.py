"""Realistic WP-10 ExecutionSimulator implementation.

Simulates order fills across market bars with:
- spread from `bar.spread` (when finite and > 0) or broker profile `typical_spread`
- bid/ask/mid price basis parity with `apexbt.costs`
- pluggable slippage and latency models (with latency-induced adverse drift)
- partial fills across multiple bars
- realistic broker rejections (min_lot, lot_step, max_lot, stops_level, market_closed,
  and optional stochastic reject_rate)
- overnight swap/financing including 7-day symbols
- fully deterministic seeded execution
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta

from apex.domain import (
    Bar,
    Fill,
    Order,
    OrderStatus,
    OrderType,
    Position,
    Side,
    Timeframe,
)
from apex.observability import MetricsRegistry, get_logger
from apex.simulation.interfaces import (
    LatencyModel,
    SimulationConfig,
    SimulationResult,
    SlippageModel,
)
from apex.simulation.models import (
    InstrumentSimSpec,
    LogNormalLatencyModel,
    SpreadSlippageModel,
    SwapCalculator,
    apply_entry_fill_price,
    is_weekend_bar,
    is_weekend_gap,
    quote_offsets,
)

__all__ = [
    "RealisticExecutionSimulator",
]

_LOGGER = get_logger("apex.simulation.simulator")

_TIMEFRAME_HOURS: dict[Timeframe, float] = {
    Timeframe.M15: 0.25,
    Timeframe.H1: 1.0,
    Timeframe.H4: 4.0,
    Timeframe.D1: 24.0,
}


class RealisticExecutionSimulator:
    """Deterministic, enterprise-grade WP-10 execution simulator."""

    def __init__(
        self,
        config: SimulationConfig | None = None,
        *,
        specs: Mapping[str, InstrumentSimSpec] | None = None,
        slippage_model: SlippageModel | None = None,
        latency_model: LatencyModel | None = None,
        spread_stress_mult: float = 1.0,
        latency_drift_per_sec_range_frac: float = 0.02,
        enforce_market_hours: bool = True,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._config = config if config is not None else SimulationConfig()
        self._specs: dict[str, InstrumentSimSpec] = (
            dict(specs) if specs is not None else {}
        )
        self._slippage_model: SlippageModel = (
            slippage_model
            if slippage_model is not None
            else SpreadSlippageModel(seed=self._config.seed)
        )
        self._latency_model: LatencyModel = (
            latency_model
            if latency_model is not None
            else LogNormalLatencyModel(
                base_latency_ms=max(1.0, self._config.base_latency_ms),
                seed=self._config.seed + 1,
            )
        )
        self._spread_stress_mult = spread_stress_mult
        self._latency_drift_frac = latency_drift_per_sec_range_frac
        self._enforce_market_hours = enforce_market_hours
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._swap_calc = SwapCalculator()
        self._rng = random.Random(self._config.seed + 2)  # noqa: S311

    @property
    def config(self) -> SimulationConfig:
        """Return immutable simulation configuration."""
        return self._config

    def register_spec(self, spec: InstrumentSimSpec) -> None:
        """Register or update an instrument simulation specification."""
        self._specs[spec.symbol] = spec

    def get_spec(self, symbol: str) -> InstrumentSimSpec:
        """Return registered spec for `symbol`, or a conservative default."""
        return self._specs.get(symbol, InstrumentSimSpec(symbol=symbol))

    def effective_spread(self, bar: Bar, spec: InstrumentSimSpec) -> float:
        """Resolve full bid-ask spread in price units from bar or broker profile."""
        if bar.spread is not None and math.isfinite(bar.spread) and bar.spread > 0.0:
            base = float(bar.spread)
        else:
            base = spec.typical_spread
        return max(0.0, base * self._spread_stress_mult)

    def simulate_order(
        self,
        order: Order,
        bars: Sequence[Bar],
    ) -> SimulationResult:
        """Simulate execution of `order` across `bars`."""
        self._metrics.inc("simulation.orders.total")
        latency_ms = self._latency_model.sample_latency_ms(order)
        self._metrics.observe("simulation.latency_ms", latency_ms)

        if not bars:
            return self._reject(order, latency_ms, "market_closed:no_bars")

        spec = self.get_spec(order.symbol)
        first_bar = bars[0]

        # 1. Lot-size & broker constraint checks.
        lot_err = self._validate_lots(order.lots, spec)
        if lot_err is not None:
            return self._reject(order, latency_ms, lot_err)

        # 2. Market-hours check for non-7-day symbols.
        if (
            self._enforce_market_hours
            and not spec.trades_7_days
            and is_weekend_bar(
                first_bar.timestamp,
                symbol=spec.symbol,
                bar_duration_hours=_TIMEFRAME_HOURS.get(first_bar.timeframe, 0.0),
                schedule=spec.session_schedule,
            )
        ):
            return self._reject(order, latency_ms, "market_closed:weekend")

        # 3. Stops-level check against initial reference price.
        spread0 = self.effective_spread(first_bar, spec)
        ref_entry = apply_entry_fill_price(
            order.side,
            first_bar.open,
            spread0,
            0.0,
            spec.price_basis,
        )
        stops_err = self._validate_stops_level(order, ref_entry, spec)
        if stops_err is not None:
            return self._reject(order, latency_ms, stops_err)

        # 4. Optional stochastic broker rejection (deterministic via seed).
        if (
            self._config.reject_rate > 0.0
            and self._rng.random() < self._config.reject_rate
        ):
            return self._reject(order, latency_ms, "broker_rejected:stochastic")

        # 5. Walk bars to fill order (handling MARKET/LIMIT/STOP + partial fills).
        remaining = order.lots
        fills: list[Fill] = []
        prev_ts = None

        for bar_idx, bar in enumerate(bars):
            if remaining <= 1e-9:
                break
            if (
                self._enforce_market_hours
                and not spec.trades_7_days
                and is_weekend_bar(
                    bar.timestamp,
                    symbol=spec.symbol,
                    bar_duration_hours=_TIMEFRAME_HOURS.get(bar.timeframe, 0.0),
                    schedule=spec.session_schedule,
                )
            ):
                prev_ts = bar.timestamp
                continue

            spread = self.effective_spread(bar, spec)
            trigger_price = self._order_trigger_price(order, bar, spread, spec)
            if trigger_price is None:
                prev_ts = bar.timestamp
                continue

            # Determine fill quantity on this bar (partial fills if capped).
            fill_lots = self._bar_fill_lots(remaining, spec)
            if fill_lots <= 0.0:
                prev_ts = bar.timestamp
                continue

            weekend_gap = is_weekend_gap(prev_ts, bar.timestamp)
            slip_price = self._compute_slippage(order, bar, spread, weekend_gap)

            # Latency-induced adverse price drift bounded by bar range.
            bar_range = max(0.0, bar.high - bar.low)
            latency_drift = min(
                bar_range * 0.5,
                (latency_ms / 1_000.0) * self._latency_drift_frac * bar_range,
            )
            total_slip = slip_price + latency_drift

            fill_price = apply_entry_fill_price(
                order.side,
                trigger_price,
                spread,
                total_slip,
                spec.price_basis,
            )
            quote_fx = (
                spec.quote_to_usd
                if math.isfinite(spec.quote_to_usd) and spec.quote_to_usd > 0.0
                else 1.0
            )
            commission_usd = spec.commission_per_lot_per_side_usd * fill_lots
            slippage_usd = (
                total_slip * spec.val_per_price_per_lot_usd * fill_lots * quote_fx
            )
            filled_at = bar.timestamp + timedelta(milliseconds=latency_ms)

            fills.append(
                Fill(
                    fill_id=f"{order.order_id}-f{bar_idx + 1}",
                    order_id=order.order_id,
                    symbol=order.symbol,
                    side=order.side,
                    lots=fill_lots,
                    fill_price=fill_price,
                    commission_usd=commission_usd,
                    slippage_usd=slippage_usd,
                    filled_at=filled_at,
                    signal_id=order.signal_id,
                    intent_id=order.intent_id,
                    risk_decision_id=order.risk_decision_id,
                    portfolio_weight=order.portfolio_weight,
                )
            )
            remaining = round(remaining - fill_lots, 8)
            prev_ts = bar.timestamp

        if not fills:
            updated = replace(order, status=OrderStatus.SUBMITTED)
            return SimulationResult(
                order=updated,
                fills=(),
                simulated_latency_ms=latency_ms,
                rejected_reason=None,
            )

        final_status = (
            OrderStatus.FILLED if remaining <= 1e-9 else OrderStatus.PARTIALLY_FILLED
        )
        self._metrics.inc(
            "simulation.orders.filled"
            if final_status is OrderStatus.FILLED
            else "simulation.orders.partially_filled"
        )
        updated_order = replace(
            order,
            status=final_status,
            broker_order_id=order.broker_order_id or f"sim-{order.order_id}",
        )
        return SimulationResult(
            order=updated_order,
            fills=tuple(fills),
            simulated_latency_ms=latency_ms,
            rejected_reason=None,
        )

    def simulate_overnight_swaps(
        self,
        position: Position,
        bars: Sequence[Bar],
    ) -> float:
        """Compute total swap/financing PnL in USD across calendar day rollovers."""
        spec = self.get_spec(position.symbol)
        total_swap = 0.0
        last_date = position.opened_at.date()
        for bar in bars:
            bar_date = bar.timestamp.date()
            if bar_date > last_date:
                total_swap += self._swap_calc.daily_swap_usd(
                    spec=spec,
                    side=position.side,
                    lots=position.lots,
                    mid_price=bar.close,
                    rollover_ts=bar.timestamp,
                )
                last_date = bar_date
        return total_swap

    def _validate_lots(self, lots: float, spec: InstrumentSimSpec) -> str | None:
        if lots < spec.min_lot - 1e-12:
            return f"min_lot:requested={lots:.6f}<min={spec.min_lot:.6f}"
        if lots > spec.max_lot + 1e-12:
            return f"max_lot:requested={lots:.6f}>max={spec.max_lot:.6f}"
        if spec.lot_step > 0.0:
            steps = (lots - spec.min_lot) / spec.lot_step
            if abs(steps - round(steps)) > 1e-6:
                return f"lot_step:requested={lots:.6f},step={spec.lot_step:.6f}"
        return None

    def _validate_stops_level(
        self,
        order: Order,
        ref_entry: float,
        spec: InstrumentSimSpec,
    ) -> str | None:
        if spec.stops_level_points <= 0:
            return None
        min_dist = spec.stops_level_points * spec.point_size
        if (
            order.stop_price is not None
            and abs(ref_entry - order.stop_price) < min_dist - 1e-12
        ):
            return (
                f"stops_level:stop_dist={abs(ref_entry - order.stop_price):.6f}"
                f"<min={min_dist:.6f}"
            )
        if (
            order.target_price is not None
            and abs(order.target_price - ref_entry) < min_dist - 1e-12
        ):
            return (
                f"stops_level:target_dist={abs(order.target_price - ref_entry):.6f}"
                f"<min={min_dist:.6f}"
            )
        return None

    def _order_trigger_price(
        self,
        order: Order,
        bar: Bar,
        spread: float,
        spec: InstrumentSimSpec,
    ) -> float | None:
        if order.order_type is OrderType.MARKET:
            return bar.open

        bid_off, ask_off = quote_offsets(spec.price_basis, spread)
        if order.order_type is OrderType.LIMIT:
            if order.target_price is None:
                return bar.open
            if order.side is Side.LONG:
                # Buy limit triggers if ask touches or goes below limit price.
                if bar.low + ask_off <= order.target_price:
                    return min(bar.open, order.target_price - ask_off)
                return None
            # Sell limit triggers if bid touches or exceeds limit price.
            if bar.high + bid_off >= order.target_price:
                return max(bar.open, order.target_price - bid_off)
            return None

        # OrderType.STOP
        if order.stop_price is None:
            return bar.open
        if order.side is Side.LONG:
            if bar.high + ask_off >= order.stop_price:
                return max(bar.open, order.stop_price - ask_off)
            return None
        if bar.low + bid_off <= order.stop_price:
            return min(bar.open, order.stop_price - bid_off)
        return None

    def _bar_fill_lots(self, remaining: float, spec: InstrumentSimSpec) -> float:
        if not self._config.partial_fill_enabled or spec.max_fill_lots_per_bar is None:
            return remaining
        cap = spec.max_fill_lots_per_bar
        if remaining <= cap + 1e-12:
            return remaining
        # Quantize partial fill down to lot_step (at least min_lot).
        raw = min(remaining, cap)
        if spec.lot_step > 0.0:
            steps = math.floor((raw - spec.min_lot + 1e-12) / spec.lot_step)
            if steps >= 0:
                return round(spec.min_lot + steps * spec.lot_step, 8)
        return round(raw, 8)

    def _compute_slippage(
        self,
        order: Order,
        bar: Bar,
        spread: float,
        is_weekend_gap_bar: bool,
    ) -> float:
        if isinstance(self._slippage_model, SpreadSlippageModel):
            return self._slippage_model.compute_slippage(
                order,
                bar,
                effective_spread=spread,
                is_weekend_gap_bar=is_weekend_gap_bar,
            )
        return self._slippage_model.compute_slippage(order, bar)

    def _reject(
        self,
        order: Order,
        latency_ms: float,
        reason: str,
    ) -> SimulationResult:
        self._metrics.inc("simulation.orders.rejected")
        _LOGGER.info(
            "Simulated broker rejected order",
            extra={
                "order_id": order.order_id,
                "symbol": order.symbol,
                "reason": reason,
            },
        )
        rejected = replace(order, status=OrderStatus.REJECTED)
        return SimulationResult(
            order=rejected,
            fills=(),
            simulated_latency_ms=latency_ms,
            rejected_reason=reason,
        )
