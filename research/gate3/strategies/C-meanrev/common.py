"""Shared data loading, spread joining, swap construction, and reporting helpers for Specialist C."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestResult,
    BrokerProfile,
    CostConfig,
    ResearchOverrides,
    RiskConfig,
    SwapRateConfig,
    load_profile,
    load_universe,
)

# Paths: override with APEX_DATA_ROOT / APEX_PROFILES_DIR; defaults are relative to the repository.
OUT_DIR = Path(__file__).resolve().parent
_REPO_ROOT = OUT_DIR.parents[3]
DATA_ROOT = Path(
    os.environ.get("APEX_DATA_ROOT", _REPO_ROOT / "research" / "gate3" / "data")
)
SPREADS_DIR = DATA_ROOT / "parquet" / "spreads"
MACRO_DIR = DATA_ROOT / "parquet" / "macro"
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR", _REPO_ROOT / "research" / "brokers" / "profiles"
    )
)

EXNESS_FX_15: list[str] = [
    "AUDCAD",
    "AUDJPY",
    "AUDUSD",
    "CHFJPY",
    "EURGBP",
    "EURJPY",
    "EURUSD",
    "GBPCHF",
    "GBPJPY",
    "GBPUSD",
    "NZDJPY",
    "NZDUSD",
    "USDCAD",
    "USDCHF",
    "USDJPY",
]

FX_MAJORS_7: list[str] = [
    "AUDUSD",
    "EURUSD",
    "GBPUSD",
    "NZDUSD",
    "USDCAD",
    "USDCHF",
    "USDJPY",
]

HISTDATA_UNOFFERED_FX_13: list[str] = [
    "AUDCHF",
    "AUDNZD",
    "CADCHF",
    "CADJPY",
    "EURAUD",
    "EURCAD",
    "EURCHF",
    "EURNZD",
    "GBPAUD",
    "GBPCAD",
    "GBPNZD",
    "NZDCAD",
    "NZDCHF",
]

R04_OFFERED_PAIRS: list[tuple[str, str, str]] = [
    ("AUDUSD", "NZDUSD", "Antipodean USD bloc"),
    ("EURUSD", "GBPUSD", "European USD bloc"),
    ("AUDJPY", "NZDJPY", "Antipodean JPY crosses"),
    ("EURJPY", "GBPJPY", "European JPY crosses"),
    ("EURUSD", "USDCHF", "Euro/CHF inverse USD bloc"),
    ("AUDCAD", "USDCAD", "CAD bloc"),
]

BARS_PER_YEAR: dict[str, float] = {
    "D1": 252.0,
    "H4": 252.0 * 6.0,
    "H1": 252.0 * 24.0,
    "M15": 252.0 * 96.0,
}

HOLDOUT_START_UTC = "2025-01-01T00:00:00Z"


def load_exness_profiles() -> dict[str, BrokerProfile]:
    """Load both Exness Standard and Exness Standard Cent with audited volume_step fallback."""
    overrides = ResearchOverrides(volume_step_fallback=0.01)
    return {
        "exness-standard": load_profile(
            PROFILES_DIR / "exness-standard.json", overrides=overrides
        ),
        "exness-standard-cent": load_profile(
            PROFILES_DIR / "exness-standard-cent.json", overrides=overrides
        ),
    }


def build_dev_swaps(
    symbols: list[str],
    dev_start: str = "2015-01-01",
    dev_end: str = "2024-12-31",
    broker_markup_annual: float = 0.015,
) -> dict[str, SwapRateConfig]:
    """Build strictly causal dev-period average SwapRateConfig from CARRY_3M_DIFF.parquet."""
    carry_path = MACRO_DIR / "CARRY_3M_DIFF.parquet"
    df = pd.read_parquet(carry_path)
    df["date"] = pd.to_datetime(df["date"])
    dev = df[(df["date"] >= dev_start) & (df["date"] <= dev_end)]
    means = dev.groupby("symbol")[["base_rate", "quote_rate"]].mean()

    swaps: dict[str, SwapRateConfig] = {}
    for sym in symbols:
        if sym in means.index:
            base_r = float(means.loc[sym, "base_rate"]) / 100.0
            quote_r = float(means.loc[sym, "quote_rate"]) / 100.0
        else:
            base_r, quote_r = 0.0, 0.0
        swaps[sym] = SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=base_r,
            quote_rate_annual=quote_r,
            broker_markup_annual=broker_markup_annual,
        )
    return swaps


def load_fx_with_spreads(
    symbols: list[str],
    timeframe: str,
    start_utc: str = "2015-01-01T00:00:00Z",
    end_utc: str | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    """Load OHLC bars and join separate tick-derived spread files on ts where available.

    Returns (data_dict, spread_audit_dict).
    """
    raw = load_universe(symbols, timeframe, start_utc=start_utc, end_utc=end_utc)
    audit: dict[str, dict[str, Any]] = {}
    out: dict[str, pd.DataFrame] = {}

    for sym, df in raw.items():
        df = df.copy()
        df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.as_unit("ns")

        sp_path = SPREADS_DIR / sym / f"{sym}_{timeframe}_spread.parquet"
        h1_sp_path = SPREADS_DIR / sym / f"{sym}_H1_spread.parquet"

        source = "fallback_default_spread_price_units"
        if sp_path.exists():
            sp = pd.read_parquet(sp_path, columns=["ts", "spread_mean"])
            sp["ts"] = pd.to_datetime(sp["ts"], utc=True).dt.as_unit("ns")
            sp = sp.dropna(subset=["spread_mean"]).drop_duplicates(
                subset=["ts"], keep="last"
            )
            merged = df.merge(sp, on="ts", how="left")
            df["spread"] = merged["spread_mean"].astype(np.float64).values
            source = f"tick_spread_file:{sp_path.name}"
        elif timeframe == "H4" and h1_sp_path.exists():
            sp = pd.read_parquet(h1_sp_path, columns=["ts", "spread_mean"])
            sp["ts"] = pd.to_datetime(sp["ts"], utc=True)
            sp["ts_4h"] = sp["ts"].dt.floor("4h")
            sp4 = sp.groupby("ts_4h", as_index=False)["spread_mean"].mean()
            sp4 = sp4.rename(columns={"ts_4h": "ts"})
            merged = df.merge(sp4, on="ts", how="left")
            df["spread"] = merged["spread_mean"].astype(np.float64).values
            source = f"tick_spread_H1_agg_to_H4:{h1_sp_path.name}"
        else:
            df["spread"] = np.nan

        n_total = len(df)
        n_finite = int(np.isfinite(df["spread"].to_numpy(dtype=np.float64)).sum())
        audit[sym] = {
            "source": source,
            "bars": n_total,
            "finite_spread_bars": n_finite,
            "coverage_pct": round(100.0 * n_finite / max(1, n_total), 2),
            "median_spread": float(np.nanmedian(df["spread"]))
            if n_finite > 0
            else None,
        }
        out[sym] = df

    return out, audit


def make_bt_config(
    timeframe: str,
    symbols: list[str],
    spread_stress_mult: float = 1.0,
    close_on_opposite_signal: bool = True,
    close_on_flat_signal: bool = True,
) -> BacktestConfig:
    """Create standard Gate 3 BacktestConfig with fixed owner risk limits and dev swaps."""
    swaps = build_dev_swaps(symbols)
    return BacktestConfig(
        timeframe=timeframe,
        bars_per_year=BARS_PER_YEAR[timeframe],
        risk=RiskConfig(),  # Fixed owner limits: 1% risk, 1:2.5 R:R, max 4 pos, 2% agg, 2.5% daily DD
        costs=CostConfig(
            spread_stress_mult=spread_stress_mult,
            swaps=swaps,
        ),
        overrides=ResearchOverrides(volume_step_fallback=0.01),
        close_on_opposite_signal=close_on_opposite_signal,
        close_on_flat_signal=close_on_flat_signal,
    )


def summarize_result(res: BacktestResult) -> dict[str, Any]:
    """Compact JSON-serializable summary of a BacktestResult."""
    m = dict(res.metrics)
    skip_counts: dict[str, int] = {}
    for sk in res.skipped:
        k = str(sk.reason.value)
        skip_counts[k] = skip_counts.get(k, 0) + 1
    total_swap = sum(t.swap_usd for t in res.trades)
    total_cost = sum(t.spread_slippage_cost_usd + t.commission_usd for t in res.trades)
    total_gross = sum(t.gross_pnl_usd for t in res.trades)
    total_net = sum(t.net_pnl_usd for t in res.trades)
    return {
        "run_id": res.run_id,
        "strategy": res.strategy_name,
        "profile": res.profile_id,
        "timeframe": res.timeframe,
        "params": res.params,
        "metrics": m,
        "gross_pnl_usd": round(total_gross, 4),
        "cost_usd": round(total_cost, 4),
        "swap_usd": round(total_swap, 4),
        "net_pnl_usd": round(total_net, 4),
        "skip_counts": skip_counts,
        "total_skipped": len(res.skipped),
    }


def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
            return None
        return str(o)

    path.write_text(json.dumps(obj, indent=2, default=_default))
