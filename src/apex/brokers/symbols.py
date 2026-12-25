"""Canonical <-> broker symbol mapping and instrument classification helpers."""

from __future__ import annotations

from collections.abc import Mapping

from apex.domain import AssetClass, BrokerError

__all__ = [
    "DEFAULT_CANONICAL_ALIASES",
    "ProfileSymbolMapper",
    "default_pip_size",
    "infer_asset_class",
    "infer_currencies",
]

# Broker-agnostic canonical -> base broker ticker aliases (before suffixing).
DEFAULT_CANONICAL_ALIASES: dict[str, str] = {
    "WTI": "USOIL",
    "BRENT": "UKOIL",
    "NATGAS": "XNGUSD",
}

_METALS: frozenset[str] = frozenset({"XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD"})
_ENERGIES: frozenset[str] = frozenset(
    {"WTI", "BRENT", "NATGAS", "USOIL", "UKOIL", "XNGUSD"}
)
_CRYPTO: frozenset[str] = frozenset(
    {"BTCUSD", "BTCUSDT", "ETHUSD", "ETHUSDT", "SOLUSD", "XRPUSD"}
)
_INDICES: frozenset[str] = frozenset(
    {"US30", "US500", "USTEC", "NAS100", "SPX500", "GER40", "UK100"}
)


def infer_asset_class(canonical_symbol: str) -> AssetClass:
    """Infer canonical `AssetClass` from an APEX canonical symbol."""
    sym = canonical_symbol.strip().upper()
    if sym in _METALS:
        return AssetClass.METAL
    if sym in _ENERGIES:
        return AssetClass.ENERGY
    if sym in _CRYPTO:
        return AssetClass.CRYPTO
    if sym in _INDICES:
        return AssetClass.INDEX
    return AssetClass.FX


def infer_currencies(canonical_symbol: str) -> tuple[str, str]:
    """Return `(base_currency, quote_currency)` for a canonical symbol."""
    sym = canonical_symbol.strip().upper()
    if sym in _ENERGIES or sym in _INDICES:
        return (sym, "USD")
    if len(sym) == 6:
        return (sym[:3], sym[3:])
    if sym.endswith("USDT") and len(sym) > 4:
        return (sym[:-4], "USD")
    if sym.endswith("USD") and len(sym) > 3:
        return (sym[:-3], "USD")
    return (sym, "USD")


def default_pip_size(canonical_symbol: str, digits: int | None = None) -> float:
    """Return standard pip size for a canonical symbol."""
    sym = canonical_symbol.strip().upper()
    if sym in _METALS or sym in _ENERGIES:
        return 0.01
    if sym in _CRYPTO:
        return 1.0
    if sym.endswith("JPY"):
        return 0.01
    if digits is not None and digits >= 0:
        if digits in (5, 3):
            return float(10.0 ** (-(digits - 1)))
        return float(10.0 ** (-digits))
    return 0.0001


class ProfileSymbolMapper:
    """Bidirectional canonical <-> broker `SymbolMapper` with suffix/alias support."""

    def __init__(
        self,
        canonical_to_broker: Mapping[str, str] | None = None,
        *,
        symbol_suffix: str = "",
        aliases: Mapping[str, str] | None = None,
    ) -> None:
        self._suffix = symbol_suffix
        self._aliases = {
            k.upper(): v.upper()
            for k, v in (aliases or DEFAULT_CANONICAL_ALIASES).items()
        }
        self._canonical_to_broker: dict[str, str] = {}
        self._broker_to_canonical: dict[str, str] = {}

        if canonical_to_broker:
            for canon, broker_sym in canonical_to_broker.items():
                if not broker_sym:
                    continue
                c_key = canon.strip().upper()
                b_val = broker_sym.strip()
                self._canonical_to_broker[c_key] = b_val
                self._broker_to_canonical[b_val] = c_key
                self._broker_to_canonical[b_val.upper()] = c_key

    @property
    def symbol_suffix(self) -> str:
        """Return configured broker symbol suffix (e.g. 'm', 'c', or '')."""
        return self._suffix

    def to_broker(self, canonical_symbol: str) -> str:
        """Translate a canonical APEX symbol to its broker ticker."""
        key = canonical_symbol.strip().upper()
        if not key:
            msg = "Canonical symbol must be non-empty"
            raise BrokerError(msg)
        if key in self._canonical_to_broker:
            return self._canonical_to_broker[key]
        if self._canonical_to_broker:
            msg = f"Unknown canonical symbol {canonical_symbol!r} for broker profile"
            raise BrokerError(msg)
        base = self._aliases.get(key, key)
        return f"{base}{self._suffix}"

    def to_canonical(self, broker_symbol: str) -> str:
        """Translate a broker ticker back to its canonical APEX symbol."""
        raw = broker_symbol.strip()
        if not raw:
            msg = "Broker symbol must be non-empty"
            raise BrokerError(msg)
        if raw in self._broker_to_canonical:
            return self._broker_to_canonical[raw]
        upper = raw.upper()
        if upper in self._broker_to_canonical:
            return self._broker_to_canonical[upper]
        if self._broker_to_canonical:
            msg = f"Unknown broker symbol {broker_symbol!r} for broker profile"
            raise BrokerError(msg)

        stripped = raw
        if self._suffix and raw.endswith(self._suffix):
            stripped = raw[: -len(self._suffix)]
        stripped_upper = stripped.upper()
        reverse_aliases = {v: k for k, v in self._aliases.items()}
        return reverse_aliases.get(stripped_upper, stripped_upper)
