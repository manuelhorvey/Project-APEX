"""Canonical trade-management evaluation (reconciliation of Study A and Study B).

Engine: Gate 3 ``apexbt.BacktestEngine`` with the production
``ApexBtTradeManagementHook`` (production ``apex.trade_management`` rules and
``ModificationRiskGate``), WP-07 corrected costs (bid basis for HistData
symbols, seven-day swap fix) and observed spreads where available.

Variants: the 18 Study A variants (baseline_off + production rules at their
documented defaults), identical run IDs to the committed 162-run manifest.

Validation: development data only (< 2025-01-01). Four contiguous OOS folds
over each candidate's development OOS window (Study B PLAN.md section 4).
Study A variants are fixed default configurations, so no parameter is selected;
the folds measure stability. 2025+ is reported only as a contaminated
consistency check.

Research only. No orders are placed. Trade management stays default off.
"""

from __future__ import annotations

import hashlib
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[3]
for p in (
    REPO / "src",
    REPO / "research" / "gate3" / "harness" / "src",
    REPO / "research" / "live" / "src",
    REPO,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from apexbt.engine import BacktestEngine  # noqa: E402
from apexbt.validation import cscv_pbo  # noqa: E402, F401  (re-exported for run_canonical)
from research.trade_management.reconciliation.spreads import attach_spreads  # noqa: E402
from research.trade_management.spec import STRATEGIES  # noqa: E402

from apex.trade_management.apexbt_adapter import ApexBtTradeManagementHook  # noqa: E402
from apex.trade_management.policy import (  # noqa: E402
    PolicyConfig,
    build_policy_from_config,
)
from apex.trade_management.rules import FixedDistanceTrailRule  # noqa: E402

DEV_END = pd.Timestamp("2025-01-01T00:00:00Z")
N_FOLDS = 4
BASELINE = "baseline_off"


# --------------------------------------------------------------------------
# Candidate loading (same definitions as the live shadow registry / Study B)
# --------------------------------------------------------------------------
HISTDATA_SYMBOLS = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
    "XAUUSD",
    "XAGUSD",
    "WTI",
    "BRENT",
    "NATGAS",
)


def _wp07(cfg: object, mult: float) -> object:
    costs = cfg.costs
    by_sym = dict(costs.price_basis_by_symbol)
    by_sym.update(dict.fromkeys(HISTDATA_SYMBOLS, "bid"))
    costs = replace(
        costs,
        price_basis_by_symbol=by_sym,
        seven_day_swap_symbols=None,
        spread_stress_mult=mult,
    )
    return replace(cfg, costs=costs)


@dataclass
class Candidate:
    candidate_id: str
    symbol: str
    timeframe: str
    profile_id: str
    profile: Any
    config: Any
    data: dict[str, pd.DataFrame]
    oos_start: pd.Timestamp
    ann: float
    factory: Any


def load_candidates(
    gate3_root: Path, exness_root: Path, source: str
) -> tuple[list[Candidate], dict[str, Any]]:
    """Load the nine candidates.

    ``source='gate3'``: HistData/Binance prices (long history), observed
    spreads attached.
    ``source='exness'``: Exness prices, true-resolution intraday bars only,
    recorded spreads.
    """
    from apexbt.broker import load_profile
    from apexbt.config import (
        BacktestConfig,
        CostConfig,
        ResearchOverrides,
        RiskConfig,
        RollingDrawdownWindow,
        SwapRateConfig,
    )
    from apexbt.data import load_ohlc_parquet
    from apexlive.registry import build_btc_cent_backtest_config, default_registry

    profiles = REPO / "research" / "brokers" / "profiles"
    prof = {
        "exness-standard-cent": load_profile(
            profiles / "exness-standard-cent.json",
            overrides=ResearchOverrides(volume_step_fallback=0.01),
        ),
        "exness-standard": load_profile(
            profiles / "exness-standard.json",
            overrides=ResearchOverrides(volume_step_fallback=0.01),
        ),
    }
    prov: dict[str, Any] = {"source": source, "series": {}}

    def read(symbol: str, tf: str) -> pd.DataFrame:
        if source == "gate3":
            sub = "binance" if symbol == "BTCUSD" else "histdata"
            path = gate3_root / "parquet" / sub / symbol / f"{symbol}_{tf}.parquet"
            df = load_ohlc_parquet(path).sort_values("ts").reset_index(drop=True)
            df, p = attach_spreads(
                df,
                symbol=symbol,
                timeframe=tf,
                gate3_root=gate3_root,
                exness_root=exness_root,
            )
        else:
            path = exness_root / symbol / f"{symbol}_{tf}.parquet"
            raw = pd.read_parquet(path).sort_values("ts").reset_index(drop=True)
            df = load_ohlc_parquet(path).sort_values("ts").reset_index(drop=True)
            sp = pd.to_numeric(raw["spread"], errors="coerce").astype(float)
            sp[~(sp > 0)] = np.nan
            df["spread"] = sp.to_numpy()
            if tf != "D1":
                step = df["ts"].diff().dt.total_seconds()
                intraday = step < 0.9 * 86400
                first = (
                    int(np.argmax(intraday.to_numpy())) if intraday.any() else len(df)
                )
                df = df.iloc[first:].reset_index(drop=True)
            p = {
                "exness_recorded_usable": int(df["spread"].notna().sum()),
                "bars": len(df),
            }
        p["path"] = str(path)
        p["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        p["first_ts"] = str(df["ts"].iloc[0])
        p["last_ts"] = str(df["ts"].iloc[-1])
        prov["series"][f"{symbol}_{tf}"] = p
        return df

    out: list[Candidate] = []
    reg = default_registry()
    btc = {tf: read("BTCUSD", tf) for tf in ("D1", "H4", "H1")}
    for cid, tf in (
        ("T09_BTC_D1_CENT", "D1"),
        ("T09_BTC_H4_CENT", "H4"),
        ("T09_BTC_H1_CENT", "H1"),
    ):
        entry = reg.get(cid)
        out.append(
            Candidate(
                cid,
                "BTCUSD",
                tf,
                "exness-standard-cent",
                prof["exness-standard-cent"],
                _wp07(build_btc_cent_backtest_config(tf), 1.0),
                {"BTCUSD": btc[tf]},
                pd.Timestamp("2019-08-17T00:00:00Z"),
                365.0,
                entry.builder,
            )
        )

    sys.path.insert(0, str(REPO / "research" / "live" / "src"))
    from apexlive import research_strategies as rs

    xau = read("XAUUSD", "H4")
    xau = xau[xau["ts"] >= pd.Timestamp("2009-01-01T00:00:00Z")].reset_index(drop=True)
    sys.path.insert(0, str(REPO / "research" / "gate3b" / "metals"))
    metals_common = _load_module(
        "metals_common_canon", REPO / "research" / "gate3b" / "metals" / "common.py"
    )
    out.append(
        Candidate(
            "P1_XAUUSD_T09_H4_CENT",
            "XAUUSD",
            "H4",
            "exness-standard-cent",
            prof["exness-standard-cent"],
            _wp07(
                BacktestConfig(
                    timeframe="H4",
                    bars_per_year=252.0 * 6,
                    costs=metals_common.build_cost_config(["XAUUSD"]),
                ),
                1.0,
            ),
            {"XAUUSD": xau},
            pd.Timestamp("2011-06-17T08:00:00Z"),
            252.0,
            rs.build_xau_t09,
        )
    )

    nzd = read("NZDJPY", "H4")
    uj4 = read("USDJPY", "H4")
    nzd = nzd[nzd["ts"] >= pd.Timestamp("2008-12-01T00:00:00Z")].reset_index(drop=True)
    uj4 = uj4[uj4["ts"] >= pd.Timestamp("2008-12-01T00:00:00Z")].reset_index(drop=True)
    carry = pd.read_parquet(gate3_root / "parquet" / "macro" / "CARRY_3M_DIFF.parquet")
    sub = carry[carry["symbol"] == "NZDJPY"].sort_values("date")
    dev_c = sub[(sub["date"] >= "2009-01-01") & (sub["date"] <= "2024-12-31")]
    base_rate = float(dev_c["base_rate"].mean()) / 100.0
    quote_rate = float(dev_c["quote_rate"].mean()) / 100.0
    nzd_cfg = BacktestConfig(
        timeframe="H4",
        bars_per_year=252.0 * 6,
        costs=CostConfig(
            swaps={
                "NZDJPY": SwapRateConfig(
                    mode="rate_diff",
                    base_rate_annual=base_rate,
                    quote_rate_annual=quote_rate,
                )
            }
        ),
    )
    out.append(
        Candidate(
            "P1_NZDJPY_SQZ_H4_STD",
            "NZDJPY",
            "H4",
            "exness-standard",
            prof["exness-standard"],
            _wp07(nzd_cfg, 1.0),
            {"NZDJPY": nzd, "USDJPY": uj4},
            pd.Timestamp("2013-01-01T00:00:00Z"),
            252.0,
            rs.build_nzdjpy_squeeze,
        )
    )

    btc_cfg = BacktestConfig(
        timeframe="H4",
        bars_per_year=365.0 * 6,
        costs=CostConfig(
            swaps={
                "BTCUSD": SwapRateConfig(
                    mode="rate_diff",
                    base_rate_annual=0.0,
                    quote_rate_annual=0.0,
                    broker_markup_annual=0.15,
                )
            }
        ),
    )
    out.append(
        Candidate(
            "P2_BTCUSD_ROC_H4_CENT",
            "BTCUSD",
            "H4",
            "exness-standard-cent",
            prof["exness-standard-cent"],
            _wp07(btc_cfg, 1.0),
            {"BTCUSD": btc["H4"]},
            pd.Timestamp("2019-08-17T00:00:00Z"),
            365.0,
            rs.build_btc_roc,
        )
    )
    out.append(
        Candidate(
            "P3_BTCUSD_VOLEXP_H4_CENT",
            "BTCUSD",
            "H4",
            "exness-standard-cent",
            prof["exness-standard-cent"],
            _wp07(btc_cfg, 1.0),
            {"BTCUSD": btc["H4"]},
            pd.Timestamp("2019-08-17T00:00:00Z"),
            365.0,
            rs.build_btc_volexp,
        )
    )

    fxm = _load_module(
        "fxm_dl_canon",
        REPO / "research" / "gate3b" / "fx-majors" / "code" / "data_loader.py",
    )
    uj = read("USDJPY", "M15")
    uj = uj[uj["ts"] >= pd.Timestamp("2020-01-01T00:00:00Z")].reset_index(drop=True)
    uj_cfg = _wp07(fxm.make_backtest_config("USDJPY", "M15"), 1.0)
    lon_cfg = replace(
        uj_cfg,
        risk=RiskConfig(
            rolling_dd_breaker_enabled=True,
            rolling_dd_windows=(RollingDrawdownWindow(20, 0.06),),
        ),
    )
    out.append(
        Candidate(
            "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            "USDJPY",
            "M15",
            "exness-standard-cent",
            prof["exness-standard-cent"],
            lon_cfg,
            {"USDJPY": uj},
            pd.Timestamp("2021-12-10T00:00:00Z"),
            252.0,
            rs.build_usdjpy_orb_london,
        )
    )
    out.append(
        Candidate(
            "P3_USDJPY_ORBASIA_M15_STD",
            "USDJPY",
            "M15",
            "exness-standard",
            prof["exness-standard"],
            uj_cfg,
            {"USDJPY": uj},
            pd.Timestamp("2021-12-10T00:00:00Z"),
            252.0,
            rs.build_usdjpy_orb_asian,
        )
    )
    order = [s["strategy_id"] for s in STRATEGIES]
    out.sort(key=lambda c: order.index(c.candidate_id))
    return out, prov


def _load_module(name: str, path: Path) -> object:
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# Policies
# --------------------------------------------------------------------------
class _ResolvedFixedTrailPolicy:
    """Study A resolution of fixed_trail: distance = 1.0 x the trade's initial "
    "stop distance."""

    def __init__(self, policy_id: str, use_close_anchor: bool = False) -> None:
        self.policy_id = policy_id
        self.use_close_anchor = use_close_anchor

    def evaluate(self, ctx: object) -> tuple[object, ...]:
        pos = ctx.position
        dist = max(
            float(ctx.spec.tick_size),
            abs(float(pos.entry_price) - float(pos.initial_stop)),
        )
        rule = FixedDistanceTrailRule(
            distance_price=dist, use_close_anchor=self.use_close_anchor
        )
        prop = rule.evaluate(ctx, policy_id=self.policy_id, policy_version="1.0.0")
        return () if prop is None else (prop,)


def build_policy(variant: dict[str, Any]) -> object | None:
    vid = str(variant["variant_id"])
    if vid == BASELINE:
        return None
    rules = [dict(r) for r in (variant.get("rules") or ())]
    if vid == "fixed_trail":
        return _ResolvedFixedTrailPolicy(str(variant["policy_id"]))
    if not rules:
        return None
    return build_policy_from_config(
        PolicyConfig(policy_id=str(variant["policy_id"]), rules=tuple(rules))
    )


# --------------------------------------------------------------------------
# Simulation and metrics
# --------------------------------------------------------------------------
def simulate(
    c: Candidate, policy: object | None, *, cost_mult: float, end: pd.Timestamp | None
) -> dict[str, Any]:
    data = {}
    for sym, df in c.data.items():
        data[sym] = df if end is None else df[df["ts"] < end].reset_index(drop=True)
    cfg = replace(c.config, costs=replace(c.config.costs, spread_stress_mult=cost_mult))
    hook = None if policy is None else ApexBtTradeManagementHook(policy)
    eng = BacktestEngine(c.profile, cfg)
    res = eng.run(data, c.factory(), trade_management_hook=hook)
    eq = pd.Series(
        [
            p.equity_usd if hasattr(p, "equity_usd") else p.balance_usd
            for p in res.equity_curve
        ],
        index=pd.DatetimeIndex([p.ts for p in res.equity_curve]),
    )
    trades = [
        {
            "position_id": int(t.position_id),
            "side": str(getattr(t.side, "value", t.side)),
            "entry_ts": pd.Timestamp(t.entry_ts),
            "exit_ts": pd.Timestamp(t.exit_ts),
            "net": float(t.net_pnl_usd),
            "gross": float(t.gross_pnl_usd),
            "risk": float(t.initial_risk_usd),
            "cost": float(t.spread_slippage_cost_usd)
            + float(t.commission_usd)
            - float(t.swap_usd),
            "reason": t.exit_reason,
            "bars": int(t.bars_held),
        }
        for t in res.trades
    ]
    applied = 0 if hook is None else len(hook.applied_proposals)
    return {"equity": eq, "trades": trades, "applied": applied}


def positions_from_trades(trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by: dict[int, dict[str, Any]] = {}
    for t in trades:
        p = by.setdefault(
            t["position_id"],
            {"entry_ts": t["entry_ts"], "net": 0.0, "risk": 0.0, "legs": 0},
        )
        p["entry_ts"] = min(p["entry_ts"], t["entry_ts"])
        p["net"] += t["net"]
        p["risk"] += t["risk"]
        p["legs"] += 1
    return sorted(by.values(), key=lambda p: p["entry_ts"])


def daily_equity(eq: pd.Series) -> pd.Series:
    idx = pd.DatetimeIndex(eq.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    s = pd.Series(eq.to_numpy(dtype=float), index=idx)
    return s.groupby(s.index.normalize()).last()


def window_metrics(
    sim: dict[str, Any], start: pd.Timestamp, end: pd.Timestamp, ann: float
) -> dict[str, Any]:
    de = daily_equity(sim["equity"])
    # equity at the last bar before start is the window's starting equity
    before = de[de.index < start]
    inside = de[(de.index >= start) & (de.index < end)]
    if len(inside) < 2:
        return {"trades": 0}
    base = float(before.iloc[-1]) if len(before) else float(inside.iloc[0])
    path = np.concatenate([[base], inside.to_numpy(dtype=float)])
    rets = np.diff(path) / path[:-1]
    sd = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
    sharpe = float(np.mean(rets) / sd * math.sqrt(ann)) if sd > 0 else 0.0
    peak = np.maximum.accumulate(path)
    mdd = float(np.max((peak - path) / peak)) * 100.0
    pos = [
        p for p in positions_from_trades(sim["trades"]) if start <= p["entry_ts"] < end
    ]
    n = len(pos)
    exp_usd = float(np.mean([p["net"] for p in pos])) if n else 0.0
    exp_r = (
        float(np.mean([p["net"] / p["risk"] for p in pos if p["risk"] > 0]))
        if n
        else 0.0
    )
    wins = sum(p["net"] for p in pos if p["net"] > 0)
    losses = -sum(p["net"] for p in pos if p["net"] < 0)
    return {
        "trades": n,
        "expectancy_usd": round(exp_usd, 6),
        "expectancy_r": round(exp_r, 6),
        "net_pnl_usd": round(float(sum(p["net"] for p in pos)), 6),
        "return_pct": round((path[-1] / path[0] - 1.0) * 100.0, 6),
        "sharpe": round(sharpe, 6),
        "max_dd_pct": round(mdd, 6),
        "win_rate_pct": round(100.0 * sum(1 for p in pos if p["net"] > 0) / n, 4)
        if n
        else 0.0,
        "profit_factor": round(wins / losses, 6) if losses > 0 else None,
        "daily_returns": [float(x) for x in rets],
        "daily_index": [str(d.date()) for d in inside.index],
    }


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_ppf(p: float) -> float:
    # Acklam approximation
    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    ]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
    if p <= 1 - pl:
        q = p - 0.5
        r = q * q
        return (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
        )
    q = math.sqrt(-2 * math.log(1 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
        (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
    )


def dsr(returns: list[float], n_trials: int, sr_var_daily: float | None) -> float:
    r = np.asarray(returns, dtype=float)
    n = len(r)
    if n < 3 or np.std(r, ddof=1) == 0:
        return 0.0
    sr = float(np.mean(r) / np.std(r, ddof=1))
    skew = float(pd.Series(r).skew())
    kurt = float(pd.Series(r).kurt()) + 3.0
    var = sr_var_daily if sr_var_daily is not None else 1.0 / (n - 1)
    if n_trials <= 1:
        sr_star = 0.0
    else:
        g = 0.5772156649015329
        sr_star = math.sqrt(max(var, 0.0)) * (
            (1 - g) * norm_ppf(1 - 1.0 / n_trials)
            + g * norm_ppf(1 - 1.0 / (n_trials * math.e))
        )
    den = 1 - skew * sr + (kurt - 1) / 4.0 * sr * sr
    if den <= 1e-12:
        den = 1e-12
    z = (sr - sr_star) * math.sqrt(n - 1) / math.sqrt(den)
    return float(norm_cdf(z))


def stationary_bootstrap_diff(
    a: np.ndarray,
    b: np.ndarray,
    ann: float,
    n_boot: int = 1000,
    mean_block: float = 10.0,
    seed: int = 20261231,
) -> dict[str, float]:
    """Paired stationary bootstrap CI of annualised Sharpe(a) - Sharpe(b)."""
    rng = np.random.default_rng(seed)
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    if n < 10:
        return {"diff": 0.0, "lo": 0.0, "hi": 0.0}

    def sh(x: np.ndarray) -> float:
        s = np.std(x, ddof=1)
        return float(np.mean(x) / s * math.sqrt(ann)) if s > 0 else 0.0

    diffs = np.empty(n_boot)
    p = 1.0 / mean_block
    for k in range(n_boot):
        idx = np.empty(n, dtype=int)
        idx[0] = rng.integers(n)
        for i in range(1, n):
            idx[i] = rng.integers(n) if rng.random() < p else (idx[i - 1] + 1) % n
        diffs[k] = sh(a[idx]) - sh(b[idx])
    return {
        "diff": round(sh(a) - sh(b), 6),
        "lo": round(float(np.percentile(diffs, 2.5)), 6),
        "hi": round(float(np.percentile(diffs, 97.5)), 6),
    }
