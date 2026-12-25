"""Base strategies and Q07/Q01/Q02 regime-filtered strategy wrappers for Gate 3 Specialist D."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from apexbt import BarHistoryView, Signal, Strategy, T01TSMOMStrategy
from regime_models import (
    CausalGaussianHMM,
    CausalJumpModel,
    compute_rv_percentile,
    compute_wilder_adx,
    extract_hmm_features,
    extract_jump_features,
)


class BollingerReversionStrategy(Strategy):
    """Minimal causal Bollinger z-score mean reversion base strategy for FX."""

    name = "BB_REV"

    def __init__(
        self,
        window: int = 20,
        entry_z: float = 2.0,
        exit_z: float = 0.5,
        stop_atr_mult: float = 1.0,
    ) -> None:
        self.window = window
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.stop_atr_mult = stop_atr_mult
        self._in_pos: dict[str, int] = {}

    def params(self) -> dict[str, Any]:
        return {
            "window": self.window,
            "entry_z": self.entry_z,
            "exit_z": self.exit_z,
            "stop_atr_mult": self.stop_atr_mult,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        signals: list[Signal] = []
        for sym, view in history.items():
            n = len(view)
            if n < max(self.window + 1, 15):
                continue
            closes = view.close
            win = closes[-self.window :]
            mean = float(np.mean(win))
            std = float(np.std(win))
            if std <= 1e-12:
                continue
            z = (float(closes[-1]) - mean) / std
            cur = self._in_pos.get(sym, 0)

            direction: int | None = None
            if cur == 0:
                if z < -self.entry_z:
                    direction = 1
                elif z > self.entry_z:
                    direction = -1
            else:
                if abs(z) < self.exit_z:
                    direction = 0
                elif cur == 1 and z > self.entry_z:
                    direction = -1
                elif cur == -1 and z < -self.entry_z:
                    direction = 1

            if direction is None:
                continue

            self._in_pos[sym] = direction
            stop_dist: float | None = None
            if direction != 0 and self.stop_atr_mult is not None:
                h = view.high[-15:]
                lo = view.low[-15:]
                c = view.close[-15:]
                tr = np.maximum(
                    h[1:] - lo[1:],
                    np.maximum(np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])),
                )
                atr14 = float(np.mean(tr))
                if atr14 > 0.0:
                    stop_dist = atr14 * self.stop_atr_mult

            signals.append(
                Signal(
                    symbol=sym,
                    direction=direction,
                    strength=1.0,
                    stop_distance=stop_dist,
                    target_distance=None,
                    tag=f"bb_z{z:.2f}",
                )
            )
        return signals


class WarmupGatedStrategy(Strategy):
    """Wraps a strategy to suppress trading signals before trade_start_ts while warming up state."""

    def __init__(self, inner: Strategy, trade_start_ts: datetime | None = None) -> None:
        self.inner = inner
        self.trade_start_ts = trade_start_ts
        self.name = inner.name

    def params(self) -> dict[str, Any]:
        return self.inner.params()

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        if self.trade_start_ts is not None and ts < self.trade_start_ts:
            if self.inner.name != "BENCH_BUY_AND_HOLD":
                self.inner.generate_signals(ts, history)
            return []
        return self.inner.generate_signals(ts, history)


class _BaseRegimeOverlay(Strategy):
    """Shared regime-filter overlay mechanics: tracks regime switches and active-bar exposure."""

    def __init__(
        self,
        base_strategy: Strategy,
        trade_start_ts: datetime | None = None,
    ) -> None:
        self.base_strategy = base_strategy
        self.trade_start_ts = trade_start_ts
        self._last_regime_allow: dict[str, bool] = {}
        self.regime_switches: int = 0
        self.active_obs: int = 0
        self.total_obs: int = 0

    def _is_regime_allowed(self, sym: str, view: BarHistoryView) -> bool:
        raise NotImplementedError

    def regime_stats(self) -> dict[str, float]:
        sw_per_100 = (
            (100.0 * self.regime_switches / self.total_obs)
            if self.total_obs > 0
            else 0.0
        )
        active_frac = (self.active_obs / self.total_obs) if self.total_obs > 0 else 0.0
        return {
            "regime_switches": float(self.regime_switches),
            "regime_obs": float(self.total_obs),
            "switches_per_100_bars": sw_per_100,
            "regime_active_frac": active_frac,
        }

    def generate_signals(
        self,
        ts: datetime,
        history: dict[str, BarHistoryView],
    ) -> list[Signal]:
        # Always advance base strategy and regime states causally (including during warmup)
        base_signals = self.base_strategy.generate_signals(ts, history)
        base_by_sym = {s.symbol: s for s in base_signals}

        in_trade_window = self.trade_start_ts is None or ts >= self.trade_start_ts
        out: list[Signal] = []

        for sym, view in history.items():
            allowed = self._is_regime_allowed(sym, view)
            prev = self._last_regime_allow.get(sym)
            if in_trade_window:
                self.total_obs += 1
                if allowed:
                    self.active_obs += 1
                if prev is not None and prev != allowed:
                    self.regime_switches += 1
            self._last_regime_allow[sym] = allowed

            if not in_trade_window:
                continue

            if allowed:
                if sym in base_by_sym:
                    out.append(base_by_sym[sym])
            else:
                # Regime unfavourable: flatten on transition to blocked or if base emitted a signal
                if prev is True or sym in base_by_sym:
                    out.append(
                        Signal(
                            symbol=sym,
                            direction=0,
                            strength=0.0,
                            tag=f"{self.name}_blocked",
                        )
                    )
        return out


class Q07RegimeFilteredStrategy(_BaseRegimeOverlay):
    """Q07: Simple causal ADX(14) + realized-volatility percentile regime filter."""

    name = "Q07_SIMPLE_REGIME"

    def __init__(
        self,
        base_strategy: Strategy,
        mode: str = "trend",  # "trend" | "reversion"
        adx_thresh: float = 20.0,
        vol_cap: float = 0.85,
        adx_period: int = 14,
        rv_window: int = 20,
        pct_window: int = 252,
        trade_start_ts: datetime | None = None,
    ) -> None:
        super().__init__(base_strategy=base_strategy, trade_start_ts=trade_start_ts)
        self.mode = mode
        self.adx_thresh = adx_thresh
        self.vol_cap = vol_cap
        self.adx_period = adx_period
        self.rv_window = rv_window
        self.pct_window = pct_window
        # Per-symbol incremental cache keyed by (sym, id(underlying_close_array))
        self._cache: dict[str, tuple[int, np.ndarray, np.ndarray]] = {}

    def params(self) -> dict[str, Any]:
        return {
            "filter": "Q07",
            "mode": self.mode,
            "adx_thresh": self.adx_thresh,
            "vol_cap": self.vol_cap,
            "base": self.base_strategy.name,
        }

    def _get_indicators_at_t(
        self, sym: str, view: BarHistoryView
    ) -> tuple[float, float]:
        n = len(view)
        if n < max(2 * self.adx_period + 2, self.rv_window + 45):
            return math.nan, math.nan
        # Causal array cache: compute_wilder_adx[i] and compute_rv_percentile[i] depend ONLY on [0..i].
        arr_id = id(view._close)
        cached = self._cache.get(sym)
        if cached is None or cached[0] != arr_id:
            adx_full = compute_wilder_adx(
                view._high, view._low, view._close, period=self.adx_period
            )
            rv_pct_full = compute_rv_percentile(
                view._close, rv_window=self.rv_window, pct_window=self.pct_window
            )
            self._cache[sym] = (arr_id, adx_full, rv_pct_full)
            cached = self._cache[sym]
        return float(cached[1][n - 1]), float(cached[2][n - 1])

    def _is_regime_allowed(self, sym: str, view: BarHistoryView) -> bool:
        adx_val, rv_pct = self._get_indicators_at_t(sym, view)
        if not (math.isfinite(adx_val) and math.isfinite(rv_pct)):
            return False
        if self.mode == "trend":
            return (adx_val >= self.adx_thresh) and (rv_pct <= self.vol_cap)
        # reversion
        return (adx_val <= self.adx_thresh) and (rv_pct <= self.vol_cap)


class Q01HMMFilteredStrategy(_BaseRegimeOverlay):
    """Q01: Strictly causal forward-filtered Gaussian HMM regime overlay (fitted on IS only)."""

    name = "Q01_HMM_REGIME"

    def __init__(
        self,
        base_strategy: Strategy,
        fitted_models: dict[str, CausalGaussianHMM],
        rule: str = "avoid_high_vol",
        prob_thresh: float = 0.50,
        rv_window: int = 10,
        trade_start_ts: datetime | None = None,
    ) -> None:
        super().__init__(base_strategy=base_strategy, trade_start_ts=trade_start_ts)
        self.fitted_models = fitted_models
        self.rule = rule
        self.prob_thresh = prob_thresh
        self.rv_window = rv_window
        self._log_probs: dict[str, np.ndarray | None] = {}

    def params(self) -> dict[str, Any]:
        any_m = next(iter(self.fitted_models.values()), None)
        return {
            "filter": "Q01",
            "n_states": any_m.n_states if any_m is not None else 0,
            "rule": self.rule,
            "prob_thresh": self.prob_thresh,
            "base": self.base_strategy.name,
        }

    def _is_regime_allowed(self, sym: str, view: BarHistoryView) -> bool:
        model = self.fitted_models.get(sym)
        if model is None:
            return False
        n = len(view)
        if n <= self.rv_window + 1:
            return False
        # Strictly causal feature at bar t using only view.close[n-rv_window-1 : n]
        c_tail = view.close[n - self.rv_window - 1 : n]
        rets = np.log(np.maximum(c_tail[1:], 1e-12) / np.maximum(c_tail[:-1], 1e-12))
        ret_t = float(rets[-1])
        rv_t = float(np.std(rets))
        raw_x_t = np.array([ret_t, math.log(max(rv_t, 1e-8))], dtype=np.float64)

        prev_lp = self._log_probs.get(sym)
        new_lp = model.step_filter(raw_x_t, prev_lp)
        self._log_probs[sym] = new_lp
        probs = np.exp(new_lp)

        if self.rule in ("avoid_high_vol", "calm_only"):
            return float(probs[0]) >= self.prob_thresh
        if self.rule == "allow_high_vol":
            return float(probs[-1]) >= self.prob_thresh
        if self.rule == "avoid_extreme_vol":
            # K=3: allow states 0 or 1
            return float(np.sum(probs[:-1])) >= self.prob_thresh
        raise ValueError(f"Unknown HMM rule: {self.rule}")


class Q02JumpFilteredStrategy(_BaseRegimeOverlay):
    """Q02: Strictly causal online DP Statistical Jump Model overlay (fitted on IS only)."""

    name = "Q02_JUMP_REGIME"

    def __init__(
        self,
        base_strategy: Strategy,
        fitted_models: dict[str, CausalJumpModel],
        rule: str = "avoid_high_vol",
        rv_window: int = 10,
        er_window: int = 20,
        trade_start_ts: datetime | None = None,
    ) -> None:
        super().__init__(base_strategy=base_strategy, trade_start_ts=trade_start_ts)
        self.fitted_models = fitted_models
        self.rule = rule
        self.rv_window = rv_window
        self.er_window = er_window
        self._dp_costs: dict[str, np.ndarray | None] = {}

    def params(self) -> dict[str, Any]:
        any_m = next(iter(self.fitted_models.values()), None)
        return {
            "filter": "Q02",
            "n_states": any_m.n_states if any_m is not None else 0,
            "jump_penalty": any_m.jump_penalty if any_m is not None else 0.0,
            "rule": self.rule,
            "base": self.base_strategy.name,
        }

    def _is_regime_allowed(self, sym: str, view: BarHistoryView) -> bool:
        model = self.fitted_models.get(sym)
        if model is None:
            return False
        n = len(view)
        need = max(self.rv_window, self.er_window) + 1
        if n <= need:
            return False

        c_rv = view.close[n - self.rv_window - 1 : n]
        rets = np.log(np.maximum(c_rv[1:], 1e-12) / np.maximum(c_rv[:-1], 1e-12))
        ret_t = float(rets[-1])
        abs_ret_t = abs(ret_t)
        log_rv_t = math.log(max(float(np.std(rets)), 1e-8))

        c_er = view.close[n - self.er_window - 1 : n]
        path = float(np.sum(np.abs(np.diff(c_er))))
        er_t = abs(float(c_er[-1] - c_er[0])) / path if path > 1e-12 else 0.0

        raw_x_t = np.array([ret_t, abs_ret_t, log_rv_t, er_t], dtype=np.float64)
        prev_c = self._dp_costs.get(sym)
        state_t, new_c = model.step_online(raw_x_t, prev_c)
        self._dp_costs[sym] = new_c

        if self.rule in ("avoid_high_vol", "calm_only"):
            return state_t == 0
        if self.rule == "allow_high_vol":
            return state_t == (model.n_states - 1)
        if self.rule == "avoid_extreme_vol":
            return state_t < (model.n_states - 1)
        raise ValueError(f"Unknown JumpModel rule: {self.rule}")


def fit_hmm_models_on_is(
    is_data: dict[str, pd.DataFrame],
    n_states: int,
    rv_window: int = 10,
    seed: int = 42,
) -> dict[str, CausalGaussianHMM]:
    """Fit one CausalGaussianHMM per symbol strictly on in-sample data."""
    models: dict[str, CausalGaussianHMM] = {}
    for sym, df in is_data.items():
        feats = extract_hmm_features(
            df["close"].to_numpy(dtype=np.float64), rv_window=rv_window
        )
        models[sym] = CausalGaussianHMM.fit(feats, n_states=n_states, seed=seed)
    return models


def fit_jump_models_on_is(
    is_data: dict[str, pd.DataFrame],
    n_states: int,
    jump_penalty: float,
    rv_window: int = 10,
    er_window: int = 20,
    seed: int = 42,
) -> dict[str, CausalJumpModel]:
    """Fit one CausalJumpModel per symbol strictly on in-sample data."""
    models: dict[str, CausalJumpModel] = {}
    for sym, df in is_data.items():
        feats = extract_jump_features(
            df["close"].to_numpy(dtype=np.float64),
            rv_window=rv_window,
            er_window=er_window,
        )
        models[sym] = CausalJumpModel.fit(
            feats, n_states=n_states, jump_penalty=jump_penalty, seed=seed
        )
    return models


def make_base_strategy(base_name: str, timeframe: str) -> Strategy:
    """Create canonical fixed base strategy for a given timeframe."""
    if base_name == "T01":
        if timeframe == "D1":
            return T01TSMOMStrategy(
                lookback_bars=60, rebalance_every_bars=5, stop_atr_mult=1.0
            )
        if timeframe == "H4":
            return T01TSMOMStrategy(
                lookback_bars=120, rebalance_every_bars=6, stop_atr_mult=1.0
            )
        if timeframe == "H1":
            return T01TSMOMStrategy(
                lookback_bars=120, rebalance_every_bars=4, stop_atr_mult=1.0
            )
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    if base_name == "BB_REV":
        return BollingerReversionStrategy(
            window=20, entry_z=2.0, exit_z=0.5, stop_atr_mult=1.0
        )
    raise ValueError(f"Unknown base strategy: {base_name}")
