"""Canonical dual-run types shared by loaders, adapters, metrics, and artefacts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

ENGINE_RUNTIME = "apex.runtime"
ENGINE_APEXBT = "apexbt"
ENGINE_APEXLIVE = "apexlive"

DEFAULT_START_DATE = "2025-01-01"
DEFAULT_INITIAL_EQUITY_USD = 500.0
EQUITY_ABS_TOL = 1e-6
PNL_ABS_TOL = 1e-6


@dataclass(frozen=True, slots=True)
class DualRunBook:
    """One comparable strategy book across runtime and the reference engines."""

    book_id: str
    strategy_id: str
    reference_config_id: str
    symbol: str
    timeframe: str
    broker_profile: str
    aux_symbols: tuple[str, ...] = ()
    warmup_bars: int = 250
    slot_risk_pct: float = 0.005


@dataclass(frozen=True, slots=True)
class CanonicalBar:
    """Engine-agnostic OHLCV bar with a UTC timestamp."""

    symbol: str
    timeframe: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    spread: float | None = None


@dataclass(frozen=True, slots=True)
class SignalSnapshot:
    """Causal signal observed at bar close."""

    timestamp: datetime
    strategy_id: str
    symbol: str
    direction: int
    strength: float = 1.0
    stop_distance: float | None = None
    target_distance: float | None = None
    tag: str = ""


@dataclass(frozen=True, slots=True)
class PositionSnapshot:
    """Open-position snapshot after a bar cycle."""

    timestamp: datetime
    symbol: str
    side: str
    lots: float
    entry_price: float | None = None
    stop_price: float | None = None


@dataclass(frozen=True, slots=True)
class FillSnapshot:
    """Simulated fill or closed-trade execution event."""

    timestamp: datetime
    symbol: str
    side: str
    lots: float
    price: float
    commission_usd: float = 0.0
    kind: str = "fill"


@dataclass(frozen=True, slots=True)
class BarCycle:
    """One evaluation timestamp on one engine."""

    timestamp: datetime
    signals: tuple[SignalSnapshot, ...]
    positions: tuple[PositionSnapshot, ...]
    fills: tuple[FillSnapshot, ...]
    equity_usd: float
    halted: bool
    risk_events: tuple[str, ...] = ()
    open_position_count: int = 0


@dataclass(frozen=True, slots=True)
class EngineTrace:
    """Bar-aligned replay trace for one engine and one book."""

    engine_id: str
    book_id: str
    symbol: str
    timeframe: str
    initial_equity_usd: float
    final_equity_usd: float
    trade_count: int
    fill_count: int
    halt_events: tuple[str, ...]
    cycles: tuple[BarCycle, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class InputFileRecord:
    """Hashed input dataset used by a dual-run."""

    path: str
    sha256: str
    symbol: str
    timeframe: str
    rows: int
    bytes: int


@dataclass(frozen=True, slots=True)
class DualRunConfig:
    """Resolved CLI / runner configuration."""

    data_dir: str
    start_date: str
    end_date: str | None
    output_dir: str
    warmup_bars: int | None = None
    books: tuple[str, ...] | None = None
    initial_equity_usd: float = DEFAULT_INITIAL_EQUITY_USD
