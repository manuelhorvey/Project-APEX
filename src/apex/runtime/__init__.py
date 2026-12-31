"""End-to-end APEX runtime composition root (Layer 8)."""

from __future__ import annotations

from apex.runtime.calendar import build_calendar_provider, calendar_source_configured
from apex.runtime.config import (
    BookRuntimeConfig,
    CalendarRuntimeConfig,
    MonitoringRuntimeConfig,
    PortfolioSizingRuntimeConfig,
    PreTradeHygieneRuntimeConfig,
    RegimeRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
    load_runtime_config,
)
from apex.runtime.demo_execution import (
    DemoEmergencyActionRecord,
    DemoExecutionCoordinator,
    DemoVerificationCycleResult,
    EmergencyAuthFactory,
)
from apex.runtime.pipeline import (
    ApexPipeline,
    CycleReport,
    build_fx_rates_from_bars,
    latest_causal_close,
)
from apex.runtime.replay import (
    ReplaySummary,
    run_demo_loop,
    run_replay,
    run_shadow_loop,
)
from apex.runtime.shadow_profiles import (
    EIGHT_BOOK_STATIC_INVOL_1PCT,
    TEN_BOOK_ERC_CENT_500,
    core_8_books,
    ten_book_books,
)

__all__ = [
    "EIGHT_BOOK_STATIC_INVOL_1PCT",
    "TEN_BOOK_ERC_CENT_500",
    "ApexPipeline",
    "BookRuntimeConfig",
    "CalendarRuntimeConfig",
    "CycleReport",
    "DemoEmergencyActionRecord",
    "DemoExecutionCoordinator",
    "DemoVerificationCycleResult",
    "EmergencyAuthFactory",
    "MonitoringRuntimeConfig",
    "PortfolioSizingRuntimeConfig",
    "PreTradeHygieneRuntimeConfig",
    "RegimeRuntimeConfig",
    "ReplaySummary",
    "RiskRuntimeConfig",
    "RuntimeConfig",
    "SimulationRuntimeConfig",
    "build_calendar_provider",
    "build_fx_rates_from_bars",
    "calendar_source_configured",
    "core_8_books",
    "latest_causal_close",
    "load_runtime_config",
    "run_demo_loop",
    "run_replay",
    "run_shadow_loop",
    "ten_book_books",
]
