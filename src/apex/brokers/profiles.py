"""Versioned broker profile schemas and JSON loader.

Ports `research/gate3/harness/src/apexbt/broker.py::load_profile` with
Pydantic v2 schema validation for Exness Standard, Exness Standard Cent,
Exness Pro, and IC Markets Standard profiles.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apex.brokers.interfaces import BrokerProfile, SymbolSpec
from apex.brokers.symbols import (
    ProfileSymbolMapper,
    default_pip_size,
    infer_asset_class,
    infer_currencies,
)
from apex.domain import BrokerError, Instrument
from apex.observability import get_logger

__all__ = [
    "BrokerAccountSchema",
    "BrokerProfileDocument",
    "BrokerSymbolSchema",
    "CommissionModelSchema",
    "ExtendedSymbolSpec",
    "JsonBrokerProfileLoader",
    "LoadedBrokerProfile",
    "ResearchOverrides",
    "default_profiles_dir",
]

_LOGGER = get_logger("apex.brokers.profiles")
_LEVERAGE_RATIO_RE = re.compile(r"1\s*:\s*(\d+)")


def default_profiles_dir() -> Path:
    """Return `$APEX_PROFILES_DIR` when set, else `<repo>/research/brokers/profiles`."""
    env = os.environ.get("APEX_PROFILES_DIR")
    if env:
        return Path(env)
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "research" / "brokers" / "profiles"


class CommissionModelSchema(BaseModel):
    """Schema for `account.commission_model` in broker profile JSONs."""

    model_config = ConfigDict(extra="allow", frozen=True)

    type: str = Field(default="none")
    per_lot_per_side_account_ccy: float | None = Field(default=0.0)


class BrokerAccountSchema(BaseModel):
    """Schema for `account` block in broker profile JSONs."""

    model_config = ConfigDict(extra="allow", frozen=True)

    broker: str = Field(min_length=1)
    account_type: str = Field(min_length=1)
    account_currency: str = Field(default="USD", min_length=1)
    account_currency_unit_factor: float = Field(default=1.0, gt=0.0)
    leverage: int | str = Field(default=100)
    commission_model: CommissionModelSchema | None = Field(default=None)
    symbol_suffix: str | None = Field(default="")


class BrokerSymbolSchema(BaseModel):
    """Schema for one symbol entry under `symbols` in broker profile JSONs."""

    model_config = ConfigDict(extra="allow", frozen=True)

    canonical: str | None = None
    broker_symbol: str | None = None
    offered: bool = False
    SYMBOL_TRADE_CONTRACT_SIZE: float | None = None
    SYMBOL_VOLUME_MIN: float | None = None
    SYMBOL_VOLUME_STEP: float | None = None
    SYMBOL_VOLUME_MAX: float | None = None
    SYMBOL_TRADE_TICK_SIZE: float | None = None
    SYMBOL_TRADE_TICK_VALUE: float | None = None
    SYMBOL_DIGITS: int | None = None
    spread_typical_published: float | None = None
    spread_observed_median_price: float | None = None
    SYMBOL_SWAP_LONG: float | None = None
    SYMBOL_SWAP_SHORT: float | None = None
    SYMBOL_SWAP_ROLLOVER3DAYS: str | None = None
    SYMBOL_TRADE_STOPS_LEVEL: int | None = None
    SYMBOL_CURRENCY_BASE: str | None = None
    SYMBOL_CURRENCY_PROFIT: str | None = None
    commission_override: float | None = None
    sessions: dict[str, Any] | None = None


class BrokerProfileDocument(BaseModel):
    """Top-level Pydantic v2 schema for versioned broker profile JSON files."""

    model_config = ConfigDict(extra="allow", frozen=True)

    profile_schema_version: str = Field(min_length=1)
    profile_id: str = Field(min_length=1)
    profile_origin: str = Field(default="unknown")
    account: BrokerAccountSchema
    canonical_to_broker: dict[str, str] = Field(default_factory=dict)
    symbols: dict[str, BrokerSymbolSchema] = Field(min_length=1)


@dataclass(frozen=True, slots=True)
class ResearchOverrides:
    """Explicit, auditable fallbacks for offline profiles missing published fields."""

    volume_step_fallback: float | None = None
    stops_level_points_fallback: int | None = None
    digits_fallback: Mapping[str, int] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True, slots=True)
class ExtendedSymbolSpec:
    """Full MT5/sizing specification matching `apexbt.broker.SymbolSpec`."""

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
    spread_observed_median: float | None = None
    trades_7_days: bool = False

    @property
    def point_size(self) -> float | None:
        """Return 10^(-digits) when digits is known."""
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


@dataclass(frozen=True, slots=True)
class LoadedBrokerProfile:
    """Validated broker profile with both Layer-2 `BrokerProfile` and sizing specs."""

    profile: BrokerProfile
    account_currency_unit_factor: float
    commission_per_lot_per_side_acct: float
    symbol_suffix: str
    extended_symbols: Mapping[str, ExtendedSymbolSpec]
    symbol_mapper: ProfileSymbolMapper
    raw_metadata: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({})
    )

    @property
    def is_cent_account(self) -> bool:
        """Return True for cent-denominated accounts (e.g. Exness Standard Cent)."""
        return (
            self.account_currency_unit_factor > 1.0
            or self.profile.account_currency.upper() == "USC"
        )

    def require_sizing_spec(self, canonical: str) -> ExtendedSymbolSpec:
        """Fail closed if symbol is absent, unoffered, or missing sizing fields."""
        key = canonical.strip().upper()
        spec = self.extended_symbols.get(key)
        if spec is None:
            msg = f"Symbol {canonical!r} not in profile {self.profile.profile_id!r}"
            raise BrokerError(msg)
        missing = spec.check_sizing_ready()
        if missing:
            msg = (
                f"Fail-closed sizing check failed for {key} on "
                f"{self.profile.profile_id}: missing {', '.join(missing)}"
            )
            raise BrokerError(msg)
        return spec


def _parse_leverage(raw: int | str) -> int:
    if isinstance(raw, int):
        return max(1, raw)
    text = str(raw).strip()
    if "unlimited" in text.lower():
        return 2_000
    match = _LEVERAGE_RATIO_RE.search(text)
    if match:
        return max(1, int(match.group(1)))
    try:
        return max(1, int(text))
    except ValueError:
        return 100


def _trades_7_days(symbol_schema: BrokerSymbolSchema, canonical: str) -> bool:
    sessions = symbol_schema.sessions
    if isinstance(sessions, dict):
        schedule = str(sessions.get("schedule", "")).lower()
        if "24/7" in schedule:
            return True
    return canonical.upper().startswith(("BTC", "ETH"))


class JsonBrokerProfileLoader:
    """Loads and validates versioned broker profile JSONs (`BrokerProfileLoader`)."""

    def __init__(
        self,
        profiles_dir: str | Path | None = None,
        *,
        overrides: ResearchOverrides | None = None,
    ) -> None:
        self._profiles_dir = (
            Path(profiles_dir) if profiles_dir is not None else default_profiles_dir()
        )
        self._overrides = overrides or ResearchOverrides()

    @property
    def profiles_dir(self) -> Path:
        """Return the configured broker profiles directory."""
        return self._profiles_dir

    def _resolve_profile_path(self, profile_id: str) -> Path:
        pid = profile_id.strip()
        if not pid:
            msg = "profile_id must be non-empty"
            raise BrokerError(msg)
        direct = Path(pid)
        if direct.is_file():
            return direct
        candidate = self._profiles_dir / (
            pid if pid.endswith(".json") else f"{pid}.json"
        )
        if candidate.is_file():
            return candidate
        msg = f"Broker profile {profile_id!r} not found under {self._profiles_dir}"
        raise BrokerError(msg)

    def load_detailed(
        self,
        profile_id: str,
        *,
        overrides: ResearchOverrides | None = None,
    ) -> LoadedBrokerProfile:
        """Load and schema-validate a profile, returning full sizing metadata."""
        path = self._resolve_profile_path(profile_id)
        try:
            raw_obj: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            msg = f"Failed to read broker profile JSON {path}: {exc}"
            raise BrokerError(msg) from exc

        try:
            doc = BrokerProfileDocument.model_validate(raw_obj)
        except ValidationError as exc:
            msg = f"Broker profile schema validation failed for {path}: {exc}"
            raise BrokerError(msg) from exc

        ov = overrides if overrides is not None else self._overrides
        acct = doc.account
        unit_factor = float(acct.account_currency_unit_factor)
        acct_comm = float(
            acct.commission_model.per_lot_per_side_account_ccy or 0.0
            if acct.commission_model is not None
            else 0.0
        )
        suffix = acct.symbol_suffix or ""
        leverage = _parse_leverage(acct.leverage)

        extended_map: dict[str, ExtendedSymbolSpec] = {}
        iface_symbols: dict[str, SymbolSpec] = {}
        canon_to_broker: dict[str, str] = dict(doc.canonical_to_broker)

        for canon_raw, s in doc.symbols.items():
            canon = canon_raw.strip().upper()
            applied: list[str] = []

            vstep = s.SYMBOL_VOLUME_STEP
            if vstep is None and ov.volume_step_fallback is not None and s.offered:
                vstep = ov.volume_step_fallback
                applied.append(f"SYMBOL_VOLUME_STEP={vstep}")

            stops_lvl = s.SYMBOL_TRADE_STOPS_LEVEL
            if stops_lvl is None and ov.stops_level_points_fallback is not None:
                stops_lvl = ov.stops_level_points_fallback
                applied.append(f"SYMBOL_TRADE_STOPS_LEVEL={stops_lvl}")

            digits = s.SYMBOL_DIGITS
            if digits is None and canon in ov.digits_fallback:
                digits = ov.digits_fallback[canon]
                applied.append(f"SYMBOL_DIGITS={digits}")

            sym_comm = (
                float(s.commission_override)
                if s.commission_override is not None
                else acct_comm
            )

            ext = ExtendedSymbolSpec(
                canonical=canon,
                broker_symbol=s.broker_symbol,
                offered=bool(s.offered),
                contract_size=s.SYMBOL_TRADE_CONTRACT_SIZE,
                volume_min=s.SYMBOL_VOLUME_MIN,
                volume_step=vstep,
                volume_max=s.SYMBOL_VOLUME_MAX,
                tick_size=s.SYMBOL_TRADE_TICK_SIZE,
                tick_value=s.SYMBOL_TRADE_TICK_VALUE,
                digits=digits,
                spread_typical=s.spread_typical_published,
                swap_long=s.SYMBOL_SWAP_LONG,
                swap_short=s.SYMBOL_SWAP_SHORT,
                swap_rollover_3days=s.SYMBOL_SWAP_ROLLOVER3DAYS,
                stops_level=stops_lvl,
                currency_base=s.SYMBOL_CURRENCY_BASE,
                currency_profit=s.SYMBOL_CURRENCY_PROFIT,
                commission_per_lot_per_side_acct=sym_comm,
                applied_overrides=tuple(applied),
                spread_observed_median=s.spread_observed_median_price,
                trades_7_days=_trades_7_days(s, canon),
            )
            extended_map[canon] = ext

            if s.broker_symbol:
                canon_to_broker[canon] = s.broker_symbol

            # Build Layer-2 SymbolSpec when the symbol is offered with valid core specs.
            if (
                ext.offered
                and ext.broker_symbol
                and ext.contract_size is not None
                and ext.contract_size > 0
                and ext.volume_min is not None
                and ext.volume_min > 0
            ):
                base_ccy, quote_ccy = infer_currencies(canon)
                resolved_base = ext.currency_base or base_ccy
                resolved_quote = ext.currency_profit or quote_ccy
                effective_step = (
                    ext.volume_step
                    if ext.volume_step is not None and ext.volume_step > 0
                    else ext.volume_min
                )
                inst = Instrument(
                    symbol=canon,
                    asset_class=infer_asset_class(canon),
                    base_currency=resolved_base,
                    quote_currency=resolved_quote,
                    pip_size=default_pip_size(canon, ext.digits),
                    contract_size=ext.contract_size,
                    min_lot=ext.volume_min,
                    lot_step=effective_step,
                )
                comm_usd = sym_comm / unit_factor
                iface_symbols[canon] = SymbolSpec(
                    canonical_symbol=canon,
                    broker_symbol=ext.broker_symbol,
                    instrument=inst,
                    typical_spread_pips=float(ext.spread_typical or 0.0),
                    commission_per_lot_usd=comm_usd,
                    stops_level_points=int(ext.stops_level or 0),
                    point_size=ext.point_size,
                    max_lot=ext.volume_max,
                )

        profile = BrokerProfile(
            profile_id=doc.profile_id,
            broker_name=acct.broker,
            account_type=acct.account_type,
            account_currency=acct.account_currency,
            leverage=leverage,
            symbols=MappingProxyType(iface_symbols),
        )
        mapper = ProfileSymbolMapper(
            canon_to_broker,
            symbol_suffix=suffix,
        )
        _LOGGER.debug(
            "Loaded broker profile",
            extra={
                "extra_fields": {
                    "profile_id": doc.profile_id,
                    "broker": acct.broker,
                    "symbols_offered": len(iface_symbols),
                }
            },
        )
        return LoadedBrokerProfile(
            profile=profile,
            account_currency_unit_factor=unit_factor,
            commission_per_lot_per_side_acct=acct_comm,
            symbol_suffix=suffix,
            extended_symbols=MappingProxyType(extended_map),
            symbol_mapper=mapper,
            raw_metadata=MappingProxyType(
                {
                    "profile_schema_version": doc.profile_schema_version,
                    "profile_origin": doc.profile_origin,
                }
            ),
        )

    def load(self, profile_id: str) -> BrokerProfile:
        """Load a validated `BrokerProfile` (implements `BrokerProfileLoader`)."""
        return self.load_detailed(profile_id).profile
