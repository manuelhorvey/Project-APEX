"""End-to-end APEX runtime composition root (Layer 8)."""

from __future__ import annotations

from apex.runtime.calendar import build_calendar_provider, calendar_source_configured
from apex.runtime.config import (
    BookRuntimeConfig,
    CalendarRuntimeConfig,
    MonitoringRuntimeConfig,
    PortfolioSizingRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
    load_runtime_config,
)
from apex.runtime.pipeline import (
    ApexPipeline,
    CycleReport,
    build_fx_rates_from_bars,
    latest_causal_close,
)
from apex.runtime.replay import ReplaySummary, run_replay, run_shadow_loop

__all__ = [
    "ApexPipeline",
    "BookRuntimeConfig",
    "CalendarRuntimeConfig",
    "CycleReport",
    "MonitoringRuntimeConfig",
    "PortfolioSizingRuntimeConfig",
    "ReplaySummary",
    "RiskRuntimeConfig",
    "RuntimeConfig",
    "SimulationRuntimeConfig",
    "build_calendar_provider",
    "build_fx_rates_from_bars",
    "calendar_source_configured",
    "latest_causal_close",
    "load_runtime_config",
    "run_replay",
    "run_shadow_loop",
]
