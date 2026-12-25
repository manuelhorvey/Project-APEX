"""Position sizing, tick-value, currency conversion, and lot-rounding helpers.

Matches `research/gate3/harness/src/apexbt/broker.py` fail-closed semantics.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from apex.brokers.profiles import ExtendedSymbolSpec, LoadedBrokerProfile
from apex.domain import BrokerError

__all__ = [
    "account_ccy_to_usd",
    "commission_round_trip_usd",
    "resolve_ccy_to_usd",
    "round_volume_down",
    "usd_to_account_ccy",
    "validate_lot_size",
    "value_per_price_unit_per_lot_usd",
]


def resolve_ccy_to_usd(ccy: str, fx_prices: Mapping[str, float]) -> float:
    """Return USD value of 1 unit of `ccy` from pair prices or direct rates."""
    c = ccy.strip().upper()
    if c == "USD":
        return 1.0
    if c == "USC":
        return 0.01
    if c in fx_prices and fx_prices[c] > 0:
        return float(fx_prices[c])
    direct = f"{c}USD"
    if direct in fx_prices and fx_prices[direct] > 0:
        return float(fx_prices[direct])
    inverse = f"USD{c}"
    if inverse in fx_prices and fx_prices[inverse] > 0:
        return 1.0 / float(fx_prices[inverse])
    msg = f"Missing FX conversion rate from {c} to USD"
    raise BrokerError(msg)


def usd_to_account_ccy(amount_usd: float, unit_factor: float) -> float:
    """Convert USD amount to account display currency (e.g. $5 -> 500 USC on cent)."""
    if unit_factor <= 0:
        msg = f"account_currency_unit_factor must be positive, got {unit_factor}"
        raise BrokerError(msg)
    return amount_usd * unit_factor


def account_ccy_to_usd(amount_acct: float, unit_factor: float) -> float:
    """Convert account display currency (USD or USC) to USD."""
    if unit_factor <= 0:
        msg = f"account_currency_unit_factor must be positive, got {unit_factor}"
        raise BrokerError(msg)
    return amount_acct / unit_factor


def value_per_price_unit_per_lot_usd(
    profile: LoadedBrokerProfile,
    canonical: str,
    fx_to_usd: Mapping[str, float],
) -> float:
    """Return USD PnL for a 1.0 price move on 1.0 broker lot (fail-closed)."""
    spec = profile.require_sizing_spec(canonical)
    if spec.tick_size is not None and spec.tick_value is not None:
        if spec.tick_size <= 0 or spec.tick_value <= 0:
            msg = (
                f"Invalid tick_size/tick_value for {canonical}: "
                f"{spec.tick_size}/{spec.tick_value}"
            )
            raise BrokerError(msg)
        val_acct = spec.tick_value / spec.tick_size
        return account_ccy_to_usd(val_acct, profile.account_currency_unit_factor)

    if spec.contract_size is None or not spec.currency_profit:
        msg = f"Missing contract_size or currency_profit for {canonical}"
        raise BrokerError(msg)
    conv = resolve_ccy_to_usd(spec.currency_profit, fx_to_usd)
    return spec.contract_size * conv


def round_volume_down(
    profile_or_spec: LoadedBrokerProfile | ExtendedSymbolSpec,
    raw_lots: float,
    canonical: str | None = None,
) -> float:
    """Round lot size strictly DOWN to `volume_step`, capped at `volume_max`."""
    if isinstance(profile_or_spec, LoadedBrokerProfile):
        if not canonical:
            msg = "canonical symbol is required when passing LoadedBrokerProfile"
            raise BrokerError(msg)
        spec = profile_or_spec.require_sizing_spec(canonical)
    else:
        spec = profile_or_spec
        missing = spec.check_sizing_ready()
        if missing:
            msg = f"Sizing spec not ready for {spec.canonical}: {', '.join(missing)}"
            raise BrokerError(msg)

    if spec.volume_step is None or spec.volume_step <= 0:
        msg = f"Invalid volume_step for {spec.canonical}"
        raise BrokerError(msg)
    if raw_lots <= 0.0:
        return 0.0

    steps = math.floor(raw_lots / spec.volume_step + 1e-12)
    lots = steps * spec.volume_step
    if spec.volume_max is not None and lots > spec.volume_max:
        max_steps = math.floor(spec.volume_max / spec.volume_step + 1e-12)
        lots = max_steps * spec.volume_step

    decimals = (
        max(0, -math.floor(math.log10(spec.volume_step)))
        if spec.volume_step < 1.0
        else 0
    )
    return round(lots, decimals + 2)


def validate_lot_size(spec: ExtendedSymbolSpec, lots: float) -> bool:
    """Return True iff `lots` is within [volume_min, volume_max] and on step."""
    if spec.check_sizing_ready():
        return False
    if spec.volume_min is None or spec.volume_step is None:
        return False
    if lots < spec.volume_min - 1e-12:
        return False
    if spec.volume_max is not None and lots > spec.volume_max + 1e-12:
        return False
    steps = lots / spec.volume_step
    return abs(steps - round(steps)) <= 1e-6


def commission_round_trip_usd(
    profile: LoadedBrokerProfile,
    canonical: str,
    lots: float,
) -> float:
    """Return round-trip commission in USD for `lots`."""
    spec = profile.require_sizing_spec(canonical)
    rt_acct = 2.0 * spec.commission_per_lot_per_side_acct * lots
    return account_ccy_to_usd(rt_acct, profile.account_currency_unit_factor)
