"""Pure trade-management invariants, broker normalisation, and cost-buffer math.

Enforces the non-negotiable protection invariants:
- Never widen a stop beyond initial risk or loosen relative to confirmed stop.
- Never increase position size.
- Normalise prices to broker tick size without loosening protection.
- Respect broker stops_level_price and freeze_level_price against closing-side quote.
- Respect min_lot and lot_step on partial closes.
"""

from __future__ import annotations

import math

from apex.domain import Side
from apex.domain.trade_management import BrokerSpecView, ManagedPosition, QuoteView

__all__ = [
    "check_broker_distance",
    "clamp_monotonic_stop",
    "cost_buffered_breakeven",
    "is_stop_monotonic",
    "normalise_partial_lots",
    "normalise_stop_price",
    "normalise_target_price",
    "validate_initial_stop",
]

_EPS = 1e-12


def is_stop_monotonic(pos: ManagedPosition, proposed_stop: float) -> bool:
    """Return True iff `proposed_stop` never loosens vs confirmed or initial stop."""
    if not math.isfinite(proposed_stop):
        return False
    if pos.side is Side.LONG:
        if proposed_stop < pos.initial_stop - _EPS:
            return False
        return not (
            pos.confirmed_stop is not None and proposed_stop < pos.confirmed_stop - _EPS
        )
    if proposed_stop > pos.initial_stop + _EPS:
        return False
    return not (
        pos.confirmed_stop is not None and proposed_stop > pos.confirmed_stop + _EPS
    )


def clamp_monotonic_stop(pos: ManagedPosition, proposed_stop: float) -> float:
    """Clamp `proposed_stop` so it never loosens vs initial or confirmed stop."""
    floor_or_ceil = pos.initial_stop
    if pos.confirmed_stop is not None:
        floor_or_ceil = (
            max(floor_or_ceil, pos.confirmed_stop)
            if pos.side is Side.LONG
            else min(floor_or_ceil, pos.confirmed_stop)
        )
    if pos.side is Side.LONG:
        return max(proposed_stop, floor_or_ceil)
    return min(proposed_stop, floor_or_ceil)


def cost_buffered_breakeven(
    pos: ManagedPosition, round_trip_cost_price: float
) -> float:
    """Return net-of-cost break-even price (gaps/slippage can still cause a loss)."""
    cost = max(0.0, round_trip_cost_price)
    if pos.side is Side.LONG:
        return pos.entry_price + cost
    return pos.entry_price - cost


def normalise_stop_price(
    proposed_stop: float, side: Side, spec: BrokerSpecView
) -> float:
    """Round `proposed_stop` to `spec.tick_size` toward the protective side.

    For LONG, protective side is UP (ceil); for SHORT, protective side is DOWN (floor).
    """
    ticks = proposed_stop / spec.tick_size
    if side is Side.LONG:
        rounded_ticks = math.ceil(ticks - 1e-9)
    else:
        rounded_ticks = math.floor(ticks + 1e-9)
    return round(rounded_ticks * spec.tick_size, spec.digits)


def normalise_target_price(
    proposed_target: float, side: Side, spec: BrokerSpecView
) -> float:
    """Round `proposed_target` to `spec.tick_size` toward the conservative side.

    For LONG, conservative target is DOWN (floor); for SHORT, UP (ceil).
    """
    ticks = proposed_target / spec.tick_size
    if side is Side.LONG:
        rounded_ticks = math.floor(ticks + 1e-9)
    else:
        rounded_ticks = math.ceil(ticks - 1e-9)
    return round(rounded_ticks * spec.tick_size, spec.digits)


def check_broker_distance(
    price: float,
    side: Side,
    quote: QuoteView,
    spec: BrokerSpecView,
    *,
    is_stop: bool,
) -> tuple[bool, str]:
    """Check broker `stops_level_price` and `freeze_level_price` against closing quote.

    Returns `(is_valid, reason_code)`.
    """
    if not math.isfinite(price) or price <= 0:
        return False, "INVALID_PRICE"
    ref = quote.closing_side(side)
    min_dist = max(spec.stops_level_price, spec.freeze_level_price)

    if is_stop:
        if side is Side.LONG:
            if price >= ref - _EPS:
                return False, "STOP_WRONG_SIDE_OF_MARKET"
            if (ref - price) < min_dist - _EPS:
                return False, "BROKER_DISTANCE"
        else:
            if price <= ref + _EPS:
                return False, "STOP_WRONG_SIDE_OF_MARKET"
            if (price - ref) < min_dist - _EPS:
                return False, "BROKER_DISTANCE"
    else:
        if side is Side.LONG:
            if price <= ref + _EPS:
                return False, "TARGET_WRONG_SIDE_OF_MARKET"
            if (price - ref) < min_dist - _EPS:
                return False, "BROKER_DISTANCE"
        else:
            if price >= ref - _EPS:
                return False, "TARGET_WRONG_SIDE_OF_MARKET"
            if (ref - price) < min_dist - _EPS:
                return False, "BROKER_DISTANCE"

    return True, "OK"


def validate_initial_stop(
    entry_price: float,
    stop_price: float,
    side: Side,
    spec: BrokerSpecView,
    quote: QuoteView | None = None,
) -> tuple[bool, str]:
    """Validate that an initial stop is finite, on the loss side, and broker-valid."""
    if not (math.isfinite(entry_price) and math.isfinite(stop_price)):
        return False, "NON_FINITE_PRICE"
    if stop_price <= 0:
        return False, "NON_POSITIVE_STOP"
    if side is Side.LONG and stop_price >= entry_price:
        return False, "INITIAL_STOP_NOT_BELOW_ENTRY"
    if side is Side.SHORT and stop_price <= entry_price:
        return False, "INITIAL_STOP_NOT_ABOVE_ENTRY"
    if quote is not None:
        return check_broker_distance(stop_price, side, quote, spec, is_stop=True)
    return True, "OK"


def normalise_partial_lots(
    requested_lots: float, confirmed_lots: float, spec: BrokerSpecView
) -> float:
    """Normalise a partial-close lot size respecting `lot_step`, `min_lot`, and cap.

    Returns `0.0` if no valid partial close can be formed without either violating
    `min_lot` on the closed chunk or leaving an unclosable sub-`min_lot` residual
    (unless the request closes the full position). Never exceeds `confirmed_lots`.
    """
    if (
        not math.isfinite(requested_lots)
        or requested_lots <= 0
        or confirmed_lots <= _EPS
    ):
        return 0.0
    capped = min(requested_lots, confirmed_lots)
    steps = math.floor((capped / spec.lot_step) + 1e-9)
    normalised = round(steps * spec.lot_step, 8)
    if normalised < spec.min_lot - _EPS:
        return 0.0
    remaining = round(confirmed_lots - normalised, 8)
    if remaining <= _EPS:
        return round(confirmed_lots, 8)
    if remaining < spec.min_lot - _EPS:
        # Reduce partial close so residual remains >= min_lot.
        max_partial = confirmed_lots - spec.min_lot
        if max_partial < spec.min_lot - _EPS:
            return 0.0
        adj_steps = math.floor((max_partial / spec.lot_step) + 1e-9)
        adj = round(adj_steps * spec.lot_step, 8)
        return adj if adj >= spec.min_lot - _EPS else 0.0
    return normalised
