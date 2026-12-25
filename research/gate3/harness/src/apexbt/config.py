"""Configuration dataclasses for Project APEX Gate 3 harness."""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True, slots=True)
class RollingDrawdownWindow:
    """One rolling drawdown limit: halt when equity falls limit_pct below its peak in the window.

    ``days`` is a calendar-day window (same convention as the Gate 3B rolling 5d/20d DD reports).
    """

    days: int
    limit_pct: float

    def __post_init__(self) -> None:
        if self.days <= 0:
            raise ValueError(f"rolling drawdown window days must be > 0, got {self.days}")
        if not 0.0 < self.limit_pct < 1.0:
            raise ValueError(f"rolling drawdown limit_pct must be in (0, 1), got {self.limit_pct}")

    @property
    def reason_code(self) -> str:
        """Skip reason code, e.g. ROLLING_5D_DD_HALT."""
        return f"ROLLING_{self.days}D_DD_HALT"


# Defaults approved by the owner on 2026-12-25: 4% over 5 calendar days, 6% over 20 calendar days.
PROPOSED_ROLLING_DD_WINDOWS: tuple[RollingDrawdownWindow, ...] = (
    RollingDrawdownWindow(days=5, limit_pct=0.04),
    RollingDrawdownWindow(days=20, limit_pct=0.06),
)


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
    # Rolling multi-day drawdown circuit breaker (Gate 3B audit recommendation).
    # Defaults approved by the owner on 2026-12-25; owner limits above are unchanged.
    # Default OFF so previously published backtest results reproduce exactly.
    rolling_dd_breaker_enabled: bool = False
    rolling_dd_windows: tuple[RollingDrawdownWindow, ...] = field(
        default_factory=lambda: PROPOSED_ROLLING_DD_WINDOWS
    )
    rolling_dd_flatten: bool = False  # False = halt new entries only; True = also flatten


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
    # Price basis of the OHLC bars (WP-07a). "mid" = legacy behaviour: bars are treated as mid
    # prices and every fill pays half the spread. "bid" = bid-only bars (HistData): buys fill at
    # bid + spread, sells at bid, and short stops/targets trigger on the ask (bid + spread).
    # "ask" = ask-only bars (mirror image). Default "mid" keeps published results reproducible;
    # use histdata_cost_config() / with_price_basis() to select the bid basis for HistData.
    price_basis: str = "mid"
    price_basis_by_symbol: dict[str, str] = field(default_factory=dict)
    # Seven-day instruments (WP-07b): swap is charged every calendar day, so the triple-swap
    # day must not add two extra days. None = use the broker profile (sessions / crypto path).
    seven_day_swap_symbols: tuple[str, ...] | None = None
    # Spread source when a bar has no spread column (WP-07c). "profile" = legacy order
    # (profile spread_typical, then default table). "median_live" = median live spread observed
    # on the broker's own H1 bars (spread_observed_median_price), then the legacy order.
    spread_source: str = "profile"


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


def recommended_risk_config(**overrides: object) -> RiskConfig:
    """RiskConfig with the rolling multi-day drawdown breaker switched ON (halt entries only).

    Owner limits are identical to RiskConfig(); only the owner-approved rolling breaker is enabled.
    Keyword overrides are passed to dataclasses.replace for research variants.
    """
    cfg = RiskConfig(rolling_dd_breaker_enabled=True)
    if overrides:
        cfg = replace(cfg, **overrides)  # type: ignore[arg-type]
    return cfg


def recommended_backtest_config(**overrides: object) -> BacktestConfig:
    """BacktestConfig preset using recommended_risk_config() (rolling breaker ON)."""
    cfg = BacktestConfig(risk=recommended_risk_config())
    if overrides:
        cfg = replace(cfg, **overrides)  # type: ignore[arg-type]
    return cfg


PRICE_BASES: tuple[str, ...] = ("mid", "bid", "ask")


def with_price_basis(costs: CostConfig, basis: str, symbols: tuple[str, ...] = ()) -> CostConfig:
    """Return a copy of ``costs`` with the price basis set (globally, or per symbol)."""
    if basis not in PRICE_BASES:
        raise ValueError(f"price basis must be one of {PRICE_BASES}, got {basis!r}")
    if symbols:
        by_sym = dict(costs.price_basis_by_symbol)
        by_sym.update({sym: basis for sym in symbols})
        return replace(costs, price_basis_by_symbol=by_sym)
    return replace(costs, price_basis=basis)


def histdata_cost_config(costs: CostConfig | None = None, **overrides: object) -> CostConfig:
    """CostConfig for HistData bars, which are BID prices (price_basis="bid")."""
    cfg = with_price_basis(costs or CostConfig(), "bid")
    if overrides:
        cfg = replace(cfg, **overrides)  # type: ignore[arg-type]
    return cfg
