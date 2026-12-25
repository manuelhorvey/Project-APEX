"""Typed interfaces for broker profiles, symbol mapping, and MT5 bridge (Layer 2)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from apex.domain import Bar, Instrument, Timeframe

__all__ = [
    "BrokerProfile",
    "BrokerProfileLoader",
    "MT5BridgeContract",
    "ReadOnlyBrokerClient",
    "SymbolMapper",
    "SymbolSpec",
]


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Broker-specific contract and sizing specification for one symbol."""

    canonical_symbol: str
    broker_symbol: str
    instrument: Instrument
    typical_spread_pips: float
    commission_per_lot_usd: float = 0.0
    stops_level_points: int = 0
    point_size: float | None = None
    max_lot: float | None = None


@dataclass(frozen=True, slots=True)
class BrokerProfile:
    """Versioned broker account profile (e.g. Exness Standard Cent, Exness Pro)."""

    profile_id: str
    broker_name: str
    account_type: str
    account_currency: str
    leverage: int
    symbols: Mapping[str, SymbolSpec]


class BrokerProfileLoader(Protocol):
    """Loads and validates versioned broker profiles."""

    def load(self, profile_id: str) -> BrokerProfile:
        """Load a validated `BrokerProfile` or raise `BrokerError`."""
        ...


class SymbolMapper(Protocol):
    """Maps between canonical APEX symbols and broker-specific symbols."""

    def to_broker(self, canonical_symbol: str) -> str:
        """Translate a canonical APEX symbol to its broker ticker."""
        ...

    def to_canonical(self, broker_symbol: str) -> str:
        """Translate a broker ticker back to its canonical APEX symbol."""
        ...


class ReadOnlyBrokerClient(Protocol):
    """Strictly read-only broker market/account query contract."""

    def ping(self) -> bool:
        """Return True if the broker connection or bridge is responsive."""
        ...

    def get_account_equity_usd(self) -> float:
        """Return current account equity in USD."""
        ...

    def get_bars(
        self,
        broker_symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> Sequence[Bar]:
        """Fetch historical bars from the broker without placing orders."""
        ...


class MT5BridgeContract(ReadOnlyBrokerClient, Protocol):
    """Contract for the version-controlled read-only MT5 bridge (client + server).

    Stream 1 migrates the Wine-side read-only bridge server from
    `/workspace/mt5/bridge/` into `src/apex/brokers/mt5_bridge/` under this
    contract, preserving the strict read-only function whitelist.
    """

    def server_whitelist(self) -> frozenset[str]:
        """Return the set of read-only RPC methods permitted by the bridge."""
        ...
