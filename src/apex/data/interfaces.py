"""Typed interfaces for the market data engine (Layer 2)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from apex.domain import Bar, Timeframe

__all__ = [
    "BarStore",
    "DataQualityGate",
    "DataQualityReport",
    "MarketDataFeed",
]


@dataclass(frozen=True, slots=True)
class DataQualityReport:
    """Result of evaluating market data health prior to trading decisions."""

    symbol: str
    timeframe: Timeframe
    checked_at: datetime
    is_healthy: bool
    stale_seconds: float
    gap_count: int = 0
    reasons: tuple[str, ...] = ()


class MarketDataFeed(Protocol):
    """Read-only feed adapter supplying closed OHLCV bars."""

    def fetch_bars(
        self,
        symbol: str,
        timeframe: Timeframe,
        limit: int,
    ) -> Sequence[Bar]:
        """Fetch the most recent `limit` closed bars for `symbol`."""
        ...


class BarStore(Protocol):
    """Persistent storage contract for canonical OHLCV bars."""

    def append(self, bars: Sequence[Bar]) -> int:
        """Persist new bars idempotently; returns number of bars written."""
        ...

    def load(
        self,
        symbol: str,
        timeframe: Timeframe,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> Sequence[Bar]:
        """Load stored bars within the optional UTC range."""
        ...


class DataQualityGate(Protocol):
    """Fail-closed gate that blocks downstream decisions on unhealthy data."""

    def evaluate(
        self,
        bars: Sequence[Bar],
        now: datetime,
    ) -> DataQualityReport:
        """Assess bar freshness, continuity, and integrity."""
        ...
