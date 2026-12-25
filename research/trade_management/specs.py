"""Per-symbol contract specifications for the 162-run harness."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from apex.trade_management import BrokerSpecView

JPY_QUOTES = frozenset({"USDJPY", "NZDJPY", "EURJPY", "GBPJPY", "AUDJPY", "CADJPY"})
TWO_DIGIT_SYMBOLS = frozenset({"XAUUSD", "BTCUSD"})

BUILTIN_SPECS: dict[str, dict[str, float | int]] = {
    "USDJPY": {
        "tick_size": 0.001,
        "digits": 3,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100_000.0,
        "quote_currency_jpy": 1,
    },
    "NZDJPY": {
        "tick_size": 0.001,
        "digits": 3,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100_000.0,
        "quote_currency_jpy": 1,
    },
    "XAUUSD": {
        "tick_size": 0.01,
        "digits": 2,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100.0,
        "quote_currency_jpy": 0,
    },
    "BTCUSD": {
        "tick_size": 0.01,
        "digits": 2,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 1.0,
        "quote_currency_jpy": 0,
    },
}


class ContractSpecError(ValueError):
    """Raised when a contract-spec file cannot be parsed."""


def builtin_spec_fields(symbol: str) -> dict[str, float | int]:
    """Return documented fallback tick/digit fields for `symbol`."""
    key = symbol.strip().upper()
    if key in BUILTIN_SPECS:
        return dict(BUILTIN_SPECS[key])
    if key in JPY_QUOTES or key.endswith("JPY"):
        return {
            "tick_size": 0.001,
            "digits": 3,
            "min_lot": 0.01,
            "lot_step": 0.01,
            "contract_size": 100_000.0,
            "quote_currency_jpy": 1,
        }
    if key in TWO_DIGIT_SYMBOLS:
        return {
            "tick_size": 0.01,
            "digits": 2,
            "min_lot": 0.01,
            "lot_step": 0.01,
            "contract_size": 1.0 if key == "BTCUSD" else 100.0,
            "quote_currency_jpy": 0,
        }
    return {
        "tick_size": 0.00001,
        "digits": 5,
        "min_lot": 0.01,
        "lot_step": 0.01,
        "contract_size": 100_000.0,
        "quote_currency_jpy": 0,
    }


def broker_spec_from_fields(fields: dict[str, float | int]) -> BrokerSpecView:
    """Build a `BrokerSpecView` from normalised numeric fields."""
    return BrokerSpecView(
        tick_size=float(fields["tick_size"]),
        digits=int(fields["digits"]),
        stops_level_price=float(fields.get("stops_level_price", 0.0) or 0.0),
        freeze_level_price=float(fields.get("freeze_level_price", 0.0) or 0.0),
        min_lot=float(fields.get("min_lot", 0.01) or 0.01),
        lot_step=float(fields.get("lot_step", 0.01) or 0.01),
    )


def load_contract_specs(path: Path | None) -> dict[str, dict[str, float | int]]:
    """Load optional Exness-style contract specs keyed by canonical symbol."""
    if path is None:
        return {}
    if not path.is_file():
        raise ContractSpecError(f"missing contract specs: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    table = _extract_symbol_table(raw)
    loaded: dict[str, dict[str, float | int]] = {}
    for symbol, item in table.items():
        if not isinstance(item, dict):
            continue
        loaded[str(symbol).upper()] = _normalise_spec_item(str(symbol).upper(), item)
    return loaded


def resolve_symbol_spec(
    symbol: str,
    *,
    loaded: dict[str, dict[str, float | int]] | None = None,
) -> tuple[BrokerSpecView, dict[str, float | int], str]:
    """Return broker spec, raw fields, and the source label."""
    key = symbol.strip().upper()
    fallback = builtin_spec_fields(key)
    if loaded and key in loaded:
        merged = dict(fallback)
        merged.update(loaded[key])
        return broker_spec_from_fields(merged), merged, "contract_specs_file"
    return broker_spec_from_fields(fallback), fallback, "builtin_fallback"


def _extract_symbol_table(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        symbols = raw.get("symbols")
        if isinstance(symbols, dict):
            return {str(key): value for key, value in symbols.items()}
        if all(isinstance(value, dict) for value in raw.values()):
            return {str(key): value for key, value in raw.items()}
    raise ContractSpecError("contract specs must be an object of symbol records")


def _normalise_spec_item(symbol: str, item: dict[str, Any]) -> dict[str, float | int]:
    fallback = builtin_spec_fields(symbol)
    tick = _first_number(
        item,
        ("tick_size", "SYMBOL_TRADE_TICK_SIZE", "point", "SYMBOL_POINT"),
        float(fallback["tick_size"]),
    )
    digits = int(
        _first_number(
            item,
            ("digits", "SYMBOL_DIGITS"),
            float(fallback["digits"]),
        )
    )
    min_lot = _first_number(
        item,
        ("min_lot", "SYMBOL_VOLUME_MIN"),
        float(fallback["min_lot"]),
    )
    lot_step = _first_number(
        item,
        ("lot_step", "SYMBOL_VOLUME_STEP"),
        float(fallback["lot_step"]),
    )
    contract_size = _first_number(
        item,
        ("contract_size", "SYMBOL_TRADE_CONTRACT_SIZE"),
        float(fallback["contract_size"]),
    )
    stops = _first_number(
        item,
        ("stops_level_price", "SYMBOL_TRADE_STOPS_LEVEL"),
        0.0,
    )
    freeze = _first_number(
        item,
        ("freeze_level_price", "SYMBOL_TRADE_FREEZE_LEVEL"),
        0.0,
    )
    quote_jpy = 1 if symbol.endswith("JPY") else int(fallback["quote_currency_jpy"])
    return {
        "tick_size": tick,
        "digits": digits,
        "min_lot": min_lot,
        "lot_step": lot_step,
        "contract_size": contract_size,
        "stops_level_price": stops * tick if stops > 1.0 else stops,
        "freeze_level_price": freeze * tick if freeze > 1.0 else freeze,
        "quote_currency_jpy": quote_jpy,
    }


def _first_number(item: dict[str, Any], keys: tuple[str, ...], default: float) -> float:
    for key in keys:
        value = item.get(key)
        if value is None or value == "":
            continue
        return float(value)
    return default
