"""Project APEX Gate 3 research backtest and validation harness."""

from apexbt.benchmarks import (
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T03HistoricalMeanStrategy,
)
from apexbt.broker import BrokerProfile, BrokerSpecError, SymbolSpec, load_profile
from apexbt.config import (
    BacktestConfig,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    RollingDrawdownWindow,
    SwapRateConfig,
    ValidationConfig,
    VolOverlayConfig,
    recommended_backtest_config,
    recommended_risk_config,
)
from apexbt.data import (
    DataSchemaError,
    generate_synthetic_ohlc,
    load_manifest,
    load_ohlc_parquet,
    load_universe,
    resolve_parquet_path,
)
from apexbt.engine import BacktestEngine, verify_no_lookahead
from apexbt.metrics import compute_metrics, equity_returns
from apexbt.reporting import save_run_report
from apexbt.strategy import BarHistoryView, Strategy, T01TSMOMStrategy
from apexbt.types import (
    BacktestResult,
    Bar,
    EquityPoint,
    Position,
    Side,
    Signal,
    SkippedOrder,
    SkipReason,
    Trade,
)
from apexbt.validation import (
    TrialsLedger,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    hansens_spa_test,
    monte_carlo_trade_resampling,
    run_cost_sensitivity,
    run_parameter_sensitivity,
    run_walk_forward,
    whites_reality_check,
)

__version__ = "0.1.0"
__all__ = [
    "BacktestConfig",
    "BacktestEngine",
    "BacktestResult",
    "Bar",
    "BarHistoryView",
    "BrokerProfile",
    "BrokerSpecError",
    "BuyAndHoldStrategy",
    "CostConfig",
    "DataSchemaError",
    "EquityPoint",
    "FlatCashStrategy",
    "Position",
    "ResearchOverrides",
    "RiskConfig",
    "RollingDrawdownWindow",
    "recommended_backtest_config",
    "recommended_risk_config",
    "Side",
    "Signal",
    "SkipReason",
    "SkippedOrder",
    "Strategy",
    "SwapRateConfig",
    "SymbolSpec",
    "T01TSMOMStrategy",
    "T03HistoricalMeanStrategy",
    "Trade",
    "TrialsLedger",
    "ValidationConfig",
    "VolOverlayConfig",
    "bootstrap_sharpe_ci",
    "compute_metrics",
    "deflated_sharpe_ratio",
    "equity_returns",
    "generate_synthetic_ohlc",
    "hansens_spa_test",
    "load_manifest",
    "load_ohlc_parquet",
    "load_profile",
    "load_universe",
    "monte_carlo_trade_resampling",
    "resolve_parquet_path",
    "run_cost_sensitivity",
    "run_parameter_sensitivity",
    "run_walk_forward",
    "save_run_report",
    "verify_no_lookahead",
    "whites_reality_check",
]
