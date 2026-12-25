"""Configuration dataclasses for Project APEX Gate 3 harness."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class RiskConfig:
    """Owner risk limits (from Project Charter Section 4). Never loosened silently."""

    initial_equity_usd: float = 500.0
    risk_per_trade_pct: float = 0.01  # 1.0% per trade ($5 on $500)
    min_reward_to_risk: float = 2.5  # 1:2.5 when target is used
    max_concurrent_positions: int = 4
    max_aggregate_open_risk_pct: float = 0.02  # 2.0% aggregate ($10 on $500)
    daily_dd_halt_pct: float = 0.025  # 2.5% equity-based daily drawdown halt
    daily_reset_hour_utc: int = 22  # Server rollover hour in UTC (22:00 UTC = NY 17:00 EST)
    atr_period: int = 14
    default_stop_atr_mult: float = 1.0
    include_costs_in_risk_budget: bool = True
    enforce_stops_level: bool = True


@dataclass(frozen=True, slots=True)
class VolOverlayConfig:
    """Optional EWMA volatility-scaling overlay (Gate 2 DR-04 question)."""

    enabled: bool = False
    target_annual_vol: float = 0.10  # 10% annualized target vol
    ewma_halflife_bars: int = 20
    bars_per_year: float = 252.0
    min_scale: float = 0.0
    max_scale: float = 1.0  # Never scale above 1.0x owner risk budget


@dataclass(frozen=True, slots=True)
class SwapRateConfig:
    """Per-symbol swap/financing settings.

    Either fixed daily swap in price units per day or derived from annualized interest rate
    differentials minus broker markup.
    """

    mode: str = "fixed_points"  # "fixed_points" | "rate_diff"
    long_points_per_day: float = 0.0
    short_points_per_day: float = 0.0
    base_rate_annual: float = 0.0
    quote_rate_annual: float = 0.0
    broker_markup_annual: float = 0.015  # 1.5% annual broker financing markup


@dataclass(frozen=True, slots=True)
class CostConfig:
    """Transaction cost and financing assumptions (Gate 2 Specialist E defaults)."""

    spread_stress_mult: float = 1.0  # 1.0x, 1.5x, 2.0x stress tests
    slippage_price_units: dict[str, float] = field(default_factory=dict)
    default_slippage_spread_frac: float = 0.15  # 15% of spread per side if explicit slippage absent
    default_spread_price_units: dict[str, float] = field(
        default_factory=lambda: {
            "EURUSD": 0.00010,
            "GBPUSD": 0.00012,
            "USDJPY": 0.012,
            "USDCHF": 0.00015,
            "AUDUSD": 0.00012,
            "NZDUSD": 0.00018,
            "USDCAD": 0.00015,
            "EURGBP": 0.00012,
            "GBPJPY": 0.025,
            "EURJPY": 0.018,
            "AUDJPY": 0.018,
            "AUDCAD": 0.00022,
            "GBPCHF": 0.00025,
            "CHFJPY": 0.022,
            "NZDJPY": 0.022,
            "XAUUSD": 0.25,
            "XAGUSD": 0.035,
            "WTI": 0.04,
            "BRENT": 0.04,
            "NATGAS": 0.005,
            "BTCUSD": 25.0,
        }
    )
    commission_per_lot_per_side_override: float | None = None
    swaps: dict[str, SwapRateConfig] = field(default_factory=dict)
    triple_swap_weekday: int = 2  # Wednesday (Monday=0 .. Sunday=6)
    swap_rollover_hour_utc: int = 22
    weekend_gap_slippage_mult: float = 1.0


@dataclass(frozen=True, slots=True)
class ResearchOverrides:
    """Explicit, auditable overrides for public-web profiles lacking live MT5 fields.

    By default all fields are None so broker-profile loading fails closed on missing sizing fields.
    """

    volume_step_fallback: float | None = None
    stops_level_points_fallback: int | None = None
    digits_fallback: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Top-level configuration for a backtest run."""

    timeframe: str = "D1"
    bars_per_year: float = 252.0
    risk: RiskConfig = field(default_factory=RiskConfig)
    costs: CostConfig = field(default_factory=CostConfig)
    vol_overlay: VolOverlayConfig = field(default_factory=VolOverlayConfig)
    overrides: ResearchOverrides = field(default_factory=ResearchOverrides)
    allow_multiple_positions_per_symbol: bool = False
    close_on_opposite_signal: bool = True
    close_on_flat_signal: bool = True
    fx_rates_fallback_to_usd: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ValidationConfig:
    """Walk-forward, holdout, Monte Carlo, and multiple-testing settings."""

    holdout_start_utc: str | None = None
    wf_mode: str = "rolling"  # "rolling" | "anchored"
    is_bars: int = 504
    oos_bars: int = 126
    step_bars: int = 126
    selection_metric: str = "sharpe"
    warmup_bars: int = 0  # fallback pre-window warmup for walk-forward folds
    mc_iterations: int = 1000
    bootstrap_iterations: int = 1000
    stationary_bootstrap_avg_block: float = 10.0
    cost_stress_multipliers: tuple[float, ...] = (1.0, 1.5, 2.0)
    seed: int = 42
