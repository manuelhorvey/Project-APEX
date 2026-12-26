"""Pre-trade execution hygiene gates for new entries only.

Spread caps, FX/metals rollover blackout, and helpers for structured skip
reasons. Open positions are never flattened or modified by these checks.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from types import MappingProxyType

from apex.brokers import SymbolSpec
from apex.data import CRYPTO_24_7_SYMBOLS
from apex.domain import Bar

__all__ = [
    "DEFAULT_SPREAD_CAPS_POINTS",
    "NFP_ENTRY_BLACKOUT",
    "ROLLOVER_BLACKOUT",
    "SPREAD_CAP",
    "SPREAD_UNAVAILABLE",
    "canonical_point_size",
    "is_nfp_event",
    "is_rollover_blackout",
    "spread_points",
    "spread_price_from_bar",
]

SPREAD_CAP = "SPREAD_CAP"
SPREAD_UNAVAILABLE = "SPREAD_UNAVAILABLE"
ROLLOVER_BLACKOUT = "ROLLOVER_BLACKOUT"
NFP_ENTRY_BLACKOUT = "NFP_ENTRY_BLACKOUT"

DEFAULT_SPREAD_CAPS_POINTS: Mapping[str, float] = MappingProxyType(
    {
        "USDJPY": 15.0,
        "AUDCAD": 35.0,
        "NZDJPY": 45.0,
        "GBPAUD": 45.0,
        "XAUUSD": 350.0,
        "BTCUSD": 3500.0,
    }
)

_CANONICAL_POINT_SIZE: Mapping[str, float] = MappingProxyType(
    {
        "USDJPY": 0.001,
        "NZDJPY": 0.001,
        "AUDCAD": 0.00001,
        "GBPAUD": 0.00001,
        "EURUSD": 0.00001,
        "XAUUSD": 0.01,
        "BTCUSD": 0.01,
    }
)

_NFP_TOKENS: tuple[str, ...] = (
    "NFP",
    "NONFARM",
    "NON-FARM",
    "PAYROLL",
    "PAYROLLS",
)


def canonical_point_size(symbol: str, spec: SymbolSpec | None = None) -> float:
    """Return the MT5 point size used to convert a price spread into points."""
    if spec is not None and spec.point_size is not None and spec.point_size > 0.0:
        return float(spec.point_size)
    canon = symbol.strip().upper()
    known = _CANONICAL_POINT_SIZE.get(canon)
    if known is not None:
        return known
    if spec is not None:
        pip = float(spec.instrument.pip_size)
        if pip > 0.0:
            return pip / 10.0
    if canon.endswith("JPY"):
        return 0.001
    return 0.00001


def spread_price_from_bar(bar: Bar | None, spec: SymbolSpec | None) -> float | None:
    """Resolve a finite positive spread in price units from the bar or profile."""
    if bar is not None and bar.spread is not None:
        spread = float(bar.spread)
        if math.isfinite(spread) and spread > 0.0:
            return spread
    if spec is None:
        return None
    typical = float(spec.typical_spread_pips) * float(spec.instrument.pip_size)
    if math.isfinite(typical) and typical > 0.0:
        return typical
    return None


def spread_points(
    spread_price: float,
    *,
    symbol: str,
    spec: SymbolSpec | None = None,
) -> float:
    """Convert a price-unit spread into broker points."""
    point = canonical_point_size(symbol, spec)
    if point <= 0.0 or not math.isfinite(spread_price):
        return float("inf")
    return float(spread_price) / point


def is_rollover_blackout(
    now: datetime,
    *,
    symbol: str,
    start_hour_utc: int = 21,
    end_hour_utc: int = 23,
) -> bool:
    """Return True when ``now`` is inside the FX/metals rollover entry window.

    The window is ``[start_hour_utc, end_hour_utc)``. 24/7 crypto symbols are
    exempt and must use the spread cap only.
    """
    canon = symbol.strip().upper()
    if canon in CRYPTO_24_7_SYMBOLS:
        return False
    hour = now.hour
    if start_hour_utc < end_hour_utc:
        return start_hour_utc <= hour < end_hour_utc
    return hour >= start_hour_utc or hour < end_hour_utc


def is_nfp_event(*, title: str, category: str = "", event_id: str = "") -> bool:
    """Return True when a calendar event is a Tier-1 NFP / payrolls release."""
    blob = f"{title} {category} {event_id}".upper()
    return any(token in blob for token in _NFP_TOKENS)
