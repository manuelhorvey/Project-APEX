"""Typed interfaces for the WP-10 execution simulator (Layer 6)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from apex.domain import Bar, Fill, Order

__all__ = [
    "ExecutionSimulator",
    "LatencyModel",
    "SimulationConfig",
    "SimulationResult",
    "SlippageModel",
]


@dataclass(frozen=True, slots=True)
class SimulationConfig:
    """Configuration for realistic execution simulation (spread, slippage, latency)."""

    seed: int = 42
    base_latency_ms: float = 50.0
    partial_fill_enabled: bool = True
    reject_rate: float = 0.0


@dataclass(frozen=True, slots=True)
class SimulationResult:
    """Outcome of simulating an order against market bars."""

    order: Order
    fills: tuple[Fill, ...]
    simulated_latency_ms: float
    rejected_reason: str | None = None


class SlippageModel(Protocol):
    """Computes adverse execution slippage in price units."""

    def compute_slippage(self, order: Order, bar: Bar) -> float:
        """Return simulated slippage (>= 0) for `order` on `bar`."""
        ...


class LatencyModel(Protocol):
    """Computes simulated order round-trip latency in milliseconds."""

    def sample_latency_ms(self, order: Order) -> float:
        """Return simulated latency in milliseconds."""
        ...


class ExecutionSimulator(Protocol):
    """Simulates realistic order fills, partial fills, rejections, and costs."""

    def simulate_order(
        self,
        order: Order,
        bars: Sequence[Bar],
    ) -> SimulationResult:
        """Simulate execution of `order` across subsequent market bars."""
        ...
