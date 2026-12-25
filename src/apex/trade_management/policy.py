"""TradeManagementPolicy protocol, composite policy engine, and config builder.

Composes rules with deterministic precedence and tie-breaking:
1. Evaluate all rules on the same causal snapshot.
2. CLOSE dominates all other actions (tie-break: lowest priority int, then rule_id).
3. MOVE_STOP proposals merge by most protective valid stop (max LONG / min SHORT),
   clamped monotonic (never loosens vs confirmed_stop or initial_stop), normalised to
   broker tick size, checked against stops_level / freeze_level, and filtered by
   anti-churn thresholds (min_step_ticks, min_step_atr_frac, min_modify_interval).
4. MOVE_TARGET proposals merge by tightest valid target (unless widening allowed).
5. PARTIAL_CLOSE selects highest-priority valid partial close respecting lot rules.
6. If nothing survives, returns `()` (NO CHANGE).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Protocol

from apex.domain import Side
from apex.trade_management.invariants import (
    check_broker_distance,
    clamp_monotonic_stop,
    is_stop_monotonic,
    normalise_partial_lots,
    normalise_stop_price,
    normalise_target_price,
)
from apex.trade_management.rules import (
    AfterPartialActivation,
    AlwaysActive,
    AtrMoveActivation,
    AtrTrailRule,
    BreakEvenRule,
    ChandelierTrailRule,
    DynamicTargetRule,
    EventRiskRule,
    FixedDistanceTrailRule,
    InitialStopRule,
    ManagementRule,
    MultiTargetLadderRule,
    ParabolicSarTrailRule,
    PartialCloseRule,
    PercentTrailRule,
    ProfitLockTrailRule,
    RMultipleActivation,
    SwingTrailRule,
    TimeStopRule,
    VolatilityRegimeExitRule,
)
from apex.trade_management.types import (
    ManagementAction,
    ManagementContext,
    ManagementProposal,
    PositionMgmtState,
    make_proposal_id,
)

__all__ = [
    "CompositeTradeManagementPolicy",
    "NoOpTradeManagementPolicy",
    "PolicyConfig",
    "TradeManagementPolicy",
    "build_policy_from_config",
]

_EPS = 1e-12


class TradeManagementPolicy(Protocol):
    """Protocol implemented by all trade-management policies."""

    @property
    def policy_id(self) -> str:
        """Unique policy identifier."""
        ...

    @property
    def policy_version(self) -> str:
        """Semantic version of the policy."""
        ...

    def evaluate(self, ctx: ManagementContext) -> tuple[ManagementProposal, ...]:
        """Evaluate `ctx` and return zero or more deterministic proposals."""
        ...


@dataclass(frozen=True, slots=True)
class NoOpTradeManagementPolicy:
    """Baseline policy that always emits NO CHANGE (empty tuple)."""

    policy_id: str = "noop"
    policy_version: str = "1.0.0"

    def evaluate(self, ctx: ManagementContext) -> tuple[ManagementProposal, ...]:
        """Always return an empty tuple."""
        _ = ctx
        return ()


@dataclass(frozen=True, slots=True)
class CompositeTradeManagementPolicy:
    """Deterministic, causal composite policy over an ordered tuple of rules."""

    policy_id: str
    policy_version: str
    rules: tuple[ManagementRule, ...]
    min_step_ticks: int = 1
    min_step_atr_frac: float = 0.0
    min_modify_interval_seconds: float = 0.0
    allow_target_widening: bool = False

    def evaluate(self, ctx: ManagementContext) -> tuple[ManagementProposal, ...]:
        """Evaluate all rules and merge proposals with deterministic invariants."""
        pos = ctx.position
        if pos.state in (PositionMgmtState.CLOSING, PositionMgmtState.CLOSED):
            return ()

        raw: list[ManagementProposal] = []
        for rule in self.rules:
            prop = rule.evaluate(
                ctx, policy_id=self.policy_id, policy_version=self.policy_version
            )
            if prop is not None and prop.action is not ManagementAction.NO_CHANGE:
                raw.append(prop)

        if not raw:
            return ()

        # 1. CLOSE dominates all other proposals.
        closes = [p for p in raw if p.action is ManagementAction.CLOSE]
        if closes:
            closes.sort(key=lambda p: (p.priority, p.rule_id, p.proposal_id))
            return (closes[0],)

        # Anti-churn interval check for non-close modifications.
        in_cooldown = (
            self.min_modify_interval_seconds > 0
            and pos.last_modified_at is not None
            and (ctx.now - pos.last_modified_at).total_seconds()
            < self.min_modify_interval_seconds
        )

        out: list[ManagementProposal] = []

        # 2. PARTIAL_CLOSE
        partials = [p for p in raw if p.action is ManagementAction.PARTIAL_CLOSE]
        if partials:
            partials.sort(key=lambda p: (p.priority, p.rule_id, p.proposal_id))
            winner = partials[0]
            lots = normalise_partial_lots(
                winner.close_lots or 0.0, pos.confirmed_lots, ctx.spec
            )
            if lots > 0:
                new_id = make_proposal_id(
                    position_id=pos.position_id,
                    decided_at=ctx.now,
                    rule_id=winner.rule_id,
                    action=ManagementAction.PARTIAL_CLOSE,
                    requested_stop=None,
                    requested_target=None,
                    close_lots=lots,
                )
                out.append(replace(winner, proposal_id=new_id, close_lots=lots))

        # 3. MOVE_STOP merged by most protective valid stop
        if not in_cooldown:
            best_stop_prop = self._merge_stops(ctx, raw)
            if best_stop_prop is not None:
                out.append(best_stop_prop)

            # 4. MOVE_TARGET merged by tightest valid target
            best_tp_prop = self._merge_targets(ctx, raw)
            if best_tp_prop is not None:
                out.append(best_tp_prop)

        return tuple(out)

    def _merge_stops(
        self, ctx: ManagementContext, raw: list[ManagementProposal]
    ) -> ManagementProposal | None:
        pos = ctx.position
        stop_props = [
            p
            for p in raw
            if p.action is ManagementAction.MOVE_STOP and p.requested_stop is not None
        ]
        if not stop_props:
            return None

        candidates: list[tuple[float, ManagementProposal]] = []
        for prop in stop_props:
            if prop.requested_stop is None:
                continue
            clamped = clamp_monotonic_stop(pos, prop.requested_stop)
            norm = normalise_stop_price(clamped, pos.side, ctx.spec)
            if not is_stop_monotonic(pos, norm):
                continue
            ok, _reason = check_broker_distance(
                norm, pos.side, ctx.quote, ctx.spec, is_stop=True
            )
            if not ok:
                continue
            candidates.append((norm, prop))

        if not candidates:
            return None

        # Most protective stop: max for LONG, min for SHORT; deterministic tie-break.
        if pos.side is Side.LONG:
            candidates.sort(
                key=lambda item: (-item[0], item[1].priority, item[1].rule_id)
            )
        else:
            candidates.sort(
                key=lambda item: (item[0], item[1].priority, item[1].rule_id)
            )
        best_price, winner = candidates[0]

        # Suppress no-op or sub-threshold churn against confirmed_stop.
        if pos.confirmed_stop is not None:
            delta = (
                best_price - pos.confirmed_stop
                if pos.side is Side.LONG
                else pos.confirmed_stop - best_price
            )
            min_step = max(
                self.min_step_ticks * ctx.spec.tick_size,
                self.min_step_atr_frac * ctx.market.atr,
            )
            if delta < max(_EPS, min_step - _EPS):
                return None

        new_id = make_proposal_id(
            position_id=pos.position_id,
            decided_at=ctx.now,
            rule_id=winner.rule_id,
            action=ManagementAction.MOVE_STOP,
            requested_stop=best_price,
            requested_target=None,
            close_lots=None,
        )
        return replace(winner, proposal_id=new_id, requested_stop=best_price)

    def _merge_targets(
        self, ctx: ManagementContext, raw: list[ManagementProposal]
    ) -> ManagementProposal | None:
        pos = ctx.position
        tp_props = [
            p
            for p in raw
            if p.action is ManagementAction.MOVE_TARGET
            and p.requested_target is not None
        ]
        if not tp_props:
            return None

        candidates: list[tuple[float, ManagementProposal]] = []
        for prop in tp_props:
            if prop.requested_target is None:
                continue
            norm = normalise_target_price(prop.requested_target, pos.side, ctx.spec)
            if pos.confirmed_target is not None and not self.allow_target_widening:
                if pos.side is Side.LONG and norm > pos.confirmed_target + _EPS:
                    continue
                if pos.side is Side.SHORT and norm < pos.confirmed_target - _EPS:
                    continue
            ok, _reason = check_broker_distance(
                norm, pos.side, ctx.quote, ctx.spec, is_stop=False
            )
            if not ok:
                continue
            candidates.append((norm, prop))

        if not candidates:
            return None

        # Tightest target: min for LONG, max for SHORT; deterministic tie-break.
        if pos.side is Side.LONG:
            candidates.sort(
                key=lambda item: (item[0], item[1].priority, item[1].rule_id)
            )
        else:
            candidates.sort(
                key=lambda item: (-item[0], item[1].priority, item[1].rule_id)
            )
        best_tp, winner = candidates[0]

        if pos.confirmed_target is not None:
            diff = abs(best_tp - pos.confirmed_target)
            min_step = self.min_step_ticks * ctx.spec.tick_size
            if diff < max(_EPS, min_step - _EPS):
                return None

        new_id = make_proposal_id(
            position_id=pos.position_id,
            decided_at=ctx.now,
            rule_id=winner.rule_id,
            action=ManagementAction.MOVE_TARGET,
            requested_stop=None,
            requested_target=best_tp,
            close_lots=None,
        )
        return replace(winner, proposal_id=new_id, requested_target=best_tp)


@dataclass(frozen=True, slots=True)
class PolicyConfig:
    """Declarative configuration for constructing a `CompositeTradeManagementPolicy`."""

    policy_id: str = "default"
    policy_version: str = "1.0.0"
    min_step_ticks: int = 1
    min_step_atr_frac: float = 0.0
    min_modify_interval_seconds: float = 0.0
    allow_target_widening: bool = False
    rules: tuple[Mapping[str, object], ...] = ()


def _float(d: Mapping[str, object], key: str, default: float) -> float:
    v = d.get(key, default)
    return float(v) if isinstance(v, (int, float)) else default


def _int(d: Mapping[str, object], key: str, default: int) -> int:
    v = d.get(key, default)
    return int(v) if isinstance(v, (int, float)) else default


def _bool(d: Mapping[str, object], key: str, default: bool) -> bool:
    v = d.get(key, default)
    return bool(v) if isinstance(v, bool) else default


def _build_gate(spec: Mapping[str, object]) -> (
    AlwaysActive | RMultipleActivation | AtrMoveActivation | AfterPartialActivation
):
    if "activation_r" in spec:
        return RMultipleActivation(min_r=_float(spec, "activation_r", 1.0))
    if "activation_atr" in spec:
        return AtrMoveActivation(min_atr_mult=_float(spec, "activation_atr", 1.0))
    if _bool(spec, "after_partial", False):
        return AfterPartialActivation(min_partials=_int(spec, "min_partials", 1))
    return AlwaysActive()


def build_policy_from_config(config: PolicyConfig) -> CompositeTradeManagementPolicy:
    """Build a `CompositeTradeManagementPolicy` from a declarative `PolicyConfig`."""
    built: list[ManagementRule] = []
    for raw_rule in config.rules:
        kind = str(raw_rule.get("type", "")).strip().lower()
        gate = _build_gate(raw_rule)
        if kind == "initial_stop":
            built.append(InitialStopRule())
        elif kind == "breakeven":
            built.append(
                BreakEvenRule(
                    activation=RMultipleActivation(
                        min_r=_float(raw_rule, "activation_r", 1.0)
                    ),
                    cost_buffered=_bool(raw_rule, "cost_buffered", True),
                    extra_buffer_price=_float(raw_rule, "extra_buffer_price", 0.0),
                )
            )
        elif kind == "fixed_trail":
            built.append(
                FixedDistanceTrailRule(
                    distance_price=_float(raw_rule, "distance_price", 0.0),
                    use_close_anchor=_bool(raw_rule, "use_close_anchor", False),
                    activation=gate,
                )
            )
        elif kind == "percent_trail":
            built.append(
                PercentTrailRule(
                    trail_pct=_float(raw_rule, "trail_pct", 0.02),
                    use_close_anchor=_bool(raw_rule, "use_close_anchor", False),
                    activation=gate,
                )
            )
        elif kind == "atr_trail":
            built.append(
                AtrTrailRule(
                    atr_mult=_float(raw_rule, "atr_mult", 2.0),
                    use_close_anchor=_bool(raw_rule, "use_close_anchor", False),
                    activation=gate,
                )
            )
        elif kind == "chandelier":
            built.append(
                ChandelierTrailRule(
                    lookback=_int(raw_rule, "lookback", 22),
                    atr_mult=_float(raw_rule, "atr_mult", 3.0),
                    activation=gate,
                )
            )
        elif kind == "swing_trail":
            built.append(
                SwingTrailRule(
                    pivot_left=_int(raw_rule, "pivot_left", 2),
                    pivot_right=_int(raw_rule, "pivot_right", 2),
                    buffer_atr_mult=_float(raw_rule, "buffer_atr_mult", 0.25),
                    require_structure_break=_bool(
                        raw_rule, "require_structure_break", False
                    ),
                    activation=gate,
                )
            )
        elif kind == "psar":
            built.append(
                ParabolicSarTrailRule(
                    step=_float(raw_rule, "step", 0.02),
                    max_step=_float(raw_rule, "max_step", 0.20),
                    activation=gate,
                )
            )
        elif kind == "profit_lock":
            built.append(ProfitLockTrailRule())
        elif kind == "partial_close":
            built.append(
                PartialCloseRule(
                    activation=RMultipleActivation(
                        min_r=_float(raw_rule, "activation_r", 1.0)
                    ),
                    close_fraction=_float(raw_rule, "close_fraction", 0.5),
                    max_partials=_int(raw_rule, "max_partials", 1),
                )
            )
        elif kind == "multi_tp":
            built.append(MultiTargetLadderRule())
        elif kind == "dynamic_target":
            built.append(
                DynamicTargetRule(
                    base_atr_mult=_float(raw_rule, "base_atr_mult", 3.0),
                    allow_widening=_bool(raw_rule, "allow_widening", False),
                    activation=gate,
                )
            )
        elif kind == "time_stop":
            max_b = raw_rule.get("max_bars")
            stale_b = raw_rule.get("stale_bars")
            built.append(
                TimeStopRule(
                    max_bars=int(max_b) if isinstance(max_b, (int, float)) else None,
                    stale_bars=(
                        int(stale_b) if isinstance(stale_b, (int, float)) else None
                    ),
                    stale_min_r=_float(raw_rule, "stale_min_r", 0.5),
                )
            )
        elif kind == "volatility_regime":
            built.append(
                VolatilityRegimeExitRule(
                    vol_shock_threshold=_float(raw_rule, "vol_shock_threshold", 2.5),
                    spread_spike_threshold=_float(
                        raw_rule, "spread_spike_threshold", 3.0
                    ),
                    close_on_trigger=_bool(raw_rule, "close_on_trigger", False),
                    tighten_atr_mult=_float(raw_rule, "tighten_atr_mult", 1.0),
                )
            )
        elif kind == "event_risk":
            built.append(
                EventRiskRule(
                    close_on_event=_bool(raw_rule, "close_on_event", False),
                    tighten_atr_mult=_float(raw_rule, "tighten_atr_mult", 0.75),
                )
            )
        else:
            msg = f"Unknown trade-management rule type: {kind!r}"
            raise ValueError(msg)

    return CompositeTradeManagementPolicy(
        policy_id=config.policy_id,
        policy_version=config.policy_version,
        rules=tuple(built),
        min_step_ticks=config.min_step_ticks,
        min_step_atr_frac=config.min_step_atr_frac,
        min_modify_interval_seconds=config.min_modify_interval_seconds,
        allow_target_widening=config.allow_target_widening,
    )
