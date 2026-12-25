"""Typed interfaces for the strategy and signal engine (Layer 3).

Architectural invariant: strategies emit pure `Signal` objects and MUST NEVER
import `apex.execution`, `apex.brokers`, `apex.risk`, or `apex.reconciliation`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Protocol

from apex.domain import Bar, Signal, Timeframe
from apex.governance import LifecycleStatus

__all__ = [
    "Strategy",
    "StrategyContext",
    "StrategyMetadata",
    "StrategyRegistry",
]


@dataclass(frozen=True, slots=True)
class StrategyMetadata:
    """Immutable descriptor for a registered production strategy."""

    strategy_id: str
    name: str
    version: str
    symbols: tuple[str, ...]
    timeframe: Timeframe
    status: LifecycleStatus
    code_hash: str
    parameters: Mapping[str, object] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True, slots=True)
class StrategyContext:
    """Causal, read-only input context passed to a strategy on bar close."""

    symbol: str
    timeframe: Timeframe
    bars: Sequence[Bar]
    regime_label: str | None = None


class Strategy(Protocol):
    """Pure causal signal generator evaluated on closed bars."""

    @property
    def metadata(self) -> StrategyMetadata:
        """Return immutable strategy metadata including pinned code hash."""
        ...

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        """Evaluate `context` causally and return a `Signal` or None."""
        ...


class StrategyRegistry(Protocol):
    """Registry of production strategies with lifecycle and hash enforcement."""

    def register(self, strategy: Strategy) -> None:
        """Register a strategy instance."""
        ...

    def get(self, strategy_id: str) -> Strategy:
        """Retrieve a registered strategy by ID."""
        ...

    def list_active(self, status: LifecycleStatus) -> Sequence[Strategy]:
        """Return all strategies currently in the specified lifecycle status."""
        ...
