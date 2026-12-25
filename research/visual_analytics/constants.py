"""Documented APEX visual-analytics constants. Values are quoted, not invented."""

from __future__ import annotations

from typing import Final

PACKAGE_VERSION: Final[str] = "1.0.0"
SCHEMA_VERSION: Final[str] = "1.0"

# Empirical evidence gate quoted from the 162-run harness / registry.
DSR_PASS_BAR: Final[float] = 0.95
MIN_GATE_TRADES: Final[int] = 30
TM162_RUN_COUNT: Final[int] = 162
TM162_VARIANT_COUNT: Final[int] = 18
TM162_STRATEGY_COUNT: Final[int] = 9
BASELINE_VARIANT_ID: Final[str] = "baseline_off"

# Charter deployment constraints used for portfolio overlays.
REFERENCE_EQUITY_USD: Final[float] = 500.0
RISK_PER_TRADE: Final[float] = 0.01
MAX_CONCURRENT_POSITIONS: Final[int] = 4
MAX_OPEN_RISK: Final[float] = 0.02
DAILY_DD_CEILING: Final[float] = 0.025

# Trade-management harness accounting used when reconstructing equity from R.
HARNESS_INITIAL_EQUITY: Final[float] = 10_000.0
HARNESS_RISK_FRACTION: Final[float] = 0.01

GATE_LABELS: Final[tuple[str, ...]] = (
    "PASS",
    "FAIL",
    "BASELINE",
    "INSUFFICIENT_TRADES",
)

PORTFOLIO_METHODS: Final[tuple[str, ...]] = (
    "equal_weight",
    "volatility_targeted",
    "inverse_vol_risk_parity",
    "drawdown_aware",
)

OUTPUT_VISUALIZATIONS: Final[str] = "visualizations"
OUTPUT_DASHBOARDS: Final[str] = "dashboards"
OUTPUT_PERFORMANCE: Final[str] = "performance"
OUTPUT_DATA: Final[str] = "data"
VISUAL_MANIFEST_NAME: Final[str] = "visual_manifest.json"
DASHBOARD_FILENAME: Final[str] = "index.html"
REPORT_FILENAME: Final[str] = "SUMMARY.md"

SYNTHETIC_LABEL: Final[str] = "synthetic_test_fixture"
NO_PERFORMANCE_CLAIM: Final[str] = (
    "Figures are computed only from the supplied recorded artefacts. "
    "performance_claim remains null. This is not a live-trading authorisation."
)

DEFAULT_COST_ASSUMPTION: Final[str] = (
    "Execution-cost assumption: recorded harness cost profile "
    "(spread, slippage, commission, swap) as stored in the source checkpoints. "
    "Gross R excludes costs; net R includes costs."
)
