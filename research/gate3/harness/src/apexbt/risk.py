"""Owner risk engine and optional EWMA volatility-scaling overlay (DR-04)."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

from apexbt.broker import BrokerProfile, BrokerSpecError
from apexbt.config import CostConfig, RiskConfig, RollingDrawdownWindow, VolOverlayConfig
from apexbt.costs import estimate_round_trip_cost_usd
from apexbt.types import Position, SkipReason


@dataclass(frozen=True, slots=True)
class SizingDecision:
    """Result of sizing and risk-limit checks for a candidate order."""

    approved: bool
    lots: float
    risk_usd: float
    stop_distance: float
    target_distance: float | None
    estimated_rt_cost_usd: float
    skip_reason: SkipReason | None = None
    detail: str = ""


def compute_atr(
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    period: int = 14,
) -> float:
    """Causal simple-mean ATR over the last period bars (matches Gate 2 feasibility.py)."""
    n = len(closes)
    if n < 2:
        return 0.0
    prev_closes = closes[:-1]
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - prev_closes), np.abs(lows[1:] - prev_closes)),
    )
    window = tr[-period:] if len(tr) >= period else tr
    return float(np.mean(window)) if len(window) > 0 else 0.0


def compute_ewma_vol_scale(
    closes: np.ndarray,
    cfg: VolOverlayConfig,
) -> float:
    """Causal EWMA volatility-scaling multiplier in [min_scale, max_scale]."""
    if not cfg.enabled:
        return 1.0
    if len(closes) < 3:
        return 1.0
    log_rets = np.diff(np.log(closes))
    lam = float(math.exp(-math.log(2.0) / max(1, cfg.ewma_halflife_bars)))
    var = float(log_rets[0] ** 2)
    for r in log_rets[1:]:
        var = lam * var + (1.0 - lam) * float(r * r)
    ann_vol = math.sqrt(max(var, 1e-16) * cfg.bars_per_year)
    if ann_vol <= 0.0:
        return cfg.max_scale
    raw_scale = cfg.target_annual_vol / ann_vol
    return float(min(cfg.max_scale, max(cfg.min_scale, raw_scale)))


def trading_day_key(ts: datetime, reset_hour_utc: int) -> str:
    """Return the server trading-day key (YYYY-MM-DD) given rollover hour in UTC."""
    shifted = ts - timedelta(hours=reset_hour_utc)
    return shifted.strftime("%Y-%m-%d")


@dataclass(slots=True)
class DailyDrawdownTracker:
    """Tracks equity-based daily drawdown and enforces the 2.5% halt with daily reset."""

    halt_pct: float
    reset_hour_utc: int
    current_day: str | None = None
    day_start_equity: float = 0.0
    halted: bool = False

    def update(self, ts: datetime, equity_usd: float) -> tuple[float, bool]:
        """Update tracker at timestamp ts; returns (daily_dd_pct, halted)."""
        day = trading_day_key(ts, self.reset_hour_utc)
        if self.current_day != day:
            self.current_day = day
            self.day_start_equity = max(equity_usd, 0.0)
            self.halted = False

        if self.day_start_equity <= 0.0:
            return 0.0, True

        dd_pct = max(0.0, (self.day_start_equity - equity_usd) / self.day_start_equity)
        if dd_pct >= self.halt_pct:
            self.halted = True
        return dd_pct, self.halted


def rolling_skip_reason(window: RollingDrawdownWindow) -> SkipReason:
    """Map a rolling window to its skip reason code."""
    if window.days == 5:
        return SkipReason.ROLLING_5D_DD_HALT
    if window.days == 20:
        return SkipReason.ROLLING_20D_DD_HALT
    return SkipReason.ROLLING_DD_HALT


@dataclass(slots=True)
class RollingDrawdownBreaker:
    """Rolling multi-day equity drawdown circuit breaker.

    For each configured window, tracks the peak mark-to-market equity observed within the
    trailing ``days`` calendar days (inclusive of the current observation). If equity is at
    least ``limit_pct`` below that rolling peak, the window is breached and new entries are
    halted. The halt lifts as soon as no window is breached any more, either because equity
    recovered or because the old peak rolled out of the window. Nothing is sticky.

    When disabled, ``update`` is a no-op returning ``(False, None)``.
    """

    windows: tuple[RollingDrawdownWindow, ...]
    enabled: bool = False
    _history: deque[tuple[datetime, float]] = field(default_factory=deque)
    breached: tuple[RollingDrawdownWindow, ...] = ()
    drawdowns: dict[int, float] = field(default_factory=dict)

    def update(self, ts: datetime, equity_usd: float) -> tuple[bool, RollingDrawdownWindow | None]:
        """Record equity at ts; return (halted, binding_window)."""
        if not self.enabled or not self.windows:
            return False, None
        hist = self._history
        hist.append((ts, equity_usd))
        max_days = max(w.days for w in self.windows)
        cutoff = ts - timedelta(days=max_days)
        while hist and hist[0][0] < cutoff:
            hist.popleft()

        breached: list[RollingDrawdownWindow] = []
        for w in self.windows:
            start = ts - timedelta(days=w.days)
            peak = equity_usd
            for t, eq in reversed(hist):
                if t < start:
                    break
                if eq > peak:
                    peak = eq
            dd = max(0.0, (peak - equity_usd) / peak) if peak > 0.0 else 1.0
            self.drawdowns[w.days] = dd
            if dd >= w.limit_pct:
                breached.append(w)
        self.breached = tuple(breached)
        if not breached:
            return False, None
        # Report the longest breached window (the slower, more structural loss).
        binding = max(breached, key=lambda w: w.days)
        return True, binding

    @property
    def halted(self) -> bool:
        return bool(self.breached)


def evaluate_and_size_order(
    *,
    symbol: str,
    equity_usd: float,
    open_positions: list[Position],
    daily_halted: bool,
    atr: float,
    stop_distance: float | None,
    target_distance: float | None,
    strength: float,
    vol_scale: float,
    bar_spread: float | None,
    fx_to_usd: dict[str, float],
    profile: BrokerProfile,
    risk_cfg: RiskConfig,
    cost_cfg: CostConfig,
    rolling_halt_window: RollingDrawdownWindow | None = None,
) -> SizingDecision:
    """Apply all owner risk rules and compute fixed-fractional ATR lot size rounded DOWN."""
    if daily_halted:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.DAILY_DD_HALT,
            detail="Daily drawdown halt active",
        )

    if rolling_halt_window is not None:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=rolling_skip_reason(rolling_halt_window),
            detail=(
                f"Rolling {rolling_halt_window.days}D drawdown halt active "
                f"(limit {rolling_halt_window.limit_pct:.2%})"
            ),
        )

    if equity_usd <= 0.0:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.INSUFFICIENT_EQUITY,
            detail=f"Equity <= 0 ({equity_usd:.2f})",
        )

    if len(open_positions) >= risk_cfg.max_concurrent_positions:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.MAX_POSITIONS_REACHED,
            detail=f"Open {len(open_positions)} >= {risk_cfg.max_concurrent_positions}",
        )

    spec = profile.get_symbol(symbol)
    if spec is None or not spec.offered:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.NOT_OFFERED,
            detail=f"{symbol} not offered on {profile.profile_id}",
        )

    missing = spec.check_sizing_ready()
    if missing:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.MISSING_SIZING_SPEC,
            detail="Fail-closed: missing " + ", ".join(missing),
        )

    try:
        val_per_price_lot = profile.value_per_price_unit_per_lot_usd(symbol, fx_to_usd)
    except BrokerSpecError as exc:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.MISSING_FX_RATE,
            detail=str(exc),
        )

    eff_stop = (
        float(stop_distance)
        if stop_distance is not None
        else float(atr * risk_cfg.default_stop_atr_mult)
    )
    if not math.isfinite(eff_stop) or eff_stop <= 0.0:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=0.0,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.INVALID_STOP,
            detail=f"Invalid stop: {eff_stop}",
        )

    if risk_cfg.enforce_stops_level:
        min_stop = spec.min_stop_distance
        if min_stop > 0.0 and eff_stop < min_stop - 1e-12:
            return SizingDecision(
                approved=False,
                lots=0.0,
                risk_usd=0.0,
                stop_distance=eff_stop,
                target_distance=target_distance,
                estimated_rt_cost_usd=0.0,
                skip_reason=SkipReason.STOPS_LEVEL_VIOLATION,
                detail=f"Stop {eff_stop:.6f} < broker stops_level {min_stop:.6f}",
            )

    if target_distance is not None:
        if not math.isfinite(target_distance) or target_distance <= 0.0:
            return SizingDecision(
                approved=False,
                lots=0.0,
                risk_usd=0.0,
                stop_distance=eff_stop,
                target_distance=target_distance,
                estimated_rt_cost_usd=0.0,
                skip_reason=SkipReason.MIN_RR_VIOLATION,
                detail=f"Invalid target distance: {target_distance}",
            )
        rr = target_distance / eff_stop
        if rr + 1e-9 < risk_cfg.min_reward_to_risk:
            return SizingDecision(
                approved=False,
                lots=0.0,
                risk_usd=0.0,
                stop_distance=eff_stop,
                target_distance=target_distance,
                estimated_rt_cost_usd=0.0,
                skip_reason=SkipReason.MIN_RR_VIOLATION,
                detail=f"R:R {rr:.2f} < minimum {risk_cfg.min_reward_to_risk:.2f}",
            )

    clamped_strength = min(1.0, max(0.0, float(strength)))
    clamped_vol = min(1.0, max(0.0, float(vol_scale)))
    if clamped_strength <= 0.0 or clamped_vol <= 0.0:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=eff_stop,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.VOL_OVERLAY_ZERO,
            detail=f"Zero scaling (strength={clamped_strength}, vol_scale={clamped_vol})",
        )

    per_trade_budget = equity_usd * risk_cfg.risk_per_trade_pct * clamped_strength * clamped_vol
    max_agg_budget = equity_usd * risk_cfg.max_aggregate_open_risk_pct
    current_open_risk = sum(p.initial_risk_usd for p in open_positions)
    remaining_agg_budget = max_agg_budget - current_open_risk

    if remaining_agg_budget <= 1e-9:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=eff_stop,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.AGGREGATE_RISK_CAP,
            detail=f"Open risk USD {current_open_risk:.2f} >= cap USD {max_agg_budget:.2f}",
        )

    eff_budget = min(per_trade_budget, remaining_agg_budget)

    stop_risk_per_lot = eff_stop * val_per_price_lot
    rt_cost_per_lot = (
        estimate_round_trip_cost_usd(symbol, 1.0, bar_spread, val_per_price_lot, profile, cost_cfg)
        if risk_cfg.include_costs_in_risk_budget
        else 0.0
    )
    total_risk_per_lot = stop_risk_per_lot + rt_cost_per_lot

    assert spec.volume_min is not None
    min_lot_risk = spec.volume_min * total_risk_per_lot

    raw_lots = eff_budget / total_risk_per_lot if total_risk_per_lot > 0 else 0.0
    lots = profile.round_volume_down(symbol, raw_lots)

    if min_lot_risk > eff_budget + 1e-9:
        reason = (
            SkipReason.AGGREGATE_RISK_CAP
            if min_lot_risk <= per_trade_budget + 1e-9
            else SkipReason.MIN_LOT_EXCEEDS_BUDGET
        )
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=min_lot_risk,
            stop_distance=eff_stop,
            target_distance=target_distance,
            estimated_rt_cost_usd=spec.volume_min * rt_cost_per_lot,
            skip_reason=reason,
            detail=f"Min-lot risk USD {min_lot_risk:.2f} > budget USD {eff_budget:.2f}",
        )

    if lots < spec.volume_min - 1e-12:
        return SizingDecision(
            approved=False,
            lots=0.0,
            risk_usd=0.0,
            stop_distance=eff_stop,
            target_distance=target_distance,
            estimated_rt_cost_usd=0.0,
            skip_reason=SkipReason.BELOW_MIN_LOT,
            detail=f"Rounded lots {lots:.4f} < volume_min {spec.volume_min:.4f}",
        )

    actual_risk_usd = lots * total_risk_per_lot
    est_rt_cost = lots * rt_cost_per_lot
    return SizingDecision(
        approved=True,
        lots=lots,
        risk_usd=actual_risk_usd,
        stop_distance=eff_stop,
        target_distance=target_distance,
        estimated_rt_cost_usd=est_rt_cost,
    )
