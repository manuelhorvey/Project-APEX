"""Gate 3 Specialist C strategy plug-ins: R04 (FX cointegration pairs), R09 (BB reversion), S01/S02 (round-number filter)."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
from apexbt.config import CostConfig
from apexbt.risk import compute_atr
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

_DEFAULT_SPREADS = CostConfig().default_spread_price_units


def engle_granger_adf1(
    log_y: np.ndarray, log_x: np.ndarray
) -> tuple[float, float, float, float, float]:
    """Causal 2-step Engle-Granger cointegration test with ADF(1) on OLS residuals.

    Returns (alpha, beta, adf_t_stat, resid_mean, resid_std).
    """
    n = len(log_y)
    if n < 20 or len(log_x) != n:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    xm = float(np.mean(log_x))
    ym = float(np.mean(log_y))
    dx = log_x - xm
    dy = log_y - ym
    var_x = float(np.dot(dx, dx))
    if var_x <= 1e-18:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    beta = float(np.dot(dx, dy) / var_x)
    alpha = ym - beta * xm
    e = log_y - (alpha + beta * log_x)
    sd = float(np.std(e, ddof=1))
    if sd <= 1e-12:
        return alpha, beta, 0.0, 0.0, 0.0

    # ADF(1): de_t = gamma * e_{t-1} + phi * de_{t-1} + u_t  (t = 2..n-1)
    de = np.diff(e)
    y_adf = de[1:]
    x1 = e[1:-1]
    x2 = de[:-1]
    m = len(y_adf)
    if m < 10:
        return alpha, beta, 0.0, 0.0, sd

    s11 = float(np.dot(x1, x1))
    s12 = float(np.dot(x1, x2))
    s22 = float(np.dot(x2, x2))
    det = s11 * s22 - s12 * s12
    if det <= 1e-24:
        return alpha, beta, 0.0, 0.0, sd

    r1 = float(np.dot(x1, y_adf))
    r2 = float(np.dot(x2, y_adf))
    gamma = (s22 * r1 - s12 * r2) / det
    phi = (-s12 * r1 + s11 * r2) / det

    u = y_adf - (gamma * x1 + phi * x2)
    sigma2 = float(np.dot(u, u)) / max(1, m - 2)
    var_gamma = sigma2 * (s22 / det)
    if var_gamma <= 1e-24:
        return alpha, beta, 0.0, 0.0, sd

    t_stat = gamma / math.sqrt(var_gamma)
    return alpha, beta, float(t_stat), 0.0, sd


class R04FXCointegrationPairsStrategy(Strategy):
    """R04: Rolling Engle-Granger cointegration FX pairs with z-score entry/exit & time stop."""

    name = "R04_FX_COINT_PAIRS"

    def __init__(
        self,
        pairs: list[tuple[str, str]],
        coint_window: int = 250,
        z_entry: float = 2.0,
        z_exit: float = 0.25,
        adf_crit: float = -3.34,
        max_hold_bars: int = 30,
        stop_atr_mult: float = 2.0,
        recalc_every: int = 1,
    ) -> None:
        self.pairs = [(a.upper(), b.upper()) for a, b in pairs]
        self.coint_window = int(coint_window)
        self.z_entry = float(z_entry)
        self.z_exit = float(z_exit)
        self.adf_crit = float(adf_crit)
        self.max_hold_bars = int(max_hold_bars)
        self.stop_atr_mult = float(stop_atr_mult)
        self.recalc_every = max(1, int(recalc_every))

        # Causal state updated strictly from bars <= ts
        self._bar_idx: int = 0
        self._cached_eg: dict[tuple[str, str], tuple[float, float, float, float]] = {}
        # Active pair tracking: (A, B) -> {dir, bars_held, beta, entry_pA, entry_pB, entry_ts}
        self._active: dict[tuple[str, str], dict[str, Any]] = {}
        self.entry_log: list[dict[str, Any]] = []

    def params(self) -> dict[str, Any]:
        return {
            "coint_window": self.coint_window,
            "z_entry": self.z_entry,
            "z_exit": self.z_exit,
            "adf_crit": self.adf_crit,
            "max_hold_bars": self.max_hold_bars,
            "stop_atr_mult": self.stop_atr_mult,
            "recalc_every": self.recalc_every,
            "n_pairs": len(self.pairs),
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        self._bar_idx += 1
        signals: list[Signal] = []
        used_symbols: set[str] = set()

        # First mark symbols currently in active pairs so two pairs don't collide on same leg
        for a, b in self._active:
            used_symbols.add(a)
            used_symbols.add(b)

        for pair in self.pairs:
            sym_a, sym_b = pair
            if sym_a not in history or sym_b not in history:
                continue
            va = history[sym_a]
            vb = history[sym_b]
            na, nb = len(va), len(vb)
            if na < self.coint_window or nb < self.coint_window:
                continue

            # Update cointegration estimate periodically (strictly causal)
            if pair not in self._cached_eg or (self._bar_idx % self.recalc_every == 0):
                la = np.log(va.close[-self.coint_window :])
                lb = np.log(vb.close[-self.coint_window :])
                alpha, beta, adf_t, _, sd = engle_granger_adf1(la, lb)
                self._cached_eg[pair] = (alpha, beta, adf_t, sd)

            alpha, beta, adf_t, sd = self._cached_eg[pair]
            if sd <= 1e-12 or abs(beta) < 0.1 or abs(beta) > 5.0:
                continue

            cur_a = float(va.close[-1])
            cur_b = float(vb.close[-1])
            spread_now = math.log(cur_a) - (alpha + beta * math.log(cur_b))
            z = spread_now / sd

            if pair in self._active:
                st = self._active[pair]
                st["bars_held"] += 1
                spread_dir = st["dir"]
                # Exit if reverted to z_exit or hit time stop
                reverted = (spread_dir == 1 and z >= -self.z_exit) or (
                    spread_dir == -1 and z <= self.z_exit
                )
                timed_out = st["bars_held"] >= self.max_hold_bars
                if reverted or timed_out:
                    reason = "z_exit" if reverted else "time_stop"
                    signals.append(
                        Signal(
                            symbol=sym_a,
                            direction=0,
                            tag=f"r04_exit_{reason}_{sym_a}_{sym_b}",
                        )
                    )
                    signals.append(
                        Signal(
                            symbol=sym_b,
                            direction=0,
                            tag=f"r04_exit_{reason}_{sym_a}_{sym_b}",
                        )
                    )
                    del self._active[pair]
                    used_symbols.discard(sym_a)
                    used_symbols.discard(sym_b)
            else:
                # Only enter if cointegrated AND neither leg is already occupied by another active pair
                if sym_a in used_symbols or sym_b in used_symbols:
                    continue
                if len(self._active) >= 2:  # Max 2 pairs = 4 slots
                    continue
                if adf_t > self.adf_crit:
                    continue

                if abs(z) >= self.z_entry:
                    spread_dir = (
                        -1 if z >= self.z_entry else 1
                    )  # -1: short spread (short A, long beta*B)
                    dir_a = spread_dir
                    # If beta > 0, leg B opposes A; if beta < 0 (inverse pair), leg B has same sign as A
                    dir_b = (-spread_dir) if beta > 0 else spread_dir

                    atr_a = compute_atr(va.high, va.low, va.close, 14)
                    atr_b = compute_atr(vb.high, vb.low, vb.close, 14)
                    if atr_a <= 0 or atr_b <= 0:
                        continue

                    stop_a = atr_a * self.stop_atr_mult
                    stop_b = atr_b * self.stop_atr_mult

                    # Each leg gets 0.5 strength (0.5% risk/leg => 1.0% per pair, 2 pairs <= 2.0% cap)
                    tag_id = f"r04_{sym_a}_{sym_b}_{self._bar_idx}"
                    signals.append(
                        Signal(
                            symbol=sym_a,
                            direction=dir_a,
                            strength=0.5,
                            stop_distance=stop_a,
                            target_distance=None,
                            tag=f"{tag_id}_A",
                        )
                    )
                    signals.append(
                        Signal(
                            symbol=sym_b,
                            direction=dir_b,
                            strength=0.5,
                            stop_distance=stop_b,
                            target_distance=None,
                            tag=f"{tag_id}_B",
                        )
                    )
                    self._active[pair] = {
                        "dir": spread_dir,
                        "bars_held": 0,
                        "beta": beta,
                        "tag_id": tag_id,
                    }
                    used_symbols.add(sym_a)
                    used_symbols.add(sym_b)
                    self.entry_log.append(
                        {
                            "ts": ts.isoformat(),
                            "pair": f"{sym_a}/{sym_b}",
                            "tag_id": tag_id,
                            "beta": beta,
                            "adf_t": adf_t,
                            "z": z,
                            "price_a": cur_a,
                            "price_b": cur_b,
                        }
                    )

        return signals


class R09BollingerFXReversionStrategy(Strategy):
    """R09: Bollinger / z-score single-pair FX reversion with strict 1:2.5 net R:R geometries."""

    name = "R09_BB_FX_REVERSION"

    def __init__(
        self,
        bb_window: int = 20,
        z_entry: float = 2.0,
        geom: str = "atr_stop",  # "mean_target" | "ext_1p5" | "atr_stop" | "unconstrained_z0"
        min_net_rr: float = 2.55,
        slip_spread_frac: float = 0.15,
    ) -> None:
        if geom not in ("mean_target", "ext_1p5", "atr_stop", "unconstrained_z0"):
            raise ValueError(f"Unknown geom: {geom}")
        self.bb_window = int(bb_window)
        self.z_entry = float(z_entry)
        self.geom = geom
        self.min_net_rr = float(min_net_rr)
        self.slip_spread_frac = float(slip_spread_frac)
        self.infeasible_rr_count: int = 0
        self._last_dir: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "bb_window": self.bb_window,
            "z_entry": self.z_entry,
            "geom": self.geom,
            "min_net_rr": self.min_net_rr,
        }

    def _causal_rt_cost_px(self, sym: str, view: BarHistoryView) -> float:
        sp = float(view.spread[-1]) if len(view.spread) > 0 else float("nan")
        if not math.isfinite(sp) or sp < 0.0:
            sp = float(_DEFAULT_SPREADS.get(sym, 0.0002))
        return sp * (1.0 + 2.0 * self.slip_spread_frac)

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        min_len = max(self.bb_window + 1, 16)

        for sym, view in history.items():
            if len(view) < min_len:
                continue
            closes = view.close
            win = closes[-self.bb_window :]
            ma = float(np.mean(win))
            sd = float(np.std(win, ddof=1))
            if sd <= 1e-12:
                continue
            c = float(closes[-1])
            z = (c - ma) / sd

            # For diagnostic unconstrained_z0 ablation: exit at z=0
            if self.geom == "unconstrained_z0":
                prev = self._last_dir.get(sym, 0)
                if prev == 1 and z >= 0.0:
                    signals.append(Signal(symbol=sym, direction=0, tag="r09_z0_exit"))
                    self._last_dir[sym] = 0
                    continue
                if prev == -1 and z <= 0.0:
                    signals.append(Signal(symbol=sym, direction=0, tag="r09_z0_exit"))
                    self._last_dir[sym] = 0
                    continue

            direction = 0
            if z <= -self.z_entry:
                direction = 1
            elif z >= self.z_entry:
                direction = -1
            else:
                continue

            atr14 = compute_atr(view.high, view.low, closes, 14)
            if atr14 <= 0.0:
                continue

            rt_cost = self._causal_rt_cost_px(sym, view)
            dist_to_mean = abs(c - ma)

            if self.geom == "unconstrained_z0":
                self._last_dir[sym] = direction
                signals.append(
                    Signal(
                        symbol=sym,
                        direction=direction,
                        strength=1.0,
                        stop_distance=1.5 * atr14,
                        target_distance=None,
                        tag="r09_unconstrained_z0",
                    )
                )
                continue

            if self.geom == "mean_target":
                target = dist_to_mean
                stop = (target - rt_cost) / self.min_net_rr - rt_cost
                if stop <= max(2.0 * rt_cost, 1e-9):
                    self.infeasible_rr_count += 1
                    continue
            elif self.geom == "ext_1p5":
                target = 1.5 * dist_to_mean
                stop = (target - rt_cost) / self.min_net_rr - rt_cost
                if stop <= max(2.0 * rt_cost, 1e-9):
                    self.infeasible_rr_count += 1
                    continue
            else:  # "atr_stop"
                stop = 1.0 * atr14
                target = self.min_net_rr * (stop + rt_cost) + rt_cost

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=1.0,
                    stop_distance=stop,
                    target_distance=target,
                    tag=f"r09_{self.geom}",
                )
            )
        return signals


class S01S02RoundNumberFilterStrategy(Strategy):
    """S01/S02 (Osler 2000) Round-Number Support/Resistance FILTER ONLY wrapper."""

    name = "S01S02_ROUND_NUM_FILTER"

    def __init__(
        self,
        base_strategy: Strategy,
        level_type: str = "00_50",  # "00_50" | "00_only"
        tol_atr_frac: float = 0.25,
        mode: str = "reversion_sr",  # "reversion_sr" | "breakout_beyond"
    ) -> None:
        if level_type not in ("00_50", "00_only"):
            raise ValueError(f"Unknown level_type: {level_type}")
        if mode not in ("reversion_sr", "breakout_beyond"):
            raise ValueError(f"Unknown mode: {mode}")
        self.base_strategy = base_strategy
        self.level_type = level_type
        self.tol_atr_frac = float(tol_atr_frac)
        self.mode = mode
        self.name = f"S01S02_FILTER_{base_strategy.name}"
        self.entries_seen: int = 0
        self.entries_passed: int = 0

    def params(self) -> dict[str, Any]:
        p = dict(self.base_strategy.params())
        p.update(
            {
                "s01_level_type": self.level_type,
                "s01_tol_atr_frac": self.tol_atr_frac,
                "s01_mode": self.mode,
            }
        )
        return p

    def _round_step(self, sym: str) -> float:
        is_jpy = sym.upper().endswith("JPY")
        if self.level_type == "00_50":
            return 0.50 if is_jpy else 0.0050
        return 1.00 if is_jpy else 0.0100

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        raw_signals = self.base_strategy.generate_signals(ts, history)
        out: list[Signal] = []

        for sig in raw_signals:
            if sig.direction == 0:
                out.append(sig)
                continue

            self.entries_seen += 1
            view = history.get(sig.symbol)
            if view is None or len(view) < 16:
                continue

            atr14 = compute_atr(view.high, view.low, view.close, 14)
            if atr14 <= 0.0:
                continue

            c = float(view.close[-1])
            step = self._round_step(sig.symbol)
            lvl_below = math.floor(c / step) * step
            lvl_above = math.ceil(c / step) * step
            dist_below = c - lvl_below
            dist_above = lvl_above - c
            tol = self.tol_atr_frac * atr14

            passed = False
            if self.mode == "reversion_sr":
                # Osler (2000): support clusters near round numbers below price (for LONG),
                # resistance clusters near round numbers above price (for SHORT).
                if sig.direction == 1:
                    passed = (dist_below <= tol) or (dist_above <= 0.5 * tol)
                else:
                    passed = (dist_above <= tol) or (dist_below <= 0.5 * tol)
            else:  # "breakout_beyond" (Osler stop-loss cascade just beyond round level)
                if sig.direction == 1:
                    passed = 0.0 < dist_below <= tol
                else:
                    passed = 0.0 < dist_above <= tol

            if passed:
                self.entries_passed += 1
                out.append(sig)

        return out
