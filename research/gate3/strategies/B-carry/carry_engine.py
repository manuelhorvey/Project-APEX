"""Local time-varying swap engine and walk-forward helpers for Gate 3 Specialist B (Carry).

Does NOT modify any core apexbt files. Subclasses apexbt.BacktestEngine and injects
time-varying causal 1-month lagged CARRY_3M_DIFF rates into apexbt's exact rate_diff formula.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import apexbt.engine as _apex_engine_mod
import numpy as np
import pandas as pd
from apexbt.broker import BrokerProfile
from apexbt.config import BacktestConfig, CostConfig, ValidationConfig
from apexbt.costs import daily_swap_usd as _orig_daily_swap_usd
from apexbt.costs import triple_swap_weekday_for_symbol
from apexbt.engine import BacktestEngine
from apexbt.strategy import Strategy
from apexbt.types import BacktestResult, Side
from apexbt.validation import (
    TrialsLedger,
    WalkForwardFold,
    WalkForwardReport,
    _slice_data_by_ts,
    expand_param_grid,
)

# Paths: override with APEX_DATA_ROOT / APEX_PROFILES_DIR; defaults are relative to the repository.
HERE = Path(__file__).resolve().parent
_REPO_ROOT = HERE.parents[3]
DATA_ROOT = Path(
    os.environ.get("APEX_DATA_ROOT", _REPO_ROOT / "research" / "gate3" / "data")
)
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR", _REPO_ROOT / "research" / "brokers" / "profiles"
    )
)

CARRY_PARQUET = DATA_ROOT / "parquet" / "macro" / "CARRY_3M_DIFF.parquet"
EIA_CURVE_PARQUET = DATA_ROOT / "parquet" / "macro" / "WTI_CURVE_EIA.parquet"


class CarryRateLookup:
    """Causal 1-month-lagged lookup for monthly CARRY_3M_DIFF (in percent p.a.)."""

    def __init__(self, parquet_path: Path = CARRY_PARQUET, lag_months: int = 1) -> None:
        self.lag_months = lag_months
        df = (
            pd.read_parquet(parquet_path)
            .dropna(subset=["diff_base_minus_quote"])
            .copy()
        )
        df["date"] = pd.to_datetime(df["date"])
        self._by_sym: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._last_date: dict[str, pd.Timestamp] = {}
        for sym, grp in df.groupby("symbol"):
            g = grp.sort_values("date")
            dates_ns = g["date"].to_numpy(dtype="datetime64[ns]").astype(np.int64)
            vals = g["diff_base_minus_quote"].to_numpy(dtype=np.float64)
            self._by_sym[str(sym)] = (dates_ns, vals)
            self._last_date[str(sym)] = pd.Timestamp(g["date"].iloc[-1])

    def get_diff_pct(self, symbol: str, ts: datetime) -> float | None:
        """Return 1-month-lagged (base - quote) 3M rate differential in percent p.a."""
        entry = self._by_sym.get(symbol)
        if entry is None:
            return None
        dates_ns, vals = entry
        # Cutoff = first day of ts's month minus lag_months
        y, m = ts.year, ts.month - self.lag_months
        while m <= 0:
            m += 12
            y -= 1
        cutoff = pd.Timestamp(year=y, month=m, day=1).value
        idx = int(np.searchsorted(dates_ns, cutoff, side="right")) - 1
        if idx < 0:
            return None
        val = float(vals[idx])
        return val if math.isfinite(val) else None

    def last_observation_date(self, symbol: str) -> pd.Timestamp | None:
        return self._last_date.get(symbol)


class EIACurveLookup:
    """Causal 1-trading-day-lagged lookup for EIA WTI C1-C4 futures curve."""

    def __init__(self, parquet_path: Path = EIA_CURVE_PARQUET) -> None:
        df = pd.read_parquet(parquet_path).sort_values("date").reset_index(drop=True)
        df["date"] = pd.to_datetime(df["date"])
        self._dates_ns = df["date"].to_numpy(dtype="datetime64[ns]").astype(np.int64)
        self._c1 = df["c1"].to_numpy(dtype=np.float64)
        self._c2 = df["c2"].to_numpy(dtype=np.float64)
        self._c4 = df["c4"].to_numpy(dtype=np.float64)
        self.max_date = pd.Timestamp(df["date"].iloc[-1])

    def get_slope_pct(self, ts: datetime, leg: str = "c1_c2") -> float | None:
        """Return strictly lagged (curve_date < ts.date()) roll slope in % (positive = backwardation).

        slope_c1_c2 = (c1 - c2) / c1 * 100
        slope_c1_c4 = (c1 - c4) / c1 * 100
        """
        cur_day_ns = pd.Timestamp(year=ts.year, month=ts.month, day=ts.day).value
        # side="left" gives first index >= cur_day_ns, so idx - 1 is strictly < ts.date()
        idx = int(np.searchsorted(self._dates_ns, cur_day_ns, side="left")) - 1
        if idx < 0:
            return None
        # Do not forward-fill beyond 10 calendar days (e.g., after 2024-04-05 end of EIA series)
        obs_ns = int(self._dates_ns[idx])
        if (cur_day_ns - obs_ns) > 10 * 86_400_000_000_000:
            return None
        c1 = float(self._c1[idx])
        if not math.isfinite(c1) or c1 <= 0:
            return None
        far = float(self._c2[idx]) if leg == "c1_c2" else float(self._c4[idx])
        if not math.isfinite(far) or far <= 0:
            return None
        return (c1 - far) / c1 * 100.0


class TimeVaryingSwapBacktestEngine(BacktestEngine):
    """BacktestEngine subclass that uses causal time-varying CARRY_3M_DIFF for FX swaps."""

    def __init__(
        self,
        profile: BrokerProfile,
        config: BacktestConfig | None = None,
        carry_lookup: CarryRateLookup | None = None,
        broker_markup_annual: float = 0.015,
    ) -> None:
        super().__init__(profile=profile, config=config)
        self.carry_lookup = carry_lookup
        self.broker_markup_annual = abs(float(broker_markup_annual))

    def _tv_daily_swap_usd(
        self,
        symbol: str,
        side: Side,
        lots: float,
        mid_price: float,
        val_per_price_per_lot_usd: float,
        rollover_ts: datetime,
        profile: BrokerProfile,
        cost_cfg: CostConfig,
    ) -> float:
        if self.carry_lookup is not None:
            diff_pct = self.carry_lookup.get_diff_pct(symbol, rollover_ts)
            if diff_pct is not None:
                triple_day = triple_swap_weekday_for_symbol(symbol, profile, cost_cfg)
                mult = 3.0 if rollover_ts.weekday() == triple_day else 1.0
                notional_usd = mid_price * val_per_price_per_lot_usd * lots
                diff_dec = diff_pct / 100.0
                signed_rate = diff_dec if side == Side.LONG else -diff_dec
                net_annual_rate = signed_rate - self.broker_markup_annual
                return notional_usd * (net_annual_rate / 365.0) * mult
        return _orig_daily_swap_usd(
            symbol=symbol,
            side=side,
            lots=lots,
            mid_price=mid_price,
            val_per_price_per_lot_usd=val_per_price_per_lot_usd,
            rollover_ts=rollover_ts,
            profile=profile,
            cost_cfg=cost_cfg,
        )

    def run(
        self,
        data: dict[str, pd.DataFrame],
        strategy: Strategy,
        run_id: str | None = None,
    ) -> BacktestResult:
        prev_fn = _apex_engine_mod.daily_swap_usd
        _apex_engine_mod.daily_swap_usd = self._tv_daily_swap_usd
        try:
            return super().run(data=data, strategy=strategy, run_id=run_id)
        finally:
            _apex_engine_mod.daily_swap_usd = prev_fn


def run_walk_forward_tv(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    val_config: ValidationConfig,
    strategy_builder: Callable[[dict[str, Any]], Strategy],
    param_grid: dict[str, list[Any]],
    engine_factory: Callable[[BrokerProfile, BacktestConfig], BacktestEngine],
    ledger: TrialsLedger | None = None,
    min_is_trades: int = 5,
) -> WalkForwardReport:
    """Walk-forward identical to apexbt.validation.run_walk_forward but accepting engine_factory."""
    all_ts = sorted(
        set().union(*(pd.DatetimeIndex(df["ts"]).tolist() for df in data.values()))
    )
    holdout_excluded = 0
    if val_config.holdout_start_utc is not None:
        holdout_ts = pd.Timestamp(val_config.holdout_start_utc, tz="UTC")
        dev_ts = [t for t in all_ts if t < holdout_ts]
        holdout_excluded = len(all_ts) - len(dev_ts)
    else:
        dev_ts = all_ts

    param_combos = expand_param_grid(param_grid)
    engine = engine_factory(profile, bt_config)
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

        is_data = _slice_data_by_ts(data, is_t0, is_t1)
        oos_data = _slice_data_by_ts(data, oos_t0, oos_t1)

        best_params = param_combos[0]
        best_score = -float("inf")
        for p in param_combos:
            res = engine.run(
                is_data, strategy_builder(p), run_id=f"wf{fold_idx}_is_{n_is_trials}"
            )
            n_is_trials += 1
            if ledger is not None:
                ledger.record(
                    res, split="in_sample", bars_per_year=bt_config.bars_per_year
                )
            n_tr = len(res.trades)
            score = float(res.metrics.get(val_config.selection_metric, -float("inf")))
            if n_tr >= min_is_trades and math.isfinite(score) and score > best_score:
                best_score = score
                best_params = p

        oos_res = engine.run(
            oos_data, strategy_builder(best_params), run_id=f"wf{fold_idx}_oos"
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


def run_cost_sensitivity_tv(
    *,
    data: dict[str, pd.DataFrame],
    profile: BrokerProfile,
    bt_config: BacktestConfig,
    strategy_factory: Callable[[], Strategy],
    engine_factory: Callable[[BrokerProfile, BacktestConfig], BacktestEngine],
    multipliers: tuple[float, ...] = (1.0, 1.5, 2.0),
    ledger: TrialsLedger | None = None,
) -> dict[float, BacktestResult]:
    results: dict[float, BacktestResult] = {}
    for mult in multipliers:
        stressed_costs = replace(bt_config.costs, spread_stress_mult=mult)
        cfg = replace(bt_config, costs=stressed_costs)
        engine = engine_factory(profile, cfg)
        res = engine.run(data, strategy_factory(), run_id=f"cost_{mult}x")
        if ledger is not None:
            ledger.record(res, split="sensitivity", bars_per_year=cfg.bars_per_year)
        results[mult] = res
    return results
