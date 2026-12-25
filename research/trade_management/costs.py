"""Transparent transaction-cost profiles for the 162-run harness."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Realistic default assumptions. These are research cost models, not live quotes.
# Spreads are price units. Swap is USD per lot per holding day.
REALISTIC_FALLBACK_SPREAD: dict[str, float] = {
    "USDJPY": 0.007,
    "NZDJPY": 0.010,
    "XAUUSD": 0.20,
    "BTCUSD": 4.48,
}

REALISTIC_SWAP_USD_PER_LOT_DAY: dict[str, tuple[float, float]] = {
    # (long, short) from documented Gate 3B / live-shadow swap assumptions.
    "NZDJPY": (-0.80, -0.20),
    "USDJPY": (-0.40, -0.10),
    "XAUUSD": (-0.50, 0.10),
    "BTCUSD": (-1.50, -1.50),
}


class CostProfileError(ValueError):
    """Raised when a cost profile cannot be resolved."""


@dataclass(frozen=True, slots=True)
class CostProfile:
    """Named spread, slippage, commission, and swap assumptions."""

    name: str
    use_bar_spread: bool
    slippage_ticks: float
    commission_per_lot_round_trip_usd: float
    fallback_spread: dict[str, float]
    swap_usd_per_lot_day: dict[str, tuple[float, float]]
    source: str

    def to_payload(self) -> dict[str, Any]:
        """Return a JSON-serialisable profile snapshot."""
        return {
            "name": self.name,
            "use_bar_spread": self.use_bar_spread,
            "slippage_ticks": self.slippage_ticks,
            "commission_per_lot_round_trip_usd": self.commission_per_lot_round_trip_usd,
            "fallback_spread": dict(sorted(self.fallback_spread.items())),
            "swap_usd_per_lot_day": {
                symbol: {"long": rates[0], "short": rates[1]}
                for symbol, rates in sorted(self.swap_usd_per_lot_day.items())
            },
            "source": self.source,
            "model": (
                "entry/exit fill worsened by half-spread plus slippage_ticks; "
                "round-trip commission in USD; overnight swap per holding day"
            ),
        }


def realistic_profile() -> CostProfile:
    """Return the default realistic spread+slippage+commission+swap profile."""
    return CostProfile(
        name="realistic",
        use_bar_spread=True,
        slippage_ticks=1.0,
        commission_per_lot_round_trip_usd=0.0,
        fallback_spread=dict(REALISTIC_FALLBACK_SPREAD),
        swap_usd_per_lot_day=dict(REALISTIC_SWAP_USD_PER_LOT_DAY),
        source="documented_exness_research_defaults",
    )


def zero_profile() -> CostProfile:
    """Return a zero-cost profile for isolated accounting tests."""
    return CostProfile(
        name="zero",
        use_bar_spread=False,
        slippage_ticks=0.0,
        commission_per_lot_round_trip_usd=0.0,
        fallback_spread={},
        swap_usd_per_lot_day={},
        source="explicit_zero_cost_profile",
    )


def load_cost_profile(name_or_path: str) -> CostProfile:
    """Resolve `realistic`, `zero`, or a JSON cost-profile path."""
    key = name_or_path.strip()
    if key in {"", "realistic", "default"}:
        return realistic_profile()
    if key == "zero":
        return zero_profile()
    path = Path(key)
    if not path.is_file():
        raise CostProfileError(
            "cost profile must be 'realistic', 'zero', or a readable JSON path"
        )
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise CostProfileError("cost profile JSON must be an object")
    fallback = {
        str(symbol).upper(): float(value)
        for symbol, value in dict(raw.get("fallback_spread") or {}).items()
    }
    swap_raw = dict(raw.get("swap_usd_per_lot_day") or {})
    swap: dict[str, tuple[float, float]] = {}
    for symbol, rates in swap_raw.items():
        if isinstance(rates, dict):
            swap[str(symbol).upper()] = (
                float(rates.get("long", 0.0)),
                float(rates.get("short", 0.0)),
            )
        elif isinstance(rates, (list, tuple)) and len(rates) == 2:
            swap[str(symbol).upper()] = (float(rates[0]), float(rates[1]))
    return CostProfile(
        name=str(raw.get("name") or path.stem),
        use_bar_spread=bool(raw.get("use_bar_spread", True)),
        slippage_ticks=float(raw.get("slippage_ticks", 1.0)),
        commission_per_lot_round_trip_usd=float(
            raw.get("commission_per_lot_round_trip_usd", 0.0)
        ),
        fallback_spread=fallback or dict(REALISTIC_FALLBACK_SPREAD),
        swap_usd_per_lot_day=swap or dict(REALISTIC_SWAP_USD_PER_LOT_DAY),
        source=str(path),
    )


def fallback_spread_for(profile: CostProfile, symbol: str, tick_size: float) -> float:
    """Return the profile fallback spread, or two ticks when unspecified."""
    key = symbol.strip().upper()
    if key in profile.fallback_spread:
        return float(profile.fallback_spread[key])
    if key.endswith("JPY"):
        return 0.010
    if key in {"XAUUSD", "BTCUSD"}:
        return 0.20 if key == "XAUUSD" else 5.0
    return max(tick_size * 12.0, 0.00012)
