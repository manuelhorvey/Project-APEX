"""Supplemental checks: full 20/21 single-instrument T02 with live FX conversion + true BTC spot B&H."""

from __future__ import annotations

import json
import math
from datetime import datetime

import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    RiskConfig,
    Strategy,
    VolOverlayConfig,
    equity_returns,
)
from apexbt.strategy import BarHistoryView
from apexbt.types import Signal
from common import (
    BARS_PER_YEAR,
    CENT_SYMBOLS,
    HOLDOUT_START_TS,
    RESULTS_DIR,
    STANDARD_SYMBOLS,
    build_cost_config,
    compute_cvar,
    load_data_with_spreads,
    load_profiles,
    run_warmup_window,
    summarize_metrics,
)
from strategies import T02MultiHorizonTrendStrategy


class SingleSymbolFilter(Strategy):
    """Passes full data for FX conversion, emits signals ONLY for target_symbol."""

    def __init__(self, inner: Strategy, target_symbol: str) -> None:
        self.inner = inner
        self.name = inner.name
        self.target_symbol = target_symbol

    def params(self) -> dict[str, object]:
        return {**self.inner.params(), "target_symbol": self.target_symbol}

    def generate_signals(
        self, ts: datetime, history: dict[str, BarHistoryView]
    ) -> list[Signal]:
        if self.target_symbol not in history:
            return []
        return self.inner.generate_signals(
            ts, {self.target_symbol: history[self.target_symbol]}
        )


def spot_bh_metrics(
    df: pd.DataFrame, start_ts: pd.Timestamp, end_ts: pd.Timestamp, bpy: float = 365.0
) -> dict[str, float]:
    sub = df[(df["ts"] >= start_ts) & (df["ts"] <= end_ts)].reset_index(drop=True)
    closes = sub["close"].to_numpy(dtype=np.float64)
    rets = np.diff(closes) / closes[:-1]
    tot_ret = float(closes[-1] / closes[0] - 1.0)
    n_years = len(rets) / bpy
    cagr = (1.0 + tot_ret) ** (1.0 / max(n_years, 1e-9)) - 1.0
    sr = float(np.mean(rets) / max(np.std(rets, ddof=1), 1e-12) * math.sqrt(bpy))
    peak = np.maximum.accumulate(closes)
    max_dd = float(np.max((peak - closes) / peak))
    return {
        "total_return_pct": round(100.0 * tot_ret, 2),
        "cagr_pct": round(100.0 * cagr, 2),
        "sharpe": round(sr, 3),
        "max_dd_pct": round(100.0 * max_dd, 2),
        "start_price": round(float(closes[0]), 2),
        "end_price": round(float(closes[-1]), 2),
        "bars": int(len(closes)),
    }


def main() -> None:
    profiles = load_profiles()
    all_data = load_data_with_spreads(
        STANDARD_SYMBOLS, "D1", start_utc="2009-01-01T00:00:00Z"
    )
    fx_conv_syms = [
        "EURUSD",
        "GBPUSD",
        "USDJPY",
        "USDCHF",
        "AUDUSD",
        "NZDUSD",
        "USDCAD",
    ]

    oos_start = pd.Timestamp("2013-11-28T22:00:00+00:00")
    oos_end = pd.Timestamp("2024-12-31T23:59:59+00:00")

    single_out: dict[str, dict[str, object]] = {}
    for pid, prof in profiles.items():
        syms = CENT_SYMBOLS if pid == "exness-standard-cent" else STANDARD_SYMBOLS
        bt_cfg = BacktestConfig(
            timeframe="D1",
            bars_per_year=BARS_PER_YEAR["D1"],
            risk=RiskConfig(initial_equity_usd=500.0),
            costs=build_cost_config(syms, spread_stress_mult=1.0),
            vol_overlay=VolOverlayConfig(enabled=False),
        )
        eng = BacktestEngine(prof, bt_cfg)
        single_out[pid] = {}
        for sym in syms:
            # Include FX conversion majors so non-USD quote crosses size accurately
            need = sorted(set([sym] + fx_conv_syms))
            sub_data = {s: all_data[s] for s in need if s in all_data}
            strat = SingleSymbolFilter(
                T02MultiHorizonTrendStrategy(
                    (21, 63, 252),
                    rebalance_every_bars=5,
                    stop_atr_mult=1.5,
                    slot_strength=1.0,
                ),
                target_symbol=sym,
            )
            res = run_warmup_window(
                engine=eng,
                data=sub_data,
                strategy=strat,
                window_start_ts=oos_start,
                window_end_ts=oos_end,
                warmup_bars=260,
                run_id=f"single_{pid}_{sym}",
            )
            res.metrics["cvar_95"] = compute_cvar(
                equity_returns(res.equity_curve), 0.05
            )
            single_out[pid][sym] = summarize_metrics(res.metrics)

    # True unstopped BTC spot buy-and-hold over exact T09 OOS & Holdout windows
    btc_d1 = all_data["BTCUSD"]
    btc_spot = {
        "oos_2019_2024": spot_bh_metrics(
            btc_d1,
            pd.Timestamp("2019-08-17T00:00:00Z"),
            pd.Timestamp("2024-12-31T23:59:59Z"),
            365.0,
        ),
        "holdout_2025_2026": spot_bh_metrics(
            btc_d1, HOLDOUT_START_TS, pd.Timestamp("2026-12-25T00:00:00Z"), 365.0
        ),
    }

    out = {"single_instrument_d1_t02": single_out, "btc_spot_buy_and_hold": btc_spot}
    (RESULTS_DIR / "supplemental.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
    print("=== BTC Spot Unstopped Buy-and-Hold ===")
    print(json.dumps(btc_spot, indent=2))
    print("\n=== D1 Single-Instrument T02 (Cent, sorted by Sharpe) ===")
    cent_rows = sorted(
        single_out["exness-standard-cent"].items(),
        key=lambda kv: kv[1]["sharpe"],
        reverse=True,
    )
    for sym, m in cent_rows:
        std_m = single_out["exness-standard"][sym]
        std_skips = std_m["skipped_by_reason"].get("MIN_LOT_EXCEEDS_BUDGET", 0)
        print(
            f"  {sym:7s} | Cent: SR={m['sharpe']:6.3f}, ret={m['total_return_pct']:7.2f}%, tr={m['trades']:3d} | Std: SR={std_m['sharpe']:6.3f}, tr={std_m['trades']:3d}, minLotSkips={std_skips}"
        )


if __name__ == "__main__":
    main()
