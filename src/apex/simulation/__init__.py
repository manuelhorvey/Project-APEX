"""WP-10 execution simulator and simulated broker adapter (Layer 6)."""

from __future__ import annotations

from apex.simulation.broker_adapter import LocalSimulatedBrokerAdapter
from apex.simulation.interfaces import (
    ExecutionSimulator,
    LatencyModel,
    SimulationConfig,
    SimulationResult,
    SlippageModel,
)
from apex.simulation.models import (
    FixedLatencyModel,
    InstrumentSimSpec,
    LogNormalLatencyModel,
    PriceBasis,
    SpreadSlippageModel,
    SwapCalculator,
    SwapRateSpec,
    apply_entry_fill_price,
    apply_exit_fill_price,
    is_weekend_bar,
    is_weekend_gap,
    quote_offsets,
    stop_or_target_fill_price,
    trigger_offset,
)
from apex.simulation.simulator import RealisticExecutionSimulator
from apex.simulation.trade_management import (
    FaultInjectionConfig,
    TradeManagedSimulatedBroker,
)

__all__ = [
    "ExecutionSimulator",
    "FaultInjectionConfig",
    "FixedLatencyModel",
    "InstrumentSimSpec",
    "LatencyModel",
    "LocalSimulatedBrokerAdapter",
    "LogNormalLatencyModel",
    "PriceBasis",
    "RealisticExecutionSimulator",
    "SimulationConfig",
    "SimulationResult",
    "SlippageModel",
    "SpreadSlippageModel",
    "SwapCalculator",
    "SwapRateSpec",
    "TradeManagedSimulatedBroker",
    "apply_entry_fill_price",
    "apply_exit_fill_price",
    "is_weekend_bar",
    "is_weekend_gap",
    "quote_offsets",
    "stop_or_target_fill_price",
    "trigger_offset",
]
