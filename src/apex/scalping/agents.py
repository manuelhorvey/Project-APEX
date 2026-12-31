"""Seven-agent independent trade approval architecture & correlation tracker.

Each agent consumes a strictly defined, distinct subset of features and records
its own immutable AgentAssessment (including feature_inputs). Mandatory vetoes
are kept completely separate from confidence_score so a high score can NEVER
override a risk, execution, quantitative, or adversarial rejection.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from types import MappingProxyType

from apex.config import RiskLimitsConfig
from apex.domain import (
    OrderIntent,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    Side,
)
from apex.portfolio import PortfolioState
from apex.risk import IndependentRiskAuthority
from apex.runtime.calendar import (
    build_calendar_provider,
    build_default_calendar_provider,
    default_calendar_config,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.runtime.hygiene import DEFAULT_SPREAD_CAPS_POINTS, is_rollover_blackout
from apex.scalping.evidence import (
    DEFAULT_EVIDENCE_REGISTRY_PATH,
    EvidenceRegistry,
    EvidenceRegistryError,
    load_evidence_registry,
)
from apex.scalping.kill_switch import StrategyKillSwitch
from apex.scalping.types import (
    AgentAssessment,
    AgentCorrelationReport,
    AgentRole,
    AgentVerdict,
    ApprovalRecord,
    MarketSnapshot,
    ScalpingOpportunity,
    StrategyEvidence,
)
from apex.trade_management import EconomicCalendarProvider

__all__ = [
    "AdversarialReviewerAgent",
    "AgentCorrelationTracker",
    "ExecutionIntelligenceAgent",
    "FinalApprovalCoordinator",
    "MarketIntelligenceAgent",
    "QuantitativeValidationAgent",
    "RiskManagementAgent",
    "StrategySpecialistAgent",
    "build_reduce_only_close_intent",
    "charter_risk_limits",
]


def charter_risk_limits() -> RiskLimitsConfig:
    """Return owner-ratified Project APEX charter risk limits.

    Explicitly pins rolling 5-day 4.0% and 20-day 6.0% HARD drawdown halts
    (overriding PR #39 soft-scaling 6%/8% defaults pending owner ruling) and
    requires explicit take-profit targets for 1:2.5 minimum R:R enforcement.
    """
    return RiskLimitsConfig(
        max_risk_per_trade_pct=1.0,
        max_aggregate_risk_pct=2.0,
        daily_drawdown_halt_pct=2.5,
        rolling_5d_drawdown_halt_pct=4.0,
        rolling_20d_drawdown_halt_pct=6.0,
        rolling_drawdown_action="hard",
        min_reward_to_risk=2.5,
        max_concurrent_positions=4,
        min_lot_exception_max_risk_pct=0.0,
        min_lot_exception_max_concurrent=0,
        require_target_for_rr=True,
    )


def build_reduce_only_close_intent(
    position: Position,
    *,
    close_price: float,
    now: datetime,
    close_lots: float | None = None,
    strategy_id: str | None = None,
) -> OrderIntent:
    """Construct an explicit reduce-only close intent for an existing position.

    Never relies on implicit opposite-side netting of an entry signal (PR #38).
    """
    lots = position.lots if close_lots is None else min(close_lots, position.lots)
    if lots <= 0.0:
        msg = "Reduce-only close lots must be strictly positive"
        raise ValueError(msg)
    close_side = Side.SHORT if position.side is Side.LONG else Side.LONG
    ts = now.astimezone(UTC)
    raw = f"close|{position.position_id}|{lots:.8f}|{ts.isoformat()}"
    intent_id = f"rclose-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:14]}"
    # Emergency/reduce-only close intent carries a valid stop beyond close price
    stop_price = close_price * (1.01 if close_side is Side.SHORT else 0.99)
    return OrderIntent(
        intent_id=intent_id,
        strategy_id=strategy_id or position.strategy_id,
        symbol=position.symbol,
        side=close_side,
        order_type=OrderType.MARKET,
        lots=round(lots, 8),
        entry_price=close_price,
        stop_price=stop_price,
        target_price=None,
        risk_usd=0.0,
        created_at=ts,
        correlation_id=f"reduce_only:{position.position_id}",
    )


def _rsi(closes: Sequence[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    gains: list[float] = []
    losses: list[float] = []
    for idx in range(-period, 0):
        diff = closes[idx] - closes[idx - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss <= 1e-12:
        return 100.0 if avg_gain > 0.0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


class MarketIntelligenceAgent:
    """Agent 1 (max 20 pts): macro bar structure, trend alignment, and regime fit."""

    MAX_SCORE = 20.0
    FEATURES: tuple[str, ...] = (
        "bar_close_slope_20",
        "swing_hh_hl_structure",
        "regime_label",
        "directional_efficiency_10",
    )

    def assess(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        now: datetime,
    ) -> AgentAssessment:
        """Independently evaluate macro structure & directional bias."""
        bars = snap.bars
        if len(bars) < 20:
            return AgentAssessment(
                agent_role=AgentRole.MARKET_INTELLIGENCE,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=("MI_INSUFFICIENT_BAR_HISTORY",),
                evaluated_at=now.astimezone(UTC),
            )

        closes = [b.close for b in bars]
        slope20 = closes[-1] - closes[-20]
        net_move = abs(closes[-1] - closes[-10])
        path_len = sum(abs(closes[i] - closes[i - 1]) for i in range(-9, 0))
        efficiency = net_move / path_len if path_len > 1e-12 else 0.0

        recent_high = max(b.high for b in bars[-10:-1])
        prior_high = max(b.high for b in bars[-20:-10])
        recent_low = min(b.low for b in bars[-10:-1])
        prior_low = min(b.low for b in bars[-20:-10])

        score = 0.0
        reasons: list[str] = []

        # Directional alignment with macro slope / regime
        if opp.side is Side.LONG:
            if slope20 > 0.0:
                score += 6.0
            if recent_high >= prior_high and recent_low >= prior_low:
                score += 6.0
            if opp.regime in ("TREND_UP", "VOLATILE_EXPANSION"):
                score += 5.0
            elif opp.regime == "RANGE":
                score += 3.0
            else:
                reasons.append("MI_COUNTER_MACRO_TREND")
        else:
            if slope20 < 0.0:
                score += 6.0
            if recent_high <= prior_high and recent_low <= prior_low:
                score += 6.0
            if opp.regime in ("TREND_DOWN", "VOLATILE_EXPANSION"):
                score += 5.0
            elif opp.regime == "RANGE":
                score += 3.0
            else:
                reasons.append("MI_COUNTER_MACRO_TREND")

        score += min(3.0, efficiency * 6.0)
        score = round(min(score, self.MAX_SCORE), 3)

        if score < 8.0:
            reasons.append("MI_WEAK_MARKET_STRUCTURE")
            return AgentAssessment(
                agent_role=AgentRole.MARKET_INTELLIGENCE,
                verdict=AgentVerdict.REJECT,
                score=score,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=tuple(reasons),
                evaluated_at=now.astimezone(UTC),
            )

        return AgentAssessment(
            agent_role=AgentRole.MARKET_INTELLIGENCE,
            verdict=AgentVerdict.APPROVE,
            score=score,
            max_score=self.MAX_SCORE,
            feature_inputs=self.FEATURES,
            mandatory_veto=False,
            reasons=("MI_STRUCTURE_CONFIRMED",),
            evaluated_at=now.astimezone(UTC),
        )


class StrategySpecialistAgent:
    """Agent 2 (max 20 pts): strategy geometry, invalidation, and R:R integrity."""

    MAX_SCORE = 20.0
    FEATURES: tuple[str, ...] = (
        "trigger_bar_body_ratio",
        "stop_distance_atr_ratio",
        "gross_reward_to_risk",
        "entry_invalidation_geometry",
    )

    def __init__(self, *, min_gross_rr: float = 2.5) -> None:
        self._min_gross_rr = min_gross_rr

    def assess(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        now: datetime,
    ) -> AgentAssessment:
        """Independently verify entry geometry, invalidation, and R:R."""
        reasons: list[str] = []
        if opp.stop_distance <= 0.0 or opp.target_distance <= 0.0 or opp.atr <= 0.0:
            return AgentAssessment(
                agent_role=AgentRole.STRATEGY_SPECIALIST,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=("STRAT_INVALID_SL_TP_GEOMETRY",),
                evaluated_at=now.astimezone(UTC),
            )

        # Verify SL/TP directionality
        if opp.side is Side.LONG and not (
            opp.stop_loss < opp.entry_price < opp.take_profit
        ):
            reasons.append("STRAT_LONG_BRACKET_INVALID")
        elif opp.side is Side.SHORT and not (
            opp.take_profit < opp.entry_price < opp.stop_loss
        ):
            reasons.append("STRAT_SHORT_BRACKET_INVALID")

        gross_rr = opp.target_distance / opp.stop_distance
        if gross_rr < self._min_gross_rr:
            reasons.append("STRAT_BELOW_MIN_RR")

        stop_atr = opp.stop_distance / opp.atr
        if stop_atr < 0.5 or stop_atr > 3.0:
            reasons.append("STRAT_STOP_OUT_OF_ATR_BAND")

        last_bar = snap.bars[-1]
        bar_range = max(last_bar.high - last_bar.low, snap.point_size)
        body_ratio = abs(last_bar.close - last_bar.open) / bar_range

        if reasons:
            return AgentAssessment(
                agent_role=AgentRole.STRATEGY_SPECIALIST,
                verdict=AgentVerdict.REJECT,
                score=2.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=tuple(reasons),
                evaluated_at=now.astimezone(UTC),
            )

        score = 8.0
        score += min(6.0, body_ratio * 8.0)
        score += min(6.0, (gross_rr - self._min_gross_rr + 1.0) * 3.0)
        score = round(min(score, self.MAX_SCORE), 3)
        return AgentAssessment(
            agent_role=AgentRole.STRATEGY_SPECIALIST,
            verdict=AgentVerdict.APPROVE,
            score=score,
            max_score=self.MAX_SCORE,
            feature_inputs=self.FEATURES,
            mandatory_veto=False,
            reasons=("STRAT_SETUP_VALID",),
            evaluated_at=now.astimezone(UTC),
        )


class QuantitativeValidationAgent:
    """Agent 3 (max 20 pts): empirical OOS evidence, DSR gate, and post-cost EV."""

    MAX_SCORE = 20.0
    FEATURES: tuple[str, ...] = (
        "oos_deflated_sharpe_ratio",
        "oos_trade_count",
        "oos_profit_factor",
        "cost_adjusted_expected_value",
    )

    def __init__(
        self,
        evidence_by_key: Mapping[tuple[str, str], StrategyEvidence] | None = None,
        *,
        registry: EvidenceRegistry | None = None,
        registry_error_reason: str | None = None,
    ) -> None:
        self._registry = registry
        self._registry_error_reason = registry_error_reason
        if registry is not None:
            self._evidence: dict[tuple[str, str], StrategyEvidence] = dict(
                registry.evidence_by_key
            )
            if evidence_by_key is not None:
                self._evidence.update(evidence_by_key)
        else:
            self._evidence = (
                dict(evidence_by_key) if evidence_by_key is not None else {}
            )

    @classmethod
    def from_registry_file(
        cls,
        path: Path | str = DEFAULT_EVIDENCE_REGISTRY_PATH,
        *,
        strict: bool = False,
    ) -> QuantitativeValidationAgent:
        """Construct QuantitativeValidationAgent from a SHA-256-verified registry.

        When strict=False (fail-closed runtime default), a missing or tampered
        registry yields an agent that vetoes every setup with an explicit
        registry integrity reason code.
        """
        reg_path = Path(path)
        try:
            registry = load_evidence_registry(reg_path, verify_hash=True)
        except EvidenceRegistryError:
            if strict:
                raise
            reason = (
                "QUANT_EVIDENCE_REGISTRY_MISSING"
                if not reg_path.exists()
                else "QUANT_EVIDENCE_REGISTRY_INVALID"
            )
            return cls(registry_error_reason=reason)
        return cls(registry=registry)

    @property
    def registry_sha256(self) -> str | None:
        """Return SHA-256 hash of the loaded evidence registry, if any."""
        return self._registry.registry_sha256 if self._registry is not None else None

    @property
    def approved_pairs(self) -> tuple[tuple[str, str], ...]:
        """Return sorted (strategy_id, symbol) pairs currently admitted."""
        return tuple(
            sorted(k for k, v in self._evidence.items() if v.is_statistically_valid)
        )

    def assess(
        self,
        opp: ScalpingOpportunity,
        now: datetime,
    ) -> AgentAssessment:
        """Fail-closed statistical gate: rejects strategies lacking proven OOS edge."""
        if self._registry_error_reason is not None:
            return AgentAssessment(
                agent_role=AgentRole.QUANTITATIVE_VALIDATION,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=(self._registry_error_reason,),
                evaluated_at=now.astimezone(UTC),
            )

        ev = self._evidence.get((opp.strategy_id, opp.symbol))
        reasons: list[str] = []

        if ev is None:
            return AgentAssessment(
                agent_role=AgentRole.QUANTITATIVE_VALIDATION,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=("QUANT_NO_OOS_EVIDENCE",),
                evaluated_at=now.astimezone(UTC),
            )

        if not ev.is_statistically_valid:
            if ev.oos_trades < ev.min_oos_trades:
                reasons.append("QUANT_INSUFFICIENT_OOS_SAMPLE")
            if ev.deflated_sharpe_ratio < ev.min_dsr:
                reasons.append("QUANT_DSR_BELOW_THRESHOLD")
            if ev.oos_profit_factor <= 1.0:
                reasons.append("QUANT_PF_NOT_PROFITABLE")
            if ev.net_expectancy_usd <= 0.0:
                reasons.append("QUANT_NEGATIVE_OOS_EXPECTANCY")
            return AgentAssessment(
                agent_role=AgentRole.QUANTITATIVE_VALIDATION,
                verdict=AgentVerdict.REJECT,
                score=3.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=tuple(reasons) or ("QUANT_UNPROVEN_EDGE",),
                evaluated_at=now.astimezone(UTC),
            )

        if not opp.expectancy.is_positive:
            return AgentAssessment(
                agent_role=AgentRole.QUANTITATIVE_VALIDATION,
                verdict=AgentVerdict.REJECT,
                score=5.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=("QUANT_NON_POSITIVE_COST_ADJUSTED_EV",),
                evaluated_at=now.astimezone(UTC),
            )

        dsr_pts = min(8.0, ev.deflated_sharpe_ratio * 8.0)
        pf_pts = min(6.0, max(0.0, (ev.oos_profit_factor - 1.0) * 6.0))
        ev_pts = min(6.0, max(0.0, opp.expectancy.net_rr * 1.5))
        score = round(min(dsr_pts + pf_pts + ev_pts, self.MAX_SCORE), 3)
        return AgentAssessment(
            agent_role=AgentRole.QUANTITATIVE_VALIDATION,
            verdict=AgentVerdict.APPROVE,
            score=score,
            max_score=self.MAX_SCORE,
            feature_inputs=self.FEATURES,
            mandatory_veto=False,
            reasons=("QUANT_OOS_EDGE_VERIFIED",),
            evaluated_at=now.astimezone(UTC),
        )


class _DefaultCalendar:
    """Sentinel selecting the shared default calendar snapshot."""


_DEFAULT_CALENDAR = _DefaultCalendar()


class ExecutionIntelligenceAgent:
    """Agent 4 (max 15 pts): live quote spread, hygiene caps, latency, and calendar."""

    MAX_SCORE = 15.0
    FEATURES: tuple[str, ...] = (
        "live_quote_spread_points",
        "spread_ratio_vs_recent_avg",
        "execution_latency_ms",
        "feed_age_seconds",
        "calendar_and_rollover_gate",
    )

    def __init__(
        self,
        *,
        max_feed_age_seconds: float = 30.0,
        max_latency_ms: float = 400.0,
        max_spread_ratio: float = 2.0,
        spread_caps_points: Mapping[str, float] | None = None,
        calendar_provider: EconomicCalendarProvider | _DefaultCalendar | None = (
            _DEFAULT_CALENDAR
        ),
        require_calendar_provider: bool = True,
        calendar_config: CalendarRuntimeConfig | None = None,
    ) -> None:
        self._max_feed_age = max_feed_age_seconds
        self._max_latency_ms = max_latency_ms
        self._max_spread_ratio = max_spread_ratio
        self._spread_caps = (
            spread_caps_points
            if spread_caps_points is not None
            else DEFAULT_SPREAD_CAPS_POINTS
        )
        if calendar_config is not None:
            if calendar_provider is not _DEFAULT_CALENDAR:
                raise ValueError(
                    "supply either calendar_provider or calendar_config, not both"
                )
            resolved = calendar_config
            if resolved.enabled and not resolved.snapshot_path:
                resolved = resolved.model_copy(
                    update={"snapshot_path": default_calendar_config().snapshot_path}
                )
            self._calendar: EconomicCalendarProvider | None = build_calendar_provider(
                resolved
            )
            if not resolved.enabled:
                self._calendar = None
        elif isinstance(calendar_provider, _DefaultCalendar):
            # Use the shared default snapshot unless the caller explicitly opts out.
            self._calendar = (
                build_default_calendar_provider() if require_calendar_provider else None
            )
        else:
            self._calendar = calendar_provider
        self._require_calendar = require_calendar_provider

    def assess(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        now: datetime,
    ) -> AgentAssessment:
        """Verify live microstructure, spread caps, rollover, and calendar freshness."""
        reasons: list[str] = []
        if snap.feed_age_seconds > self._max_feed_age:
            reasons.append("EXEC_STALE_MARKET_DATA")
        if snap.latency_ms > self._max_latency_ms:
            reasons.append("EXEC_EXCESSIVE_LATENCY")
        if snap.news_blackout:
            reasons.append("EXEC_NEWS_BLACKOUT")
        if is_rollover_blackout(now.astimezone(UTC), symbol=snap.symbol):
            reasons.append("EXEC_ROLLOVER_BLACKOUT")

        # Enforce PR #40 per-symbol spread caps using actual live quote spread
        cap = self._spread_caps.get(snap.symbol.upper())
        if cap is not None and snap.spread_points > cap:
            reasons.append("EXEC_SPREAD_CAP_EXCEEDED")
        if (
            snap.recent_avg_spread_points > 0.0
            and snap.spread_points
            > snap.recent_avg_spread_points * self._max_spread_ratio
        ):
            reasons.append("EXEC_SPREAD_EXPANSION")
        if not opp.expectancy.is_positive:
            reasons.append("EXEC_COSTS_ERODE_EXPECTANCY")

        # Reuse PR #38 calendar gate; require fresh snapshot when mandated
        if self._calendar is None:
            if self._require_calendar:
                reasons.append("EXEC_CALENDAR_SNAPSHOT_UNCONFIGURED")
        else:
            if self._calendar.active_windows(snap.symbol, now.astimezone(UTC)):
                reasons.append("EXEC_CALENDAR_EVENT_OR_STALE_FAILSAFE")

        if reasons:
            return AgentAssessment(
                agent_role=AgentRole.EXECUTION_INTELLIGENCE,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=tuple(reasons),
                evaluated_at=now.astimezone(UTC),
            )

        cost_pts = max(0.0, 7.0 * (1.0 - opp.expectancy.cost_to_reward_ratio))
        lat_pts = max(0.0, 4.0 * (1.0 - snap.latency_ms / self._max_latency_ms))
        fresh_pts = max(0.0, 4.0 * (1.0 - snap.feed_age_seconds / self._max_feed_age))
        score = round(min(cost_pts + lat_pts + fresh_pts, self.MAX_SCORE), 3)
        return AgentAssessment(
            agent_role=AgentRole.EXECUTION_INTELLIGENCE,
            verdict=AgentVerdict.APPROVE,
            score=score,
            max_score=self.MAX_SCORE,
            feature_inputs=self.FEATURES,
            mandatory_veto=False,
            reasons=("EXEC_CONDITIONS_ACCEPTABLE",),
            evaluated_at=now.astimezone(UTC),
        )


class RiskManagementAgent:
    """Agent 5 (max 15 pts): wraps IndependentRiskAuthority with absolute veto."""

    MAX_SCORE = 15.0
    FEATURES: tuple[str, ...] = (
        "independent_risk_authority_verdict",
        "portfolio_open_exposure",
        "strategy_kill_switch_state",
        "opposite_position_guard",
    )

    def __init__(
        self,
        risk_authority: IndependentRiskAuthority,
        *,
        strategy_kill_switch: StrategyKillSwitch | None = None,
    ) -> None:
        self._authority = risk_authority
        self._strategy_ks = strategy_kill_switch

    def assess(
        self,
        opp: ScalpingOpportunity,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
        now: datetime,
        *,
        fx_to_usd: Mapping[str, float] | None = None,
        bar_spread_price: float | None = None,
    ) -> tuple[AgentAssessment, RiskDecision | None]:
        """Delegate final risk authorization to IndependentRiskAuthority."""
        ts = now.astimezone(UTC)

        # Guard against PR #38 implicit opposite-side close bypass
        for pos in portfolio_state.open_positions:
            if pos.symbol == opp.symbol and pos.side is not opp.side:
                return (
                    AgentAssessment(
                        agent_role=AgentRole.RISK_AUTHORITY,
                        verdict=AgentVerdict.REJECT,
                        score=0.0,
                        max_score=self.MAX_SCORE,
                        feature_inputs=self.FEATURES,
                        mandatory_veto=True,
                        reasons=("RISK_OPPOSITE_POSITION_EXPLICIT_CLOSE_REQUIRED",),
                        evaluated_at=ts,
                    ),
                    None,
                )

        if self._strategy_ks is not None and self._strategy_ks.is_suspended(
            opp.strategy_id
        ):
            return (
                AgentAssessment(
                    agent_role=AgentRole.RISK_AUTHORITY,
                    verdict=AgentVerdict.REJECT,
                    score=0.0,
                    max_score=self.MAX_SCORE,
                    feature_inputs=self.FEATURES,
                    mandatory_veto=True,
                    reasons=(
                        f"RISK_STRATEGY_SUSPENDED:"
                        f"{self._strategy_ks.suspension_reason(opp.strategy_id)}",
                    ),
                    evaluated_at=ts,
                ),
                None,
            )

        decision = self._authority.evaluate_with_context(
            intent,
            portfolio_state,
            fx_to_usd=fx_to_usd,
            bar_spread_price=bar_spread_price,
            now=ts,
        )
        if not decision.is_approved:
            return (
                AgentAssessment(
                    agent_role=AgentRole.RISK_AUTHORITY,
                    verdict=AgentVerdict.REJECT,
                    score=0.0,
                    max_score=self.MAX_SCORE,
                    feature_inputs=self.FEATURES,
                    mandatory_veto=True,
                    reasons=decision.reasons or ("RISK_AUTHORITY_REJECTED",),
                    evaluated_at=ts,
                ),
                decision,
            )

        # Score risk quality (0..15) based on headroom (lower DD & fewer positions)
        pos_headroom = max(0.0, 1.0 - len(portfolio_state.open_positions) / 4.0)
        dd_headroom = max(0.0, 1.0 - portfolio_state.rolling_5d_dd_pct / 4.0)
        score = round(
            min(5.0 + 5.0 * pos_headroom + 5.0 * dd_headroom, self.MAX_SCORE), 3
        )
        return (
            AgentAssessment(
                agent_role=AgentRole.RISK_AUTHORITY,
                verdict=AgentVerdict.APPROVE,
                score=score,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=False,
                reasons=("RISK_AUTHORITY_APPROVED",),
                evaluated_at=ts,
            ),
            decision,
        )


class AdversarialReviewerAgent:
    """Agent 6 (max 10 pts): searches for overextension, chasing, and reversal traps."""

    MAX_SCORE = 10.0
    FEATURES: tuple[str, ...] = (
        "rsi_14_overextension",
        "ema21_atr_stretch_chasing",
        "opposing_wick_rejection_ratio",
        "nearby_opposing_swing_barrier",
    )

    def assess(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        now: datetime,
    ) -> AgentAssessment:
        """Challenge the setup; veto if chasing or hitting opposing structure."""
        bars = snap.bars
        closes = [b.close for b in bars]
        rsi14 = _rsi(closes, 14)

        # EMA21 stretch (chasing check)
        alpha = 2.0 / 22.0
        ema21 = closes[0]
        for c in closes[1:]:
            ema21 = alpha * c + (1.0 - alpha) * ema21
        stretch_atr = abs(opp.entry_price - ema21) / max(opp.atr, snap.point_size)

        last = bars[-1]
        bar_range = max(last.high - last.low, snap.point_size)
        upper_wick = (last.high - max(last.open, last.close)) / bar_range
        lower_wick = (min(last.open, last.close) - last.low) / bar_range

        critical: list[str] = []
        if opp.side is Side.LONG:
            if rsi14 >= 78.0:
                critical.append("ADV_RSI_OVERBOUGHT_EXHAUSTION")
            if stretch_atr >= 2.8 and opp.entry_price > ema21:
                critical.append("ADV_CHASING_OVEREXTENDED_LONG")
            if upper_wick >= 0.55:
                critical.append("ADV_HEAVY_UPPER_REJECTION_WICK")
            barrier = max(b.high for b in bars[-20:-1])
            if (
                barrier > opp.entry_price
                and (barrier - opp.entry_price) < 0.35 * opp.atr
            ):
                critical.append("ADV_IMMEDIATE_RESISTANCE_BARRIER")
        else:
            if rsi14 <= 22.0:
                critical.append("ADV_RSI_OVERSOLD_EXHAUSTION")
            if stretch_atr >= 2.8 and opp.entry_price < ema21:
                critical.append("ADV_CHASING_OVEREXTENDED_SHORT")
            if lower_wick >= 0.55:
                critical.append("ADV_HEAVY_LOWER_REJECTION_WICK")
            barrier = min(b.low for b in bars[-20:-1])
            if (
                barrier < opp.entry_price
                and (opp.entry_price - barrier) < 0.35 * opp.atr
            ):
                critical.append("ADV_IMMEDIATE_SUPPORT_BARRIER")

        if critical:
            return AgentAssessment(
                agent_role=AgentRole.ADVERSARIAL_REVIEWER,
                verdict=AgentVerdict.REJECT,
                score=0.0,
                max_score=self.MAX_SCORE,
                feature_inputs=self.FEATURES,
                mandatory_veto=True,
                reasons=tuple(critical),
                evaluated_at=now.astimezone(UTC),
            )

        stretch_pen = min(4.0, stretch_atr * 1.2)
        score = round(max(1.0, self.MAX_SCORE - stretch_pen), 3)
        return AgentAssessment(
            agent_role=AgentRole.ADVERSARIAL_REVIEWER,
            verdict=AgentVerdict.APPROVE,
            score=score,
            max_score=self.MAX_SCORE,
            feature_inputs=self.FEATURES,
            mandatory_veto=False,
            reasons=("ADV_NO_CRITICAL_OBJECTION",),
            evaluated_at=now.astimezone(UTC),
        )


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 1e-12 or dy <= 1e-12:
        return 0.0
    return num / (dx * dy)


class AgentCorrelationTracker:
    """Measures empirical verdict agreement, score correlation, and feature overlap."""

    def __init__(self) -> None:
        self._verdicts: dict[AgentRole, list[int]] = {}
        self._scores: dict[AgentRole, list[float]] = {}
        self._features: dict[AgentRole, frozenset[str]] = {}
        self._observations = 0

    def record(self, assessments: Sequence[AgentAssessment]) -> None:
        """Record one round of independent agent assessments."""
        self._observations += 1
        for a in assessments:
            self._verdicts.setdefault(a.agent_role, []).append(
                1 if a.verdict is AgentVerdict.APPROVE else 0
            )
            norm = a.score / a.max_score if a.max_score > 0.0 else 0.0
            self._scores.setdefault(a.agent_role, []).append(norm)
            self._features[a.agent_role] = frozenset(a.feature_inputs)

    def report(self) -> AgentCorrelationReport:
        """Compute pairwise agreement, score correlation, and feature-overlap checks."""
        roles = sorted(self._verdicts, key=lambda r: r.value)
        agreement: dict[str, float] = {}
        corr: dict[str, float] = {}
        overlap: dict[str, tuple[str, ...]] = {}
        warning = False

        for r1, r2 in combinations(roles, 2):
            key = f"{r1.value}__{r2.value}"
            v1 = self._verdicts[r1]
            v2 = self._verdicts[r2]
            n = min(len(v1), len(v2))
            agree = (
                sum(1 for a, b in zip(v1[:n], v2[:n], strict=True) if a == b) / n
                if n > 0
                else 0.0
            )
            agreement[key] = round(agree, 4)

            s1 = self._scores[r1][:n]
            s2 = self._scores[r2][:n]
            p = _pearson(s1, s2)
            corr[key] = round(p, 4)

            shared = tuple(sorted(self._features[r1] & self._features[r2]))
            if shared:
                overlap[key] = shared
                warning = True
            if n >= 10 and p >= 0.95:
                warning = True

        return AgentCorrelationReport(
            observations=self._observations,
            pairwise_verdict_agreement=MappingProxyType(agreement),
            pairwise_score_correlation=MappingProxyType(corr),
            feature_overlap_pairs=MappingProxyType(overlap),
            independence_warning=warning,
        )


@dataclass(frozen=True, slots=True)
class CoordinatorConfig:
    """Approval thresholds for Agent 7 (Final Trade Approval Coordinator)."""

    min_confidence_score: float = 70.0


class FinalApprovalCoordinator:
    """Agent 7: collects all 6 independent assessments and issues ApprovalRecord.

    Enforces:
    - All 6 distinct mandatory agent roles must be present (no self-approval).
    - Zero mandatory vetoes (risk, quant, execution, market, strategy, adversarial).
    - Valid RiskDecision with RiskVerdict.APPROVED.
    - confidence_score >= min_confidence_score (kept strictly separate from vetoes).
    """

    REQUIRED_ROLES: frozenset[AgentRole] = frozenset(
        {
            AgentRole.MARKET_INTELLIGENCE,
            AgentRole.STRATEGY_SPECIALIST,
            AgentRole.QUANTITATIVE_VALIDATION,
            AgentRole.EXECUTION_INTELLIGENCE,
            AgentRole.RISK_AUTHORITY,
            AgentRole.ADVERSARIAL_REVIEWER,
        }
    )

    def __init__(
        self,
        *,
        market_agent: MarketIntelligenceAgent,
        strategy_agent: StrategySpecialistAgent,
        quant_agent: QuantitativeValidationAgent,
        execution_agent: ExecutionIntelligenceAgent,
        risk_agent: RiskManagementAgent,
        adversarial_agent: AdversarialReviewerAgent,
        config: CoordinatorConfig | None = None,
        correlation_tracker: AgentCorrelationTracker | None = None,
    ) -> None:
        self._market = market_agent
        self._strategy = strategy_agent
        self._quant = quant_agent
        self._exec = execution_agent
        self._risk = risk_agent
        self._adv = adversarial_agent
        self._cfg = config if config is not None else CoordinatorConfig()
        self._tracker = (
            correlation_tracker
            if correlation_tracker is not None
            else AgentCorrelationTracker()
        )

    @property
    def correlation_tracker(self) -> AgentCorrelationTracker:
        """Return the empirical agent correlation & feature-overlap tracker."""
        return self._tracker

    def evaluate(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
        now: datetime,
        *,
        fx_to_usd: Mapping[str, float] | None = None,
    ) -> ApprovalRecord:
        """Run all 6 independent assessors and produce a binding ApprovalRecord."""
        ts = now.astimezone(UTC)
        a1 = self._market.assess(opp, snap, ts)
        a2 = self._strategy.assess(opp, snap, ts)
        a3 = self._quant.assess(opp, ts)
        a4 = self._exec.assess(opp, snap, ts)
        a5, risk_decision = self._risk.assess(
            opp,
            intent,
            portfolio_state,
            ts,
            fx_to_usd=fx_to_usd,
            bar_spread_price=snap.spread_price,
        )
        a6 = self._adv.assess(opp, snap, ts)

        assessments = (a1, a2, a3, a4, a5, a6)
        self._tracker.record(assessments)

        seen_roles = {a.agent_role for a in assessments}
        vetoes: list[str] = []
        if seen_roles != self.REQUIRED_ROLES:
            vetoes.append("COORD_MISSING_OR_DUPLICATE_AGENT_ROLE")

        for a in assessments:
            if a.mandatory_veto or a.verdict is not AgentVerdict.APPROVE:
                vetoes.extend(
                    f"{a.agent_role.value}:{r}" for r in (a.reasons or ("REJECTED",))
                )

        if (risk_decision is None or not risk_decision.is_approved) and not any(
            v.startswith(AgentRole.RISK_AUTHORITY.value) for v in vetoes
        ):
            vetoes.append("RISK_AUTHORITY:NO_APPROVED_RISK_DECISION")

        confidence_score = round(sum(a.score for a in assessments), 3)
        approved = (
            len(vetoes) == 0
            and confidence_score >= self._cfg.min_confidence_score
            and risk_decision is not None
            and risk_decision.verdict is RiskVerdict.APPROVED
        )

        raw = f"apr|{opp.opportunity_id}|{intent.intent_id}|{ts.isoformat()}"
        approval_id = f"apr-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:14]}"
        return ApprovalRecord(
            approval_id=approval_id,
            opportunity_id=opp.opportunity_id,
            intent_id=intent.intent_id,
            approved=approved,
            confidence_score=confidence_score,
            min_confidence_required=self._cfg.min_confidence_score,
            mandatory_vetoes=tuple(vetoes),
            assessments=assessments,
            risk_decision=risk_decision,
            decided_at=ts,
        )
