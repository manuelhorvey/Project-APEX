"""Broker-agnostic profile loader, symbol mapper, and currency/sizing converter.

Implements Gate 2 ADR-0003: fail closed on missing sizing fields unless explicit,
auditable ResearchOverrides are supplied for offline research.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from apexbt.config import ResearchOverrides


class BrokerSpecError(ValueError):
    """Raised when a broker profile or symbol spec is missing required sizing fields."""


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Normalized instrument specification for a single broker profile."""

    canonical: str
    broker_symbol: str | None
    offered: bool
    contract_size: float | None
    volume_min: float | None
    volume_step: float | None
    volume_max: float | None
    tick_size: float | None
    tick_value: float | None
    digits: int | None
    spread_typical: float | None
    swap_long: float | None
    swap_short: float | None
    swap_rollover_3days: str | None
    stops_level: int | None
    currency_base: str | None
    currency_profit: str | None
    commission_per_lot_per_side_acct: float
    applied_overrides: tuple[str, ...] = ()
    spread_observed_median: float | None = None  # median live H1 spread, price units
    trades_7_days: bool = False  # trades (and charges swap) on Saturday as well

    @property
    def point_size(self) -> float | None:
        if self.digits is None:
            return None
        return float(10.0 ** (-self.digits))

    @property
    def min_stop_distance(self) -> float:
        """Minimum stop distance in price units from SYMBOL_TRADE_STOPS_LEVEL."""
        if self.stops_level is None or self.stops_level <= 0:
            return 0.0
        pt = self.point_size
        if pt is None:
            return 0.0
        return float(self.stops_level) * pt

    def check_sizing_ready(self) -> list[str]:
        """Return list of missing required sizing fields (empty means ready)."""
        missing: list[str] = []
        if not self.offered:
            missing.append("offered=False")
        if self.contract_size is None or self.contract_size <= 0:
            missing.append("SYMBOL_TRADE_CONTRACT_SIZE")
        if self.volume_min is None or self.volume_min <= 0:
            missing.append("SYMBOL_VOLUME_MIN")
        if self.volume_step is None or self.volume_step <= 0:
            missing.append("SYMBOL_VOLUME_STEP")
        if not self.currency_profit:
            missing.append("SYMBOL_CURRENCY_PROFIT")
        return missing


@dataclass(slots=True)
class BrokerProfile:
    """Broker account and symbol specifications."""

    profile_id: str
    broker: str
    account_type: str
    account_currency: str  # e.g. 'USD', 'USC'
    account_currency_unit_factor: float  # 1.0 for USD, 100.0 for USC (cent)
    commission_per_lot_per_side_acct: float
    symbol_suffix: str
    symbols: dict[str, SymbolSpec]
    broker_to_canonical: dict[str, str] = field(default_factory=dict)
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.broker_to_canonical:
            self.broker_to_canonical = {
                spec.broker_symbol: canon
                for canon, spec in self.symbols.items()
                if spec.broker_symbol
            }

    @property
    def is_cent_account(self) -> bool:
        return self.account_currency_unit_factor > 1.0 or self.account_currency.upper() == "USC"

    def to_broker_symbol(self, canonical: str) -> str | None:
        spec = self.symbols.get(canonical)
        return spec.broker_symbol if spec else None

    def to_canonical_symbol(self, broker_symbol: str) -> str | None:
        return self.broker_to_canonical.get(broker_symbol)

    def get_symbol(self, canonical: str) -> SymbolSpec | None:
        return self.symbols.get(canonical)

    def require_sizing_spec(self, canonical: str) -> SymbolSpec:
        """Fail closed if symbol is absent, not offered, or missing required sizing fields."""
        spec = self.symbols.get(canonical)
        if spec is None:
            raise BrokerSpecError(f"Symbol {canonical!r} not in profile {self.profile_id!r}")
        missing = spec.check_sizing_ready()
        if missing:
            raise BrokerSpecError(
                f"Fail-closed sizing check failed for {canonical} on {self.profile_id}: "
                f"missing {', '.join(missing)}"
            )
        return spec

    def usd_to_account_ccy(self, amount_usd: float) -> float:
        """Convert USD amount to account display currency (e.g. $5 -> 500 USC on cent)."""
        return amount_usd * self.account_currency_unit_factor

    def account_ccy_to_usd(self, amount_acct: float) -> float:
        """Convert account display currency (USD or USC) to USD."""
        return amount_acct / self.account_currency_unit_factor

    def value_per_price_unit_per_lot_usd(
        self,
        canonical: str,
        fx_to_usd: dict[str, float],
    ) -> float:
        """USD PnL for a 1.0 price move on 1.0 broker lot.

        Uses live MT5 tick_value/tick_size when both are populated; otherwise uses
        contract_size * profit_ccy_to_usd (which equals tick_value/tick_size for standard
        quoted FX, metals, energies, and crypto CFDs).

        Note on cent accounts (e.g. Exness Standard Cent):
        In Exness Cent profiles, contract_size is already scaled by 1/100 (e.g. 1,000 for
        EURUSDc vs 100,000 for EURUSDm; 1 oz for XAUUSDc vs 100 oz for XAUUSDm).
        Therefore 1 cent lot * 1,000 units * 0.0001 move = $0.10 USD (= 10 USC).
        If tick_value is supplied in account display currency (USC), dividing by
        account_currency_unit_factor converts it to USD.
        """
        spec = self.require_sizing_spec(canonical)
        if spec.tick_size is not None and spec.tick_value is not None:
            if spec.tick_size <= 0 or spec.tick_value <= 0:
                raise BrokerSpecError(
                    f"Invalid tick_size/tick_value for {canonical}: "
                    f"{spec.tick_size}/{spec.tick_value}"
                )
            val_acct = spec.tick_value / spec.tick_size
            return self.account_ccy_to_usd(val_acct)

        assert spec.contract_size is not None
        assert spec.currency_profit is not None
        conv = resolve_ccy_to_usd(spec.currency_profit, fx_to_usd)
        return spec.contract_size * conv

    def round_volume_down(self, canonical: str, raw_lots: float) -> float:
        """Round lot size strictly DOWN to SYMBOL_VOLUME_STEP, capped at SYMBOL_VOLUME_MAX."""
        spec = self.require_sizing_spec(canonical)
        assert spec.volume_step is not None
        if raw_lots <= 0.0:
            return 0.0
        steps = math.floor(raw_lots / spec.volume_step + 1e-12)
        lots = steps * spec.volume_step
        if spec.volume_max is not None and lots > spec.volume_max:
            max_steps = math.floor(spec.volume_max / spec.volume_step + 1e-12)
            lots = max_steps * spec.volume_step
        decimals = (
            max(0, -int(math.floor(math.log10(spec.volume_step)))) if spec.volume_step < 1 else 0
        )
        return round(lots, decimals + 2)

    def commission_round_trip_usd(self, canonical: str, lots: float) -> float:
        """Round-trip commission in USD for given lot size."""
        spec = self.require_sizing_spec(canonical)
        rt_acct = 2.0 * spec.commission_per_lot_per_side_acct * lots
        return self.account_ccy_to_usd(rt_acct)


def resolve_ccy_to_usd(ccy: str, fx_prices: dict[str, float]) -> float:
    """Return USD value of 1 unit of ccy using canonical pair prices or direct rates."""
    c = ccy.upper()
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
    raise BrokerSpecError(f"Missing FX conversion rate from {c} to USD")


def load_profile(
    path: str | Path,
    overrides: ResearchOverrides | None = None,
) -> BrokerProfile:
    """Load a broker profile JSON conforming to Gate 2 broker-profile-schema.md."""
    p = Path(path)
    raw = json.loads(p.read_text(encoding="utf-8"))
    acct = raw["account"]
    unit_factor = float(acct.get("account_currency_unit_factor", 1.0))
    comm_model = acct.get("commission_model") or {}
    acct_comm = float(comm_model.get("per_lot_per_side_account_ccy") or 0.0)

    ov = overrides or ResearchOverrides()
    symbols: dict[str, SymbolSpec] = {}
    for canon, s in raw["symbols"].items():
        applied: list[str] = []
        vstep = s.get("SYMBOL_VOLUME_STEP")
        if vstep is None and ov.volume_step_fallback is not None and s.get("offered", False):
            vstep = ov.volume_step_fallback
            applied.append(f"SYMBOL_VOLUME_STEP={vstep}")

        stops_lvl = s.get("SYMBOL_TRADE_STOPS_LEVEL")
        if stops_lvl is None and ov.stops_level_points_fallback is not None:
            stops_lvl = ov.stops_level_points_fallback
            applied.append(f"SYMBOL_TRADE_STOPS_LEVEL={stops_lvl}")

        digits = s.get("SYMBOL_DIGITS")
        if digits is None and canon in ov.digits_fallback:
            digits = ov.digits_fallback[canon]
            applied.append(f"SYMBOL_DIGITS={digits}")

        comm_override = s.get("commission_override")
        sym_comm = float(comm_override) if comm_override is not None else acct_comm

        symbols[canon] = SymbolSpec(
            canonical=canon,
            broker_symbol=s.get("broker_symbol"),
            offered=bool(s.get("offered", False)),
            contract_size=_opt_float(s.get("SYMBOL_TRADE_CONTRACT_SIZE")),
            volume_min=_opt_float(s.get("SYMBOL_VOLUME_MIN")),
            volume_step=_opt_float(vstep),
            volume_max=_opt_float(s.get("SYMBOL_VOLUME_MAX")),
            tick_size=_opt_float(s.get("SYMBOL_TRADE_TICK_SIZE")),
            tick_value=_opt_float(s.get("SYMBOL_TRADE_TICK_VALUE")),
            digits=_opt_int(digits),
            spread_typical=_opt_float(s.get("spread_typical_published")),
            swap_long=_opt_float(s.get("SYMBOL_SWAP_LONG")),
            swap_short=_opt_float(s.get("SYMBOL_SWAP_SHORT")),
            swap_rollover_3days=s.get("SYMBOL_SWAP_ROLLOVER3DAYS"),
            stops_level=_opt_int(stops_lvl),
            currency_base=s.get("SYMBOL_CURRENCY_BASE"),
            currency_profit=s.get("SYMBOL_CURRENCY_PROFIT"),
            commission_per_lot_per_side_acct=sym_comm,
            applied_overrides=tuple(applied),
            spread_observed_median=_opt_float(s.get("spread_observed_median_price")),
            trades_7_days=_trades_7_days(s, canon),
        )

    return BrokerProfile(
        profile_id=str(raw["profile_id"]),
        broker=str(acct.get("broker", "unknown")),
        account_type=str(acct.get("account_type", "unknown")),
        account_currency=str(acct.get("account_currency", "USD")),
        account_currency_unit_factor=unit_factor,
        commission_per_lot_per_side_acct=acct_comm,
        symbol_suffix=str(acct.get("symbol_suffix", "")),
        symbols=symbols,
        raw_metadata={
            "profile_schema_version": raw.get("profile_schema_version"),
            "profile_origin": raw.get("profile_origin"),
            "retrieved": raw.get("retrieved"),
            "source_path": str(p),
        },
    )


def _trades_7_days(s: dict[str, Any], canon: str) -> bool:
    """Whether a symbol trades seven days a week (swap charged every calendar day).

    Order: explicit ``trades_7_days`` field; observed sessions with Saturday bars; the broker
    path (``Crypto\\...``); otherwise crypto tickers (BTC/ETH) are assumed seven-day.
    """
    if s.get("trades_7_days") is not None:
        return bool(s["trades_7_days"])
    sessions = s.get("sessions")
    if isinstance(sessions, dict) and isinstance(sessions.get("weekly"), dict):
        weekly = sessions["weekly"]
        if "Saturday" in weekly:
            return bool(weekly.get("Saturday"))
    path = str(s.get("path") or "")
    if path.lower().startswith("crypto"):
        return True
    return canon.upper().startswith(("BTC", "ETH"))


def _opt_float(val: Any) -> float | None:
    if val is None:
        return None
    return float(val)


def _opt_int(val: Any) -> int | None:
    if val is None:
        return None
    return int(val)
