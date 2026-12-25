"""Statistical validation: walk-forward, holdout lock, Monte Carlo, DSR, White RC, Hansen SPA,
CSCV probability of backtest overfitting, and purged/embargoed cross-validation.
"""

from __future__ import annotations

import itertools
import json
import math
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm

from apexbt.broker import BrokerProfile
from apexbt.config import BacktestConfig, ValidationConfig
from apexbt.engine import BacktestEngine
from apexbt.metrics import compute_metrics
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import BacktestResult, Signal, Trade

EULER_MASCHERONI = 0.5772156649015329


@dataclass(frozen=True, slots=True)
class TrialRecord:
    """Single configuration trial recorded for multiple-testing control (DSR)."""

    timestamp_utc: str
    run_id: str
    strategy_name: str
    profile_id: str
    split: str
    params: dict[str, Any]
    sharpe_annual: float
    sharpe_per_bar: float
    n_obs: int
    skewness: float
    excess_kurtosis: float
    total_return: float
    max_drawdown: float
    trade_count: int


class TrialsLedger:
    """Append-only ledger of all tested configurations feeding Deflated Sharpe Ratio."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.records: list[TrialRecord] = []
        if self.path is not None and self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.records.append(TrialRecord(**json.loads(line)))

    def record(
        self, result: BacktestResult, split: str, bars_per_year: float = 252.0
    ) -> TrialRecord:
        m = result.metrics
        sr_ann = float(m.get("sharpe", 0.0))
        sr_bar = sr_ann / math.sqrt(bars_per_year) if bars_per_year > 0 else 0.0
        rec = TrialRecord(
            timestamp_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            run_id=result.run_id,
            strategy_name=result.strategy_name,
            profile_id=result.profile_id,
            split=split,
            params=dict(result.params),
            sharpe_annual=sr_ann,
            sharpe_per_bar=sr_bar,
            n_obs=int(m.get("n_bars", 0)),
            skewness=float(m.get("skewness", 0.0)),
            excess_kurtosis=float(m.get("excess_kurtosis", 0.0)),
            total_return=float(m.get("total_return", 0.0)),
            max_drawdown=float(m.get("max_drawdown", 0.0)),
            trade_count=int(m.get("trade_count", 0)),
        )
        self.records.append(rec)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(rec)) + "\n")
        return rec

    def count(self, strategy_name: str | None = None, split: str | None = None) -> int:
        return len(self.filtered(strategy_name=strategy_name, split=split))

    def filtered(
        self, strategy_name: str | None = None, split: str | None = None
    ) -> list[TrialRecord]:
        out = self.records
        if strategy_name is not None:
            out = [r for r in out if r.strategy_name == strategy_name]
        if split is not None:
            out = [r for r in out if r.split == split]
        return out

    def sharpe_variance_per_bar(
        self, strategy_name: str | None = None, split: str | None = None
    ) -> float | None:
        recs = self.filtered(strategy_name=strategy_name, split=split)
        if len(recs) < 2:
            return None
        srs = np.array([r.sharpe_per_bar for r in recs], dtype=np.float64)
        return float(np.var(srs, ddof=1))


@dataclass(frozen=True, slots=True)
class DSRResult:
    dsr: float
    expected_max_sr: float
    observed_sr: float
    n_trials: int
    n_obs: int


def expected_max_sharpe(n_trials: int, sr_var: float) -> float:
    """Expected maximum Sharpe ratio under null across n_trials (Bailey & Lopez de Prado 2014)."""
    if n_trials <= 1 or sr_var <= 0.0:
        return 0.0
    z1 = float(norm.ppf(1.0 - 1.0 / n_trials))
    z2 = float(norm.ppf(1.0 - 1.0 / (n_trials * math.e)))
    return math.sqrt(sr_var) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)


def deflated_sharpe_ratio(
    observed_sr: float,
    n_trials: int,
    n_obs: int,
    skew: float = 0.0,
    excess_kurtosis: float = 0.0,
    sr_var: float | None = None,
    annualized: bool = False,
    bars_per_year: float = 252.0,
) -> DSRResult:
    """Compute Deflated Sharpe Ratio (Bailey & Lopez de Prado 2014, JPM)."""
    if n_obs < 3:
        return DSRResult(0.0, 0.0, observed_sr, max(1, n_trials), n_obs)

    sr = observed_sr / math.sqrt(bars_per_year) if annualized else observed_sr
    if sr_var is None:
        eff_var = 1.0 / max(1, n_obs - 1)
    else:
        eff_var = (sr_var / bars_per_year) if annualized else sr_var

    sr_star = expected_max_sharpe(max(1, n_trials), eff_var)
    raw_kurt = 3.0 + excess_kurtosis
    denom_inner = 1.0 - skew * sr + ((raw_kurt - 1.0) / 4.0) * (sr**2)
    if denom_inner <= 1e-12:
        denom_inner = 1e-12
    z = (sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(denom_inner)
    dsr = float(norm.cdf(z))
    return DSRResult(
        dsr=dsr,
        expected_max_sr=sr_star * math.sqrt(bars_per_year) if annualized else sr_star,
        observed_sr=observed_sr,
        n_trials=max(1, n_trials),
        n_obs=n_obs,
    )


def stationary_bootstrap_indices(
    n: int,
    avg_block_len: float,
    n_boot: int,
    seed: int = 42,
) -> np.ndarray:
    """Politis & Romano (1994) stationary bootstrap index matrix of shape (n_boot, n)."""
    if n <= 0:
        return np.empty((n_boot, 0), dtype=np.int64)
    rng = np.random.default_rng(seed)
    p_new = 1.0 / max(1.0, float(avg_block_len))
    out = np.empty((n_boot, n), dtype=np.int64)
    starts = rng.integers(0, n, size=(n_boot, n))
    u = rng.random(size=(n_boot, n))
    out[:, 0] = starts[:, 0]
    for t in range(1, n):
        new_block = u[:, t] < p_new
        out[:, t] = np.where(new_block, starts[:, t], (out[:, t - 1] + 1) % n)
    return out


@dataclass(frozen=True, slots=True)
class RealityCheckResult:
    p_value: float
    test_stat: float
    n_models: int
    n_obs: int
    n_boot: int


def whites_reality_check(
    strategy_returns: np.ndarray,
    benchmark_returns: np.ndarray,
    n_boot: int = 1000,
    avg_block_len: float = 10.0,
    seed: int = 42,
) -> RealityCheckResult:
    """White (2000) Reality Check via stationary bootstrap."""
    s = np.asarray(strategy_returns, dtype=np.float64)
    if s.ndim == 1:
        s = s[:, None]
    b = np.asarray(benchmark_returns, dtype=np.float64).reshape(-1, 1)
    n_obs, k = s.shape
    if len(b) != n_obs or n_obs < 5:
        raise ValueError("strategy_returns and benchmark_returns must match length >= 5")

    diff = s - b
    mean_diff = np.mean(diff, axis=0)
    v_bar = float(np.sqrt(n_obs) * np.max(mean_diff))

    idx = stationary_bootstrap_indices(n_obs, avg_block_len, n_boot, seed=seed)
    boot_means = np.mean(diff[idx], axis=1)
    centered = boot_means - mean_diff[None, :]
    v_boot = np.sqrt(n_obs) * np.max(centered, axis=1)
    p_val = float(np.mean(v_boot >= v_bar))
    return RealityCheckResult(
        p_value=p_val, test_stat=v_bar, n_models=k, n_obs=n_obs, n_boot=n_boot
    )


@dataclass(frozen=True, slots=True)
class SPAResult:
    p_lower: float
    p_consistent: float
    p_upper: float
    test_stat: float
    n_models: int
    n_obs: int
    n_boot: int


def hansens_spa_test(
    strategy_returns: np.ndarray,
    benchmark_returns: np.ndarray,
    n_boot: int = 1000,
    avg_block_len: float = 10.0,
    seed: int = 42,
) -> SPAResult:
    """Hansen (2005) Superior Predictive Ability test via stationary bootstrap."""
    s = np.asarray(strategy_returns, dtype=np.float64)
    if s.ndim == 1:
        s = s[:, None]
    b = np.asarray(benchmark_returns, dtype=np.float64).reshape(-1, 1)
    n_obs, k = s.shape
    if len(b) != n_obs or n_obs < 5:
        raise ValueError("strategy_returns and benchmark_returns must match length >= 5")

    diff = s - b
    mean_diff = np.mean(diff, axis=0)
    idx = stationary_bootstrap_indices(n_obs, avg_block_len, n_boot, seed=seed)
    boot_means = np.mean(diff[idx], axis=1)

    omega = np.std(np.sqrt(n_obs) * (boot_means - mean_diff[None, :]), axis=0, ddof=1)
    omega = np.where(omega > 1e-12, omega, 1e-12)

    t_spa = float(max(0.0, float(np.max(np.sqrt(n_obs) * mean_diff / omega))))

    g_u = mean_diff
    g_l = np.maximum(mean_diff, 0.0)
    thresh = -np.sqrt(2.0 * math.log(max(math.log(n_obs), 1.0001)))
    keep_mask = (np.sqrt(n_obs) * mean_diff / omega) >= thresh
    g_c = np.where(keep_mask, mean_diff, 0.0)

    def _pval(g: np.ndarray) -> float:
        z_boot = np.sqrt(n_obs) * (boot_means - g[None, :]) / omega[None, :]
        t_boot = np.maximum(0.0, np.max(z_boot, axis=1))
        return float(np.mean(t_boot >= t_spa))

    return SPAResult(
        p_lower=_pval(g_l),
        p_consistent=_pval(g_c),
        p_upper=_pval(g_u),
        test_stat=t_spa,
        n_models=k,
        n_obs=n_obs,
        n_boot=n_boot,
    )


@dataclass(frozen=True, slots=True)
class MonteCarloResult:
    iterations: int
    trade_count: int
    final_equity_p5: float
    final_equity_p50: float
    final_equity_p95: float
    max_dd_p5: float
    max_dd_p50: float
    max_dd_p95: float
    prob_loss: float


def monte_carlo_trade_resampling(
    trades: list[Trade],
    initial_equity: float = 500.0,
    n_iter: int = 1000,
    seed: int = 42,
) -> MonteCarloResult:
    """Monte Carlo trade-order permutation resampling."""
    n = len(trades)
    if n == 0:
        return MonteCarloResult(
            n_iter, 0, initial_equity, initial_equity, initial_equity, 0.0, 0.0, 0.0, 0.0
        )

    pnls = np.array([t.net_pnl_usd for t in trades], dtype=np.float64)
    rng = np.random.default_rng(seed)
    finals = np.empty(n_iter, dtype=np.float64)
    max_dds = np.empty(n_iter, dtype=np.float64)

    for i in range(n_iter):
        perm = rng.permutation(pnls)
        eq = initial_equity + np.cumsum(perm)
        eq_full = np.concatenate(([initial_equity], eq))
        peak = np.maximum.accumulate(eq_full)
        dd = np.where(peak > 0.0, (peak - eq_full) / peak, 0.0)
        finals[i] = eq[-1]
        max_dds[i] = float(np.max(dd))

    return MonteCarloResult(
        iterations=n_iter,
        trade_count=n,
        final_equity_p5=float(np.percentile(finals, 5)),
        final_equity_p50=float(np.percentile(finals, 50)),
        final_equity_p95=float(np.percentile(finals, 95)),
        max_dd_p5=float(np.percentile(max_dds, 5)),
        max_dd_p50=float(np.percentile(max_dds, 50)),
        max_dd_p95=float(np.percentile(max_dds, 95)),
        prob_loss=float(np.mean(finals < initial_equity)),
    )


@dataclass(frozen=True, slots=True)
class BootstrapCI:
    point_estimate: float
    ci_low: float
    ci_high: float
    alpha: float


def bootstrap_sharpe_ci(
    returns: np.ndarray,
    bars_per_year: float = 252.0,
    n_boot: int = 1000,
    avg_block_len: float = 10.0,
    alpha: float = 0.05,
    seed: int = 42,
) -> BootstrapCI:
    """Stationary bootstrap confidence interval for annualized Sharpe ratio."""
    r = np.asarray(returns, dtype=np.float64)
    if len(r) < 5:
        return BootstrapCI(0.0, 0.0, 0.0, alpha)

    sd = float(np.std(r, ddof=1))
    pt = float(np.mean(r) / sd * math.sqrt(bars_per_year)) if sd > 1e-12 else 0.0

    idx = stationary_bootstrap_indices(len(r), avg_block_len, n_boot, seed=seed)
    boot_r = r[idx]
    means = np.mean(boot_r, axis=1)
    stds = np.std(boot_r, axis=1, ddof=1)
    srs = np.where(stds > 1e-12, means / stds * math.sqrt(bars_per_year), 0.0)
    lo = float(np.percentile(srs, 100.0 * alpha / 2.0))
    hi = float(np.percentile(srs, 100.0 * (1.0 - alpha / 2.0)))
    return BootstrapCI(point_estimate=pt, ci_low=lo, ci_high=hi, alpha=alpha)


@dataclass(slots=True)
class WalkForwardFold:
    fold_idx: int
    is_start: str
    is_end: str
    oos_start: str
    oos_end: str
    selected_params: dict[str, Any]
    is_metric: float
    oos_result: BacktestResult


@dataclass(slots=True)
class WalkForwardReport:
    folds: list[WalkForwardFold]
    holdout_locked_from: str | None
    holdout_bars_excluded: int
    n_is_trials: int
    oos_sharpe_mean: float
    oos_return_compounded: float


def _slice_data_by_ts(
    data: dict[str, pd.DataFrame],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        sub = df[(df["ts"] >= start_ts) & (df["ts"] <= end_ts)].reset_index(drop=True)
        if len(sub) > 0:
            out[sym] = sub
    return out


def expand_param_grid(grid: dict[str, list[Any]]) -> list[dict[str, Any]]:
    """Expand {param: [values]} into a list of parameter dicts."""
    if not grid:
        return [{}]
    keys = list(grid.keys())
    return [
        dict(zip(keys, vals, strict=True)) for vals in itertools.product(*(grid[k] for k in keys))
    ]


class _WarmupGatedStrategy(Strategy):
    """Suppress order emission before ``active_from`` while letting the inner strategy warm up.

    The inner strategy still receives every warmup bar (``generate_signals`` is called), so
    stateful strategies (channel states, filters, counters) advance causally on pre-window
    history. Its signals are discarded until ``active_from``, so no order is placed and equity
    stays at the initial equity until the evaluated window starts.
    """

    def __init__(self, inner: Strategy, active_from: datetime) -> None:
        self.inner = inner
        self.name = inner.name
        self.active_from = active_from

    def params(self) -> dict[str, Any]:
        return self.inner.params()

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        signals = self.inner.generate_signals(ts, history)
        if ts < self.active_from:
            return []
        return signals


_LOOKBACK_KEYS = (
    "lookback_bars",
    "lookback",
    "min_history_bars",
    "max_lookback",
    "warmup_bars",
)


def declared_lookback_bars(strategy: Strategy) -> int | None:
    """Best-effort lookback declared by a strategy, or None if it declares none."""
    candidates: list[int] = []
    attr = getattr(strategy, "lookback_bars", None)
    if isinstance(attr, int) and not isinstance(attr, bool):
        candidates.append(attr)
    try:
        params = strategy.params()
    except Exception:  # pragma: no cover - defensive: a strategy with a broken params()
        params = {}
    for key in _LOOKBACK_KEYS:
        val = params.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            candidates.append(val)
    channels = params.get("channels")
    if isinstance(channels, list | tuple) and channels:
        ints = [int(c) for c in channels if isinstance(c, int) and not isinstance(c, bool)]
        if ints:
            candidates.append(max(ints))
    positive = [c for c in candidates if c > 0]
    return max(positive) if positive else None


def _window_with_warmup(
    data: dict[str, pd.DataFrame],
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    warmup_bars: int,
) -> dict[str, pd.DataFrame]:
    """Slice [start_ts, end_ts] and prepend up to ``warmup_bars`` bars strictly before start_ts."""
    out: dict[str, pd.DataFrame] = {}
    for sym, df in data.items():
        in_win = df[df["ts"] <= end_ts]
        active = in_win[in_win["ts"] >= start_ts]
        if len(active) == 0:
            continue
        pre = in_win[in_win["ts"] < start_ts]
        if warmup_bars > 0 and len(pre) > warmup_bars:
            pre = pre.iloc[-warmup_bars:]
        elif warmup_bars <= 0:
            pre = pre.iloc[0:0]
        out[sym] = pd.concat([pre, active], ignore_index=True)
    return out


def _run_window_with_warmup(
    engine: BacktestEngine,
    data: dict[str, pd.DataFrame],
    strategy: Strategy,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    warmup_bars: int,
    run_id: str,
) -> BacktestResult:
    """Run one walk-forward window with causal pre-window warmup; count only window bars."""
    if warmup_bars <= 0:
        return engine.run(_slice_data_by_ts(data, start_ts, end_ts), strategy, run_id=run_id)

    window_data = _window_with_warmup(data, start_ts, end_ts, warmup_bars)
    start_dt = pd.Timestamp(start_ts).to_pydatetime()
    gated = _WarmupGatedStrategy(strategy, start_dt)
    full = engine.run(window_data, gated, run_id=run_id)

    eq = [pt for pt in full.equity_curve if pt.ts >= start_dt]
    trades = [t for t in full.trades if t.entry_ts >= start_dt]
    skipped = [s for s in full.skipped if s.ts >= start_dt]
    metrics = compute_metrics(
        equity_curve=eq,
        trades=trades,
        skipped=skipped,
        initial_equity=engine.config.risk.initial_equity_usd,
        bars_per_year=engine.config.bars_per_year,
    )
    metadata = dict(full.metadata)
    metadata["warmup_bars"] = warmup_bars
    return replace(
        full,
        strategy_name=strategy.name,
        params=strategy.params(),
        trades=trades,
        skipped=skipped,
        equity_curve=eq,
        metrics=metrics,
        metadata=metadata,
    )


def run_walk_forward(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    val_config: ValidationConfig,
    strategy_builder: Callable[[dict[str, Any]], Strategy],
    param_grid: dict[str, list[Any]],
    ledger: TrialsLedger | None = None,
    warmup_bars: int | None = None,
) -> WalkForwardReport:
    """Rolling or anchored walk-forward with strict IS-only selection and locked holdout.

    Each in-sample and out-of-sample window is run with up to ``warmup_bars`` strictly earlier
    bars prepended, so strategies with a lookback can compute signals from the first bar of the
    window. No orders are emitted during warmup and trades, skips, equity and metrics count only
    bars inside the window. ``warmup_bars=None`` (default) uses the lookback declared by the
    strategy (``lookback_bars`` attribute or ``lookback_bars``/``lookback``/``min_history_bars``/
    ``channels`` in ``params()``), falling back to ``val_config.warmup_bars``. ``warmup_bars=0``
    restores the previous behaviour of evaluating windows without pre-window history.
    """
    all_ts = sorted(set().union(*(pd.DatetimeIndex(df["ts"]).tolist() for df in data.values())))
    holdout_excluded = 0
    if val_config.holdout_start_utc is not None:
        holdout_ts = pd.Timestamp(val_config.holdout_start_utc, tz="UTC")
        dev_ts = [t for t in all_ts if t < holdout_ts]
        holdout_excluded = len(all_ts) - len(dev_ts)
    else:
        dev_ts = all_ts

    param_combos = expand_param_grid(param_grid)
    if warmup_bars is None:
        declared = declared_lookback_bars(strategy_builder(param_combos[0]))
        warmup_bars = declared if declared is not None else val_config.warmup_bars
    if warmup_bars < 0:
        raise ValueError("warmup_bars must be >= 0")
    engine = BacktestEngine(profile=profile, config=bt_config)
    folds: list[WalkForwardFold] = []
    n_is_trials = 0

    n_dev = len(dev_ts)
    is_start_idx = 0
    is_end_idx = val_config.is_bars
    fold_idx = 0

    while is_end_idx + val_config.oos_bars <= n_dev:
        cur_is_start = 0 if val_config.wf_mode == "anchored" else is_start_idx
        is_t0 = dev_ts[cur_is_start]
        is_t1 = dev_ts[is_end_idx - 1]
        oos_t0 = dev_ts[is_end_idx]
        oos_t1 = dev_ts[is_end_idx + val_config.oos_bars - 1]

        best_params = param_combos[0]
        best_score = -float("inf")
        for p in param_combos:
            res = _run_window_with_warmup(
                engine,
                data,
                strategy_builder(p),
                is_t0,
                is_t1,
                warmup_bars,
                run_id=f"wf{fold_idx}_is_{n_is_trials}",
            )
            n_is_trials += 1
            if ledger is not None:
                ledger.record(res, split="in_sample", bars_per_year=bt_config.bars_per_year)
            score = float(res.metrics.get(val_config.selection_metric, -float("inf")))
            if math.isfinite(score) and score > best_score:
                best_score = score
                best_params = p

        oos_res = _run_window_with_warmup(
            engine,
            data,
            strategy_builder(best_params),
            oos_t0,
            oos_t1,
            warmup_bars,
            run_id=f"wf{fold_idx}_oos",
        )
        if ledger is not None:
            ledger.record(oos_res, split="oos", bars_per_year=bt_config.bars_per_year)

        folds.append(
            WalkForwardFold(
                fold_idx=fold_idx,
                is_start=is_t0.isoformat(),
                is_end=is_t1.isoformat(),
                oos_start=oos_t0.isoformat(),
                oos_end=oos_t1.isoformat(),
                selected_params=best_params,
                is_metric=best_score,
                oos_result=oos_res,
            )
        )
        fold_idx += 1
        is_start_idx += val_config.step_bars
        is_end_idx += val_config.step_bars

    if folds:
        oos_sharpes = [float(f.oos_result.metrics.get("sharpe", 0.0)) for f in folds]
        oos_sharpe_mean = float(np.mean(oos_sharpes))
        comp = 1.0
        for f in folds:
            comp *= 1.0 + float(f.oos_result.metrics.get("total_return", 0.0))
        oos_ret = comp - 1.0
    else:
        oos_sharpe_mean = 0.0
        oos_ret = 0.0

    return WalkForwardReport(
        folds=folds,
        holdout_locked_from=val_config.holdout_start_utc,
        holdout_bars_excluded=holdout_excluded,
        n_is_trials=n_is_trials,
        oos_sharpe_mean=oos_sharpe_mean,
        oos_return_compounded=oos_ret,
    )


def run_cost_sensitivity(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    strategy_factory: Callable[[], Strategy],
    multipliers: tuple[float, ...] = (1.0, 1.5, 2.0),
    ledger: TrialsLedger | None = None,
) -> dict[float, BacktestResult]:
    """Run strategy across spread stress multipliers (1x, 1.5x, 2x)."""
    results: dict[float, BacktestResult] = {}
    for mult in multipliers:
        stressed_costs = replace(bt_config.costs, spread_stress_mult=mult)
        cfg = replace(bt_config, costs=stressed_costs)
        engine = BacktestEngine(profile=profile, config=cfg)
        res = engine.run(data, strategy_factory(), run_id=f"cost_{mult}x")
        if ledger is not None:
            ledger.record(res, split="sensitivity", bars_per_year=cfg.bars_per_year)
        results[mult] = res
    return results


def run_parameter_sensitivity(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    strategy_builder: Callable[[dict[str, Any]], Strategy],
    param_grid: dict[str, list[Any]],
    ledger: TrialsLedger | None = None,
) -> list[BacktestResult]:
    """Evaluate a parameter sensitivity grid and log every trial."""
    engine = BacktestEngine(profile=profile, config=bt_config)
    results: list[BacktestResult] = []
    for idx, p in enumerate(expand_param_grid(param_grid)):
        res = engine.run(data, strategy_builder(p), run_id=f"grid_{idx}")
        if ledger is not None:
            ledger.record(res, split="sensitivity", bars_per_year=bt_config.bars_per_year)
        results.append(res)
    return results


# ---------------------------------------------------------------------------------------------
# CSCV Probability of Backtest Overfitting (Bailey, Borwein, Lopez de Prado & Zhu, 2014)
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PBOResult:
    """Result of combinatorially symmetric cross-validation (CSCV)."""

    pbo: float
    n_blocks: int
    n_configs: int
    n_splits: int
    logits: tuple[float, ...]
    oos_rank_pcts: tuple[float, ...]
    median_logit: float
    mean_oos_rank_pct: float
    prob_oos_loss: float | None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["logits"] = list(self.logits)
        d["oos_rank_pcts"] = list(self.oos_rank_pcts)
        return d


def _sharpe_columns(mat: np.ndarray) -> np.ndarray:
    sd = np.std(mat, axis=0, ddof=1)
    mean = np.mean(mat, axis=0)
    out = np.full(mat.shape[1], -99.0)
    ok = sd > 1e-12
    out[ok] = mean[ok] / sd[ok]
    return out


def cscv_pbo(
    returns: np.ndarray | pd.DataFrame,
    n_blocks: int = 12,
    metric: Callable[[np.ndarray], np.ndarray] | None = None,
) -> PBOResult:
    """Probability of backtest overfitting via CSCV.

    ``returns`` is a (T, N) matrix: T observations (rows, time-ordered) for N configurations
    (columns). The rows are split into ``n_blocks`` contiguous blocks of equal length (a
    trailing remainder is dropped, as in the Gate 3C study). For every combination of
    ``n_blocks / 2`` blocks used as in-sample (the complement is out-of-sample):

      1. pick the configuration with the best in-sample performance;
      2. find its relative rank among all configurations out-of-sample,
         omega = rank / (N + 1) with rank 1 = worst ... N = best (average ranks for ties);
      3. logit = ln(omega / (1 - omega)); the split is overfit when logit <= 0, i.e. the
         in-sample winner is at or below the out-of-sample median.

    PBO is the fraction of overfit splits. The default metric is the per-period Sharpe ratio
    (annualisation does not change ranks). ``metric`` may replace it; it receives a
    (rows, N) block and returns N scores where larger is better.
    """
    mat = np.asarray(returns, dtype=np.float64)
    if mat.ndim != 2:
        raise ValueError("returns must be a 2-D (T, N) matrix")
    t_obs, n_cfg = mat.shape
    if n_cfg < 2:
        raise ValueError("CSCV needs at least 2 configurations")
    if n_blocks < 2 or n_blocks % 2 != 0:
        raise ValueError(f"n_blocks must be even and >= 2, got {n_blocks}")
    block_len = t_obs // n_blocks
    if block_len < 2:
        raise ValueError("not enough observations for the requested number of blocks")
    score = metric or _sharpe_columns
    blocks = [mat[i * block_len : (i + 1) * block_len, :] for i in range(n_blocks)]
    all_idx = set(range(n_blocks))

    logits: list[float] = []
    ranks: list[float] = []
    oos_losses = 0
    overfit = 0
    for is_comb in itertools.combinations(range(n_blocks), n_blocks // 2):
        oos_comb = sorted(all_idx - set(is_comb))
        is_scores = np.asarray(score(np.vstack([blocks[i] for i in is_comb])), dtype=float)
        oos_mat = np.vstack([blocks[i] for i in oos_comb])
        oos_scores = np.asarray(score(oos_mat), dtype=float)
        best = int(np.argmax(is_scores))
        less = float(np.sum(oos_scores < oos_scores[best]))
        ties = float(np.sum(oos_scores == oos_scores[best]))
        rank = less + 0.5 * (ties + 1.0)  # 1..N, average rank for ties, best = N
        omega = rank / (n_cfg + 1.0)
        logit = math.log(omega / (1.0 - omega))
        logits.append(logit)
        ranks.append(omega)
        if logit <= 0.0:
            overfit += 1
        if metric is None and float(np.mean(oos_mat[:, best])) < 0.0:
            oos_losses += 1
    n_splits = len(logits)
    return PBOResult(
        pbo=overfit / n_splits,
        n_blocks=n_blocks,
        n_configs=n_cfg,
        n_splits=n_splits,
        logits=tuple(logits),
        oos_rank_pcts=tuple(ranks),
        median_logit=float(np.median(logits)),
        mean_oos_rank_pct=float(np.mean(ranks)),
        prob_oos_loss=(oos_losses / n_splits) if metric is None else None,
    )


# ---------------------------------------------------------------------------------------------
# Purged and embargoed cross-validation (Lopez de Prado, Advances in Financial ML, ch. 7)
# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class CVSplit:
    """One train/test split given as positional indices into the sample."""

    train_idx: np.ndarray
    test_idx: np.ndarray


def _label_ends(n: int, label_end: np.ndarray | None, label_horizon: int) -> np.ndarray:
    if label_end is not None:
        ends = np.asarray(label_end, dtype=np.int64)
        if ends.shape != (n,):
            raise ValueError("label_end must have one entry per sample")
        if np.any(ends < np.arange(n)):
            raise ValueError("label_end[i] must be >= i")
        return np.minimum(ends, n - 1)
    if label_horizon < 0:
        raise ValueError("label_horizon must be >= 0")
    return np.minimum(np.arange(n) + label_horizon, n - 1)


def _purge_embargo(
    n: int,
    test_idx: np.ndarray,
    ends: np.ndarray,
    embargo: int,
    train_mask: np.ndarray | None = None,
) -> np.ndarray:
    """Training indices outside the test set, purged of overlapping labels and embargoed."""
    mask = np.ones(n, dtype=bool) if train_mask is None else train_mask.copy()
    mask[test_idx] = False
    t0 = int(test_idx[0])
    t1 = int(test_idx[-1])
    idx = np.arange(n)
    # Purge: a training sample whose label window [i, ends[i]] overlaps the test span.
    overlaps = (idx <= t1) & (ends >= t0)
    mask &= ~overlaps
    # Embargo: samples just after the test span (serial correlation leaks backwards).
    if embargo > 0:
        mask[t1 + 1 : min(n, t1 + 1 + embargo)] = False
    return np.flatnonzero(mask)


def purged_kfold_splits(
    n_samples: int,
    n_splits: int = 5,
    label_end: np.ndarray | None = None,
    label_horizon: int = 0,
    embargo_pct: float = 0.0,
) -> list[CVSplit]:
    """Purged K-fold splits with an embargo (Lopez de Prado, AFML ch. 7).

    The samples (time-ordered) are cut into ``n_splits`` contiguous test folds. For each fold:

    * training samples whose label overlaps the test fold are purged: sample i is purged when
      its label window [i, label_end[i]] intersects [test_start, test_end]. Without
      ``label_end``, the window is [i, i + label_horizon];
    * the ``floor(n_samples * embargo_pct)`` samples immediately after the test fold are
      removed from training (embargo).
    """
    if n_splits < 2 or n_splits > n_samples:
        raise ValueError("n_splits must be between 2 and n_samples")
    if not 0.0 <= embargo_pct < 1.0:
        raise ValueError("embargo_pct must be in [0, 1)")
    ends = _label_ends(n_samples, label_end, label_horizon)
    embargo = int(math.floor(n_samples * embargo_pct))
    splits: list[CVSplit] = []
    for fold in np.array_split(np.arange(n_samples), n_splits):
        test_idx = np.asarray(fold, dtype=np.int64)
        train_idx = _purge_embargo(n_samples, test_idx, ends, embargo)
        splits.append(CVSplit(train_idx=train_idx, test_idx=test_idx))
    return splits


def purged_walk_forward_splits(
    n_samples: int,
    n_splits: int = 5,
    label_end: np.ndarray | None = None,
    label_horizon: int = 0,
    embargo_pct: float = 0.0,
    anchored: bool = True,
    train_size: int | None = None,
    min_train_size: int = 1,
) -> list[CVSplit]:
    """Walk-forward splits with purging (and optional embargo) of the training window.

    The samples after an initial block are cut into ``n_splits`` contiguous test folds that
    move forward in time. Training uses only samples before each test fold (anchored from the
    start, or the last ``train_size`` samples when ``anchored=False``). Training samples whose
    labels reach into the test fold are purged. An embargo additionally drops the last
    ``floor(n_samples * embargo_pct)`` training samples before the test fold. Folds with fewer
    than ``min_train_size`` training samples are skipped.
    """
    if n_splits < 1:
        raise ValueError("n_splits must be >= 1")
    if not 0.0 <= embargo_pct < 1.0:
        raise ValueError("embargo_pct must be in [0, 1)")
    if not anchored and (train_size is None or train_size <= 0):
        raise ValueError("rolling walk-forward needs train_size > 0")
    ends = _label_ends(n_samples, label_end, label_horizon)
    embargo = int(math.floor(n_samples * embargo_pct))
    idx = np.arange(n_samples)
    folds = np.array_split(idx, n_splits + 1)[1:]
    splits: list[CVSplit] = []
    for fold in folds:
        test_idx = np.asarray(fold, dtype=np.int64)
        if len(test_idx) == 0:
            continue
        t0 = int(test_idx[0])
        start = 0 if anchored else max(0, t0 - int(train_size or 0))
        before = np.zeros(n_samples, dtype=bool)
        before[start:t0] = True
        train_idx = _purge_embargo(n_samples, test_idx, ends, 0, train_mask=before)
        if embargo > 0 and len(train_idx) > 0:
            train_idx = train_idx[train_idx < t0 - embargo]
        if len(train_idx) < min_train_size:
            continue
        splits.append(CVSplit(train_idx=train_idx, test_idx=test_idx))
    return splits
