"""Candidate carry strategies for Project APEX Gate 3 Specialist B:
- M03aCarryTiltT01: FX carry tilt/filter on T01 TSMOM base signal (swing D1 & intraday H1)
- M03bConcentratedCarry: Small concentrated FX carry book (top_k <= 2 full-risk positions)
- M09OilBasisCarry: WTI/Brent commodity carry/basis using EIA WTI C1-C4 curve slope
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal
from carry_engine import CarryRateLookup, EIACurveLookup


def _atr14(view: BarHistoryView) -> float | None:
    if len(view) < 15:
        return None
    h = view.high
    lo = view.low
    c = view.close
    tr = np.maximum(
        h[1:] - lo[1:],
        np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
    )
    val = float(np.mean(tr[-14:]))
    return val if val > 0 else None


class M03aCarryTiltT01(Strategy):
    """M03(a): T01 TSMOM base signal filtered by 1-month-lagged FX carry differential.

    Takes T01 direction (+1/-1) only when direction * lagged_carry_diff_pct >= min_carry_pct.
    Otherwise emits direction = 0 (flat / exit).
    """

    name = "M03A_CARRY_TILT_T01"

    def __init__(
        self,
        carry_lookup: CarryRateLookup,
        lookback_bars: int = 60,
        rebalance_every_bars: int = 21,
        stop_atr_mult: float = 1.5,
        min_carry_pct: float = 0.0,
    ) -> None:
        self.carry_lookup = carry_lookup
        self.lookback_bars = lookback_bars
        self.rebalance_every_bars = rebalance_every_bars
        self.stop_atr_mult = stop_atr_mult
        self.min_carry_pct = min_carry_pct
        self._bar_counter: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "lookback_bars": self.lookback_bars,
            "rebalance_every_bars": self.rebalance_every_bars,
            "stop_atr_mult": self.stop_atr_mult,
            "min_carry_pct": self.min_carry_pct,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n <= self.lookback_bars:
                continue
            cnt = self._bar_counter.get(sym, 0)
            self._bar_counter[sym] = cnt + 1
            if cnt % self.rebalance_every_bars != 0:
                continue

            closes = view.close
            ret = float(closes[-1] / closes[-1 - self.lookback_bars] - 1.0)
            base_dir = 0 if ret == 0.0 else (1 if ret > 0.0 else -1)

            diff_pct = self.carry_lookup.get_diff_pct(sym, ts)
            if base_dir == 0 or diff_pct is None:
                direction = 0
            else:
                signed_carry = base_dir * diff_pct
                direction = base_dir if signed_carry >= self.min_carry_pct else 0

            atr = _atr14(view)
            stop_dist = atr * self.stop_atr_mult if atr is not None else None

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=abs(diff_pct) if diff_pct is not None else 1.0,
                    stop_distance=stop_dist,
                    tag=f"m03a_lb{self.lookback_bars}_mc{self.min_carry_pct}",
                )
            )
        return signals


class M03bConcentratedCarry(Strategy):
    """M03(b): Small concentrated FX carry book (at most top_k <= 2 full-risk positions).

    At each rebalance, ranks all available pairs by |lagged_carry_diff_pct|.
    Selects up to top_k pairs with |diff| >= min_carry_pct:
      - diff > 0 => LONG (earn +diff)
      - diff < 0 => SHORT (earn -diff)
    All other pairs receive direction = 0 (close if open).
    """

    name = "M03B_CONCENTRATED_CARRY"

    def __init__(
        self,
        carry_lookup: CarryRateLookup,
        top_k: int = 2,
        min_carry_pct: float = 1.5,
        rebalance_every_bars: int = 21,
        stop_atr_mult: float = 2.0,
    ) -> None:
        if top_k < 1 or top_k > 2:
            raise ValueError("top_k must be 1 or 2 to respect 2% aggregate risk cap")
        self.carry_lookup = carry_lookup
        self.top_k = top_k
        self.min_carry_pct = min_carry_pct
        self.rebalance_every_bars = rebalance_every_bars
        self.stop_atr_mult = stop_atr_mult
        self._global_bar_cnt = 0

    def params(self) -> dict[str, Any]:
        return {
            "top_k": self.top_k,
            "min_carry_pct": self.min_carry_pct,
            "rebalance_every_bars": self.rebalance_every_bars,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        cnt = self._global_bar_cnt
        self._global_bar_cnt += 1
        if cnt % self.rebalance_every_bars != 0:
            return []

        ranked: list[tuple[float, str, int, float | None]] = []
        for sym, view in history.items():
            atr = _atr14(view)
            if atr is None:
                continue
            diff_pct = self.carry_lookup.get_diff_pct(sym, ts)
            if diff_pct is None:
                continue
            abs_diff = abs(diff_pct)
            if abs_diff >= self.min_carry_pct:
                direction = 1 if diff_pct > 0 else -1
                ranked.append((abs_diff, sym, direction, atr * self.stop_atr_mult))

        # Sort descending by absolute carry differential (tie-break by symbol name for determinism)
        ranked.sort(key=lambda x: (-x[0], x[1]))
        chosen = {
            sym: (direction, stop_dist, abs_diff)
            for abs_diff, sym, direction, stop_dist in ranked[: self.top_k]
        }

        signals: list[Signal] = []
        # Emit exits (direction=0) first so slots/risk budget free up cleanly
        for sym in sorted(history.keys()):
            if sym not in chosen:
                signals.append(
                    Signal(symbol=sym, direction=0, strength=0.0, tag="m03b_exit")
                )
        for abs_diff, sym, direction, stop_dist in ranked[: self.top_k]:
            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=abs_diff,
                    stop_distance=stop_dist,
                    tag=f"m03b_k{self.top_k}_mc{self.min_carry_pct}",
                )
            )
        return signals


class M09OilBasisCarry(Strategy):
    """M09: Commodity carry/basis for WTI & Brent using causal 1-day-lagged EIA WTI C1-C4 slope.

    Positive slope (c1 > c2 or c1 > c4, backwardation) => LONG.
    Negative slope (contango) => SHORT if direction_mode == 'both' else FLAT.
    """

    name = "M09_OIL_BASIS_CARRY"

    def __init__(
        self,
        curve_lookup: EIACurveLookup,
        curve_leg: str = "c1_c2",
        min_slope_pct: float = 0.0,
        direction_mode: str = "both",
        stop_atr_mult: float = 1.5,
        rebalance_every_bars: int = 21,
    ) -> None:
        self.curve_lookup = curve_lookup
        self.curve_leg = curve_leg
        self.min_slope_pct = min_slope_pct
        self.direction_mode = direction_mode
        self.stop_atr_mult = stop_atr_mult
        self.rebalance_every_bars = rebalance_every_bars
        self._bar_counter: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "curve_leg": self.curve_leg,
            "min_slope_pct": self.min_slope_pct,
            "direction_mode": self.direction_mode,
            "stop_atr_mult": self.stop_atr_mult,
            "rebalance_every_bars": self.rebalance_every_bars,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        slope_pct = self.curve_lookup.get_slope_pct(ts, leg=self.curve_leg)
        for sym, view in history.items():
            atr = _atr14(view)
            if atr is None:
                continue
            cnt = self._bar_counter.get(sym, 0)
            self._bar_counter[sym] = cnt + 1
            if cnt % self.rebalance_every_bars != 0:
                continue

            if slope_pct is None:
                direction = 0
            elif slope_pct >= self.min_slope_pct and slope_pct > 0:
                direction = 1
            elif (
                self.direction_mode == "both"
                and slope_pct <= -self.min_slope_pct
                and slope_pct < 0
            ):
                direction = -1
            else:
                direction = 0

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=abs(slope_pct) if slope_pct is not None else 0.0,
                    stop_distance=atr * self.stop_atr_mult,
                    tag=f"m09_{self.curve_leg}_{self.direction_mode}",
                )
            )
        return signals
