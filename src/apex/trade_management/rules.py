"""Composable, deterministic, causal trade-management rules and activation gates.

Layer 4 module (`apex.trade_management.rules`).
Every rule evaluates strictly on closed bars <= t and immutable position/market state.
No rule mutates state or sends orders; each returns a `ManagementProposal` or `None`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from apex.domain import Bar, Side
from apex.regimes import RegimeLabel
from apex.trade_management.invariants import (
    cost_buffered_breakeven,
    normalise_partial_lots,
    validate_initial_stop,
)
from apex.trade_management.types import (
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    PositionMgmtState,
    make_proposal_id,
)

__all__ = [
    "ActivationGate",
    "AfterPartialActivation",
    "AlwaysActive",
    "AtrMoveActivation",
    "AtrTrailRule",
    "BreakEvenRule",
    "ChandelierTrailRule",
    "DynamicTargetRule",
    "EventRiskRule",
    "FixedDistanceTrailRule",
    "InitialStopRule",
    "ManagementRule",
    "MultiTargetLadderRule",
    "ParabolicSarTrailRule",
    "PartialCloseRule",
    "PercentTrailRule",
    "ProfitLockTrailRule",
    "RMultipleActivation",
    "StructureActivation",
    "SwingTrailRule",
    "TimeStopRule",
    "VolatilityRegimeExitRule",
]


class ActivationGate(Protocol):
    """Causal boolean gate controlling when a management rule activates."""

    def is_active(self, ctx: ManagementContext) -> bool:
        """Return True iff the rule is allowed to act on `ctx`."""
        ...


@dataclass(frozen=True, slots=True)
class AlwaysActive:
    """Gate that is always open."""

    def is_active(self, ctx: ManagementContext) -> bool:
        """Always return True."""
        _ = ctx
        return True


@dataclass(frozen=True, slots=True)
class RMultipleActivation:
    """Activate once MFE or current unrealized R reaches `min_r`."""

    min_r: float
    use_mfe: bool = True

    def is_active(self, ctx: ManagementContext) -> bool:
        """Return True when unrealized R or MFE R >= `min_r`."""
        if self.use_mfe:
            return ctx.position.mfe_r >= self.min_r
        ref = ctx.quote.closing_side(ctx.position.side)
        return ctx.position.current_r(ref) >= self.min_r


@dataclass(frozen=True, slots=True)
class AtrMoveActivation:
    """Activate once favorable excursion from entry reaches `min_atr_mult * atr`."""

    min_atr_mult: float

    def is_active(self, ctx: ManagementContext) -> bool:
        """Return True when favorable move >= `min_atr_mult * market.atr`."""
        if ctx.market.atr <= 0:
            return False
        pos = ctx.position
        move = (
            pos.best_extreme - pos.entry_price
            if pos.side is Side.LONG
            else pos.entry_price - pos.best_extreme
        )
        return move >= self.min_atr_mult * ctx.market.atr


@dataclass(frozen=True, slots=True)
class AfterPartialActivation:
    """Activate once at least `min_partials` partial closes have been confirmed."""

    min_partials: int = 1

    def is_active(self, ctx: ManagementContext) -> bool:
        """Return True when `position.partials_done >= min_partials`."""
        return ctx.position.partials_done >= self.min_partials


def _find_causal_pivot_lows(
    bars: Sequence[Bar], left: int, right: int
) -> list[tuple[int, float]]:
    """Return confirmed pivot lows `(index, low)` using strictly bars <= t."""
    n = len(bars)
    if n < left + right + 1:
        return []
    pivots: list[tuple[int, float]] = []
    for i in range(left, n - right):
        val = bars[i].low
        if all(bars[j].low > val for j in range(i - left, i)) and all(
            bars[j].low >= val for j in range(i + 1, i + right + 1)
        ):
            pivots.append((i, val))
    return pivots


def _find_causal_pivot_highs(
    bars: Sequence[Bar], left: int, right: int
) -> list[tuple[int, float]]:
    """Return confirmed pivot highs `(index, high)` using strictly bars <= t."""
    n = len(bars)
    if n < left + right + 1:
        return []
    pivots: list[tuple[int, float]] = []
    for i in range(left, n - right):
        val = bars[i].high
        if all(bars[j].high < val for j in range(i - left, i)) and all(
            bars[j].high <= val for j in range(i + 1, i + right + 1)
        ):
            pivots.append((i, val))
    return pivots


@dataclass(frozen=True, slots=True)
class StructureActivation:
    """Activate once a causal break-of-structure occurs in the trade direction."""

    pivot_left: int = 2
    pivot_right: int = 2

    def is_active(self, ctx: ManagementContext) -> bool:
        """Return True when latest close breaks the most recent opposing swing pivot."""
        bars = ctx.market.closed_bars
        if not bars:
            return False
        last_close = bars[-1].close
        if ctx.position.side is Side.LONG:
            highs = _find_causal_pivot_highs(bars, self.pivot_left, self.pivot_right)
            return bool(highs) and last_close > highs[-1][1]
        lows = _find_causal_pivot_lows(bars, self.pivot_left, self.pivot_right)
        return bool(lows) and last_close < lows[-1][1]


class ManagementRule(Protocol):
    """Protocol for a pure, deterministic, causal trade-management rule."""

    @property
    def rule_id(self) -> str:
        """Unique identifier for this rule instance."""
        ...

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Evaluate `ctx` and return a proposal or `None`."""
        ...


def _build_proposal(
    *,
    ctx: ManagementContext,
    rule_id: str,
    policy_id: str,
    policy_version: str,
    action: ManagementAction,
    reason_code: str,
    requested_stop: float | None = None,
    requested_target: float | None = None,
    close_lots: float | None = None,
    priority: int = 100,
) -> ManagementProposal:
    pos = ctx.position
    pid = make_proposal_id(
        position_id=pos.position_id,
        decided_at=ctx.now,
        rule_id=rule_id,
        action=action,
        requested_stop=requested_stop,
        requested_target=requested_target,
        close_lots=close_lots,
    )
    return ManagementProposal(
        proposal_id=pid,
        position_id=pos.position_id,
        strategy_id=pos.strategy_id,
        symbol=pos.symbol,
        action=action,
        requested_stop=requested_stop,
        requested_target=requested_target,
        close_lots=close_lots,
        reason_code=reason_code,
        rule_id=rule_id,
        policy_id=policy_id,
        policy_version=policy_version,
        decided_at=ctx.now,
        based_on_confirmed_stop=pos.confirmed_stop,
        priority=priority,
    )


@dataclass(frozen=True, slots=True)
class InitialStopRule:
    """Validate and propose initial protective stop when protection is pending."""

    rule_id: str = "initial_stop"
    priority: int = 10

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Emit MOVE_STOP to `initial_stop` if position is missing confirmed SL."""
        pos = ctx.position
        if pos.confirmed_stop is not None and pos.state not in (
            PositionMgmtState.PENDING_PROTECTION,
            PositionMgmtState.UNPROTECTED,
        ):
            return None
        valid, _reason = validate_initial_stop(
            pos.entry_price, pos.initial_stop, pos.side, ctx.spec, ctx.quote
        )
        if not valid:
            return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=pos.initial_stop,
            reason_code="INITIAL_STOP_PLACEMENT",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class BreakEvenRule:
    """Move stop to nominal or cost-buffered break-even once activation passes."""

    activation: ActivationGate = RMultipleActivation(min_r=1.0)
    cost_buffered: bool = True
    extra_buffer_price: float = 0.0
    rule_id: str = "breakeven"
    priority: int = 50

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose break-even stop if activation gate is open."""
        if not self.activation.is_active(ctx):
            return None
        pos = ctx.position
        cost = (pos.accrued_cost_price if self.cost_buffered else 0.0) + max(
            0.0, self.extra_buffer_price
        )
        target_sl = cost_buffered_breakeven(pos, cost)
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=target_sl,
            reason_code=(
                "BREAKEVEN_COST_BUFFERED" if self.cost_buffered else "BREAKEVEN_NOMINAL"
            ),
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class FixedDistanceTrailRule:
    """Trail stop at a fixed price distance from favorable extreme or best close."""

    distance_price: float
    use_close_anchor: bool = False
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "fixed_distance_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose fixed-distance trailing stop."""
        if self.distance_price <= 0 or not self.activation.is_active(ctx):
            return None
        pos = ctx.position
        anchor = pos.best_close if self.use_close_anchor else pos.best_extreme
        sl = (
            anchor - self.distance_price
            if pos.side is Side.LONG
            else anchor + self.distance_price
        )
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="TRAIL_FIXED_DISTANCE",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class PercentTrailRule:
    """Trail stop at a fixed percentage distance from favorable extreme/close."""

    trail_pct: float
    use_close_anchor: bool = False
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "percent_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose percentage-based trailing stop."""
        if not (0.0 < self.trail_pct < 1.0) or not self.activation.is_active(ctx):
            return None
        pos = ctx.position
        anchor = pos.best_close if self.use_close_anchor else pos.best_extreme
        sl = (
            anchor * (1.0 - self.trail_pct)
            if pos.side is Side.LONG
            else anchor * (1.0 + self.trail_pct)
        )
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="TRAIL_PERCENT",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class AtrTrailRule:
    """Trail stop at `atr_mult * atr` from favorable extreme or best close."""

    atr_mult: float = 2.0
    use_close_anchor: bool = False
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "atr_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose ATR-based trailing stop."""
        if (
            self.atr_mult <= 0
            or ctx.market.atr <= 0
            or not self.activation.is_active(ctx)
        ):
            return None
        pos = ctx.position
        anchor = pos.best_close if self.use_close_anchor else pos.best_extreme
        dist = self.atr_mult * ctx.market.atr
        sl = anchor - dist if pos.side is Side.LONG else anchor + dist
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="TRAIL_ATR",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class ChandelierTrailRule:
    """Chandelier Exit: N-bar high/low extreme minus/plus k*ATR."""

    lookback: int = 22
    atr_mult: float = 3.0
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "chandelier_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose Chandelier trailing stop using strictly closed bars <= t."""
        bars = ctx.market.closed_bars
        if (
            self.lookback <= 0
            or self.atr_mult <= 0
            or ctx.market.atr <= 0
            or not bars
            or not self.activation.is_active(ctx)
        ):
            return None
        window = bars[-self.lookback :]
        dist = self.atr_mult * ctx.market.atr
        if ctx.position.side is Side.LONG:
            sl = max(b.high for b in window) - dist
        else:
            sl = min(b.low for b in window) + dist
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="TRAIL_CHANDELIER",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class SwingTrailRule:
    """Causal swing-high/low and structure-based trailing stop."""

    pivot_left: int = 2
    pivot_right: int = 2
    buffer_atr_mult: float = 0.25
    buffer_price: float = 0.0
    require_structure_break: bool = False
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "swing_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose stop below latest confirmed swing low (LONG) or above swing high."""
        if not self.activation.is_active(ctx):
            return None
        bars = ctx.market.closed_bars
        if not bars:
            return None
        if self.require_structure_break and not StructureActivation(
            pivot_left=self.pivot_left, pivot_right=self.pivot_right
        ).is_active(ctx):
            return None
        buf = max(0.0, self.buffer_price) + max(0.0, self.buffer_atr_mult) * (
            ctx.market.atr
        )
        if ctx.position.side is Side.LONG:
            pivots = _find_causal_pivot_lows(bars, self.pivot_left, self.pivot_right)
            if not pivots:
                return None
            sl = pivots[-1][1] - buf
            reason = (
                "TRAIL_STRUCTURE_SWING"
                if self.require_structure_break
                else "TRAIL_SWING_LOW"
            )
        else:
            pivots = _find_causal_pivot_highs(bars, self.pivot_left, self.pivot_right)
            if not pivots:
                return None
            sl = pivots[-1][1] + buf
            reason = (
                "TRAIL_STRUCTURE_SWING"
                if self.require_structure_break
                else "TRAIL_SWING_HIGH"
            )
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code=reason,
            priority=self.priority,
        )


def _compute_causal_psar(
    bars: Sequence[Bar], side: Side, step: float, max_step: float
) -> float | None:
    """Compute causal Wilder Parabolic SAR for the current trade direction."""
    if len(bars) < 2:
        return None
    is_long = side is Side.LONG
    sar = bars[0].low if is_long else bars[0].high
    ep = bars[0].high if is_long else bars[0].low
    af = step
    for i in range(1, len(bars)):
        b = bars[i]
        prev = bars[i - 1]
        sar = sar + af * (ep - sar)
        if is_long:
            floor_val = min(prev.low, bars[i - 2].low) if i >= 2 else prev.low
            sar = min(sar, floor_val)
            if b.high > ep:
                ep = b.high
                af = min(max_step, af + step)
        else:
            ceil_val = max(prev.high, bars[i - 2].high) if i >= 2 else prev.high
            sar = max(sar, ceil_val)
            if b.low < ep:
                ep = b.low
                af = min(max_step, af + step)
    return sar if math.isfinite(sar) else None


@dataclass(frozen=True, slots=True)
class ParabolicSarTrailRule:
    """Causal Parabolic SAR trailing stop."""

    step: float = 0.02
    max_step: float = 0.20
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "psar_trail"
    priority: int = 60

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose causal Parabolic SAR stop level."""
        if (
            self.step <= 0
            or self.max_step < self.step
            or not self.activation.is_active(ctx)
        ):
            return None
        sar = _compute_causal_psar(
            ctx.market.closed_bars, ctx.position.side, self.step, self.max_step
        )
        if sar is None:
            return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sar,
            reason_code="TRAIL_PARABOLIC_SAR",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class ProfitLockTrailRule:
    """Stepped R-multiple profit-locking stop ladder.

    `steps` is a sequence of `(trigger_r, lock_r)` pairs, e.g.
    `((1.5, 0.5), (2.5, 1.5))`. When `mfe_r >= trigger_r`, stop locks at
    `entry +/- lock_r * initial_risk_per_unit`.
    """

    steps: tuple[tuple[float, float], ...] = ((1.5, 0.5), (2.5, 1.5), (3.5, 2.5))
    rule_id: str = "profit_lock_trail"
    priority: int = 55

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose highest triggered profit-lock stop level."""
        pos = ctx.position
        risk = pos.initial_risk_per_unit
        if risk <= 0 or not self.steps:
            return None
        triggered = [lock_r for trig_r, lock_r in self.steps if pos.mfe_r >= trig_r]
        if not triggered:
            return None
        best_lock_r = max(triggered)
        sl = (
            pos.entry_price + best_lock_r * risk
            if pos.side is Side.LONG
            else pos.entry_price - best_lock_r * risk
        )
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="TRAIL_PROFIT_LOCK",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class PartialCloseRule:
    """Take partial profit at an R-multiple or activation gate."""

    activation: ActivationGate = RMultipleActivation(min_r=1.0)
    close_fraction: float = 0.5
    max_partials: int = 1
    rule_id: str = "partial_close"
    priority: int = 40

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose partial close respecting broker `min_lot` and `lot_step`."""
        pos = ctx.position
        if (
            pos.partials_done >= self.max_partials
            or not (0.0 < self.close_fraction < 1.0)
            or not self.activation.is_active(ctx)
        ):
            return None
        raw_lots = pos.initial_lots * self.close_fraction
        lots = normalise_partial_lots(raw_lots, pos.confirmed_lots, ctx.spec)
        if lots <= 0:
            return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.PARTIAL_CLOSE,
            close_lots=lots,
            reason_code="PARTIAL_PROFIT_TAKE",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class MultiTargetLadderRule:
    """Multiple take-profit levels `((target_r, fraction_of_initial), ...)`."""

    rungs: tuple[tuple[float, float], ...] = ((1.0, 0.5), (2.0, 0.5))
    rule_id: str = "multi_target_ladder"
    priority: int = 35

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Execute next uncompleted take-profit rung when closing quote reaches it."""
        pos = ctx.position
        if not self.rungs or pos.partials_done >= len(self.rungs):
            return None
        ordered = tuple(sorted(self.rungs, key=lambda x: x[0]))
        target_r, frac = ordered[pos.partials_done]
        ref = ctx.quote.closing_side(pos.side)
        if pos.current_r(ref) < target_r:
            return None
        is_last = pos.partials_done == len(ordered) - 1
        if is_last or frac >= 1.0:
            return _build_proposal(
                ctx=ctx,
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version=policy_version,
                action=ManagementAction.CLOSE,
                close_lots=pos.confirmed_lots,
                reason_code=f"MULTI_TP_FINAL_R{target_r:.2f}",
                priority=self.priority,
            )
        lots = normalise_partial_lots(
            pos.initial_lots * frac, pos.confirmed_lots, ctx.spec
        )
        if lots <= 0:
            return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.PARTIAL_CLOSE,
            close_lots=lots,
            reason_code=f"MULTI_TP_RUNG_{pos.partials_done + 1}",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class DynamicTargetRule:
    """Volatility-scaled dynamic take-profit adjustment.

    By default (`allow_widening=False`), targets may only tighten or remain
    unchanged relative to the confirmed target.
    """

    base_atr_mult: float = 3.0
    min_vol_scale: float = 0.5
    max_vol_scale: float = 1.5
    allow_widening: bool = False
    activation: ActivationGate = AlwaysActive()
    rule_id: str = "dynamic_target"
    priority: int = 70

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose volatility-scaled take-profit price."""
        if (
            self.base_atr_mult <= 0
            or ctx.market.atr <= 0
            or not self.activation.is_active(ctx)
        ):
            return None
        pos = ctx.position
        vol_scale = min(
            self.max_vol_scale,
            max(self.min_vol_scale, 1.0 / ctx.market.volatility_ratio),
        )
        dist = self.base_atr_mult * ctx.market.atr * vol_scale
        tp = pos.entry_price + dist if pos.side is Side.LONG else pos.entry_price - dist
        if pos.confirmed_target is not None and not self.allow_widening:
            if pos.side is Side.LONG and tp > pos.confirmed_target:
                return None
            if pos.side is Side.SHORT and tp < pos.confirmed_target:
                return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_TARGET,
            requested_target=tp,
            reason_code="DYNAMIC_TARGET_VOL_SCALED",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class TimeStopRule:
    """Time-based exit rule: max bars, stale position, session end, weekend exit."""

    max_bars: int | None = None
    stale_bars: int | None = None
    stale_min_r: float = 0.5
    session_end_hour_utc: int | None = None
    weekend_exit_friday_hour_utc: int | None = None
    rule_id: str = "time_stop"
    priority: int = 20

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Propose CLOSE when any configured time/session condition fires."""
        pos = ctx.position
        reason: str | None = None
        if self.max_bars is not None and pos.bars_held >= self.max_bars:
            reason = "TIME_STOP_MAX_BARS"
        elif (
            self.stale_bars is not None
            and pos.bars_held >= self.stale_bars
            and pos.mfe_r < self.stale_min_r
        ):
            reason = "TIME_STOP_STALE"
        elif (
            self.weekend_exit_friday_hour_utc is not None
            and ctx.now.weekday() == 4
            and ctx.now.hour >= self.weekend_exit_friday_hour_utc
        ):
            reason = "TIME_STOP_WEEKEND"
        elif (
            self.session_end_hour_utc is not None
            and ctx.now.hour >= self.session_end_hour_utc
        ):
            reason = "TIME_STOP_SESSION_END"
        if reason is None:
            return None
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.CLOSE,
            close_lots=pos.confirmed_lots,
            reason_code=reason,
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class VolatilityRegimeExitRule:
    """Adjust stop or exit on volatility shock, spread spike, or regime invalidation."""

    vol_shock_threshold: float = 2.5
    spread_spike_threshold: float = 3.0
    invalid_regimes: tuple[RegimeLabel, ...] = (RegimeLabel.STRESS,)
    close_on_trigger: bool = False
    tighten_atr_mult: float = 1.0
    rule_id: str = "volatility_regime_exit"
    priority: int = 25

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Emit CLOSE or tighter MOVE_STOP when vol/spread/regime stress occurs."""
        reason: str | None = None
        if ctx.market.volatility_ratio >= self.vol_shock_threshold:
            reason = "VOLATILITY_SHOCK"
        elif ctx.market.spread_ratio >= self.spread_spike_threshold:
            reason = "SPREAD_SPIKE"
        elif ctx.regime is not None and ctx.regime.label in self.invalid_regimes:
            reason = f"REGIME_INVALIDATION_{ctx.regime.label.value}"
        if reason is None:
            return None
        pos = ctx.position
        if self.close_on_trigger:
            return _build_proposal(
                ctx=ctx,
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version=policy_version,
                action=ManagementAction.CLOSE,
                close_lots=pos.confirmed_lots,
                reason_code=reason,
                priority=self.priority,
            )
        if ctx.market.atr <= 0:
            return None
        ref = ctx.quote.closing_side(pos.side)
        dist = self.tighten_atr_mult * ctx.market.atr
        sl = ref - dist if pos.side is Side.LONG else ref + dist
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code=f"{reason}_TIGHTEN",
            priority=self.priority,
        )


@dataclass(frozen=True, slots=True)
class EventRiskRule:
    """Event-risk hook using `EconomicCalendarProvider` (no live feed required yet)."""

    close_on_event: bool = False
    tighten_atr_mult: float = 0.75
    rule_id: str = "event_risk"
    priority: int = 22

    def evaluate(
        self,
        ctx: ManagementContext,
        *,
        policy_id: str,
        policy_version: str,
    ) -> ManagementProposal | None:
        """Respond to active scheduled event windows via calendar provider."""
        if ctx.event_calendar is None:
            return None
        windows = ctx.event_calendar.active_windows(ctx.position.symbol, ctx.now)
        if not windows:
            return None
        pos = ctx.position
        if self.close_on_event:
            return _build_proposal(
                ctx=ctx,
                rule_id=self.rule_id,
                policy_id=policy_id,
                policy_version=policy_version,
                action=ManagementAction.CLOSE,
                close_lots=pos.confirmed_lots,
                reason_code="EVENT_RISK_CLOSE",
                priority=self.priority,
            )
        if ctx.market.atr <= 0:
            return None
        ref = ctx.quote.closing_side(pos.side)
        dist = self.tighten_atr_mult * ctx.market.atr
        sl = ref - dist if pos.side is Side.LONG else ref + dist
        return _build_proposal(
            ctx=ctx,
            rule_id=self.rule_id,
            policy_id=policy_id,
            policy_version=policy_version,
            action=ManagementAction.MOVE_STOP,
            requested_stop=sl,
            reason_code="EVENT_RISK_TIGHTEN",
            priority=self.priority,
        )
