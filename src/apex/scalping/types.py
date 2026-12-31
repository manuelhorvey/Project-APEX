"""Immutable domain types for the autonomous multi-agent scalping layer (ADR-0009)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from apex.domain import AssetClass, Bar, RiskDecision, Side, Timeframe

__all__ = [
    "AgentAssessment",
    "AgentCorrelationReport",
    "AgentRole",
    "AgentVerdict",
    "ApprovalRecord",
    "CircuitBreakerStatus",
    "CostAdjustedExpectancy",
    "MarketSnapshot",
    "ScalpingDashboardSnapshot",
    "ScalpingMode",
    "ScalpingOpportunity",
    "ScalpingStrategyKind",
    "StrategyEvidence",
    "StrategyHealthRecord",
]


class ScalpingStrategyKind(StrEnum):
    """Supported causal scalping strategy archetypes."""

    MOMENTUM_SCALP = "MOMENTUM_SCALP"
    EMA_PULLBACK = "EMA_PULLBACK"
    BREAKOUT_RETEST = "BREAKOUT_RETEST"
    MEAN_REVERSION_SCALP = "MEAN_REVERSION_SCALP"
    LIQUIDITY_SWEEP = "LIQUIDITY_SWEEP"


class AgentRole(StrEnum):
    """Seven independent agent roles defined in the scalping approval architecture."""

    MARKET_INTELLIGENCE = "MARKET_INTELLIGENCE"
    STRATEGY_SPECIALIST = "STRATEGY_SPECIALIST"
    QUANTITATIVE_VALIDATION = "QUANTITATIVE_VALIDATION"
    EXECUTION_INTELLIGENCE = "EXECUTION_INTELLIGENCE"
    RISK_AUTHORITY = "RISK_AUTHORITY"
    ADVERSARIAL_REVIEWER = "ADVERSARIAL_REVIEWER"
    FINAL_COORDINATOR = "FINAL_COORDINATOR"


class AgentVerdict(StrEnum):
    """Independent verdict emitted by a single assessor."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"
    ABSTAIN = "ABSTAIN"


class ScalpingMode(StrEnum):
    """Execution mode for the scalping pipeline (live broker remains interlocked)."""

    OBSERVATION = "OBSERVATION"
    SIMULATED = "SIMULATED"


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    """Point-in-time market and microstructure snapshot for a single symbol."""

    symbol: str
    asset_class: AssetClass
    timeframe: Timeframe
    timestamp: datetime
    bid: float
    ask: float
    point_size: float
    recent_avg_spread_points: float
    bars: tuple[Bar, ...]
    contract_size: float = 100_000.0
    pip_size: float = 0.0001
    commission_per_lot_usd: float = 0.0
    expected_slippage_points: float = 2.0
    quote_to_usd: float = 1.0
    feed_age_seconds: float = 0.0
    latency_ms: float = 25.0
    session_name: str = "LONDON"
    news_blackout: bool = False

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None:
            msg = "MarketSnapshot timestamp must be timezone-aware (UTC)"
            raise ValueError(msg)
        if self.bid <= 0.0 or self.ask <= 0.0 or self.ask < self.bid:
            msg = "MarketSnapshot bid/ask must be positive with ask >= bid"
            raise ValueError(msg)
        if self.point_size <= 0.0:
            msg = "MarketSnapshot point_size must be strictly positive"
            raise ValueError(msg)

    @property
    def spread_price(self) -> float:
        """Current ask - bid spread in price units."""
        return self.ask - self.bid

    @property
    def spread_points(self) -> float:
        """Current spread expressed in broker points."""
        return self.spread_price / self.point_size

    @property
    def mid_price(self) -> float:
        """Current bid/ask midpoint."""
        return 0.5 * (self.bid + self.ask)


@dataclass(frozen=True, slots=True)
class CostAdjustedExpectancy:
    """Full transaction-cost and expected-value breakdown for a candidate setup."""

    lots: float
    gross_reward_usd: float
    gross_risk_usd: float
    spread_cost_usd: float
    commission_usd: float
    slippage_cost_usd: float
    total_cost_usd: float
    net_reward_usd: float
    net_risk_usd: float
    net_rr: float
    win_prob_estimate: float
    expected_value_usd: float
    cost_to_reward_ratio: float
    is_positive: bool


@dataclass(frozen=True, slots=True)
class StrategyEvidence:
    """Empirical walk-forward / out-of-sample evidence for a strategy+symbol pair.

    Every research trial must be counted honestly; strategies without statistically
    defensible OOS edge fail closed (is_statistically_valid=False).
    """

    strategy_id: str
    symbol: str
    trials_evaluated: int
    oos_trades: int
    oos_win_rate: float
    oos_profit_factor: float
    deflated_sharpe_ratio: float
    net_expectancy_usd: float
    min_oos_trades: int = 30
    min_dsr: float = 0.95

    @property
    def is_statistically_valid(self) -> bool:
        """Return True only when OOS sample size, DSR, PF, and expectancy all pass."""
        return (
            self.oos_trades >= self.min_oos_trades
            and self.deflated_sharpe_ratio >= self.min_dsr
            and self.oos_profit_factor > 1.0
            and self.net_expectancy_usd > 0.0
            and 0.0 < self.oos_win_rate < 1.0
        )


@dataclass(frozen=True, slots=True)
class ScalpingOpportunity:
    """Ranked candidate setup produced by the pulse scanner."""

    opportunity_id: str
    symbol: str
    asset_class: AssetClass
    timeframe: Timeframe
    strategy_kind: ScalpingStrategyKind
    strategy_id: str
    side: Side
    entry_price: float
    stop_loss: float
    take_profit: float
    stop_distance: float
    target_distance: float
    atr: float
    regime: str
    expectancy: CostAdjustedExpectancy
    rank_score: float
    created_at: datetime
    metadata: Mapping[str, float | str] = field(
        default_factory=lambda: MappingProxyType({})
    )


@dataclass(frozen=True, slots=True)
class AgentAssessment:
    """Recorded, immutable assessment produced by one independent agent."""

    agent_role: AgentRole
    verdict: AgentVerdict
    score: float
    max_score: float
    feature_inputs: tuple[str, ...]
    mandatory_veto: bool
    reasons: tuple[str, ...]
    evaluated_at: datetime

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= self.max_score:
            msg = f"AgentAssessment score {self.score} outside [0, {self.max_score}]"
            raise ValueError(msg)
        if not self.feature_inputs:
            msg = "AgentAssessment must declare the distinct feature_inputs used"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    """Final multi-agent approval record required prior to any OrderIntent submission.

    Mandatory vetoes are strictly separated from confidence_score: a 95/100 score
    can never override a failed risk, execution, quantitative, or adversarial check.
    """

    approval_id: str
    opportunity_id: str
    intent_id: str
    approved: bool
    confidence_score: float
    min_confidence_required: float
    mandatory_vetoes: tuple[str, ...]
    assessments: tuple[AgentAssessment, ...]
    risk_decision: RiskDecision | None
    decided_at: datetime

    @property
    def has_mandatory_veto(self) -> bool:
        """Return True if any mandatory agent vetoed the trade."""
        return len(self.mandatory_vetoes) > 0


@dataclass(frozen=True, slots=True)
class StrategyHealthRecord:
    """Rolling live/shadow health metrics and kill-switch status for one strategy."""

    strategy_id: str
    trades: int
    wins: int
    net_pnl_usd: float
    consecutive_losses: int
    rolling_expectancy_usd: float
    max_drawdown_usd: float
    suspended: bool
    suspension_reason: str = ""


@dataclass(frozen=True, slots=True)
class CircuitBreakerStatus:
    """Aggregate operational circuit-breaker state (Section 9 of mission brief)."""

    active: bool
    reasons: tuple[str, ...]
    checked_at: datetime


@dataclass(frozen=True, slots=True)
class AgentCorrelationReport:
    """Empirical independence report across agents recorded verdicts and scores."""

    observations: int
    pairwise_verdict_agreement: Mapping[str, float]
    pairwise_score_correlation: Mapping[str, float]
    feature_overlap_pairs: Mapping[str, tuple[str, ...]]
    independence_warning: bool


@dataclass(frozen=True, slots=True)
class ScalpingDashboardSnapshot:
    """Continuously updated Section 10 live operating dashboard summary."""

    timestamp: datetime
    mode: ScalpingMode
    account_balance_usd: float
    account_equity_usd: float
    free_margin_usd: float
    floating_pnl_usd: float
    realized_daily_pnl_usd: float
    open_positions_count: int
    symbols_scanned: int
    eligible_symbols: tuple[str, ...]
    ineligible_symbols: Mapping[str, tuple[str, ...]]
    regimes_by_symbol: Mapping[str, str]
    opportunities_found: int
    approvals_count: int
    rejections_by_reason: Mapping[str, int]
    strategy_health: Mapping[str, StrategyHealthRecord]
    circuit_breaker: CircuitBreakerStatus
    agent_correlation: AgentCorrelationReport
