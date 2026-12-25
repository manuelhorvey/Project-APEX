"""Typed interfaces for the causal market-regime engine (Layer 3)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from apex.domain import Bar, Timeframe

__all__ = ["RegimeClassifier", "RegimeLabel", "RegimeState"]


class RegimeLabel(StrEnum):
    """Canonical market-regime labels."""

    TRENDING_LOW_VOL = "TRENDING_LOW_VOL"
    TRENDING_HIGH_VOL = "TRENDING_HIGH_VOL"
    RANGING_LOW_VOL = "RANGING_LOW_VOL"
    RANGING_HIGH_VOL = "RANGING_HIGH_VOL"
    STRESS = "STRESS"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class RegimeState:
    """Point-in-time causal regime classification for a symbol/timeframe."""

    symbol: str
    timeframe: Timeframe
    timestamp: datetime
    label: RegimeLabel
    confidence: float
    features: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))


class RegimeClassifier(Protocol):
    """Causal classifier mapping historical closed bars to a `RegimeState`."""

    def classify(self, bars: Sequence[Bar]) -> RegimeState:
        """Classify the current regime using only bars at or before t."""
        ...
