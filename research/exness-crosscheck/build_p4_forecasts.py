"""Compute (NOT commit) pre-registered P4 shadow forecast bands for BRENT Cent D1 seasonality.

Same method as research/live/scripts/build_shadow_forecasts.py: its own daily-series and moving
block bootstrap helpers are imported and reused (10,000 draws, 5-day blocks, seed 20261225).
Development OOS only (through 2024-12-31). WTI T09 is computed only as a sensitivity series and is
marked not-registered because it failed the pre-declared Exness rule.
Writes to research/live/forecasts/shadow_candidates_p4_forecast.json (computed, NOT registered).
"""

from __future__ import annotations

import os
import json, sys
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # repository root
import numpy as np, pandas as pd

sys.path.insert(0, str(REPO / "research" / "live" / "scripts"))
import build_shadow_forecasts as B  # noqa: E402

sys.path.insert(0, str(REPO / "research" / "gate3b" / "energy"))
import common as C  # noqa: E402
from run_discovery import get_family_specs  # noqa: E402
from apexbt.validation import run_walk_forward  # noqa: E402

E = (
    Path(
        os.environ.get(
            "APEX_EXNESS_DATA", REPO.parent / "apex-research" / "exness-data"
        )
    )
    / "parquet"
)
OUT = REPO / "research" / "live" / "forecasts"
OUT.mkdir(parents=True, exist_ok=True)
H = pd.Timestamp("2025-01-01", tz="UTC")


def hist(sym):
    return C._clean_ohlc(
        pd.read_parquet(
            C.DATA_ROOT / "parquet" / "histdata" / sym / f"{sym}_D1.parquet"
        )
    )


def exness(sym):
    df = pd.read_parquet(E / sym / f"{sym}_D1.parquet")
    df["ts"] = pd.to_datetime(df.ts, utc=True)
    df = df[df.ts.dt.dayofweek < 5]
    df = C._clean_ohlc(df)
    df["spread"] = np.nan
    return df


def stitched(sym, df_dev, fam, params):
    spec = next(s for s in get_family_specs(sym, "D1") if s["family"] == fam)
    build = lambda: spec["builder"](params)
    wf = run_walk_forward(
        data={sym: df_dev},
        profile=C.load_profiles()["exness-standard-cent"],
        bt_config=C.build_bt_config(sym, "D1", 1.0),
        val_config=C.wf_config_for("D1", holdout_start=None),
        strategy_builder=lambda _p: build(),
        param_grid={"_": [0]},
        ledger=None,
    )
    m, rets, trades = C.stitch_oos_results(wf.folds, C.BARS_PER_YEAR["D1"])
    ts, vals, scale = [], [], 1.0
    for f in wf.folds:
        eq = f.oos_result.equity_curve
        if len(eq) >= 2:
            b0 = float(eq[0].equity_usd) if float(eq[0].equity_usd) > 0 else 500.0
            for pt in eq:
                ts.append(pt.ts)
                vals.append(500.0 * scale * float(pt.equity_usd) / b0)
            scale *= float(eq[-1].equity_usd) / b0
    keep = [
        i
        for i, t in enumerate(ts)
        if pd.Timestamp(t) <= pd.Timestamp("2024-12-31 23:59:59", tz="UTC")
    ]
    ts = [ts[i] for i in keep]
    vals = [vals[i] for i in keep]
    tr = [
        (t.exit_ts, float(t.net_pnl_usd)) for t in trades if pd.Timestamp(t.exit_ts) < H
    ]
    return ts, vals, tr, m


def entry(sym, df, fam, params, reported_sharpe, reported_trades, source_label):
    ts, vals, tr, m = stitched(sym, df, fam, params)
    rep = {
        "reported_dev_oos_sharpe": reported_sharpe,
        "reproduced_dev_oos_sharpe": round(float(m["sharpe"]), 4),
        "reported_trades": reported_trades,
        "reproduced_trades": int(m["trade_count"]),
        "reported_source": "research/gate3b/energy/results/%s.json (Cent D1, fixed modal)"
        % sym,
        "series_source": source_label,
        "sharpe_basis": "stitched rolling walk-forward OOS bar returns, annualised sqrt(252), as in energy/common.py",
    }
    return B._config_entry(
        series=(ts, vals, tr, rep),
        meta={
            "priority": "P4",
            "symbol": sym,
            "timeframe": "D1",
            "profile_id": "exness-standard-cent",
            "strategy_id": fam,
            "params": params,
            "protocol": "energy/run_evaluation.py diagnose_nominated: fixed modal config on rolling WF OOS folds (D1 is=504, oos=252, step=252, warmup=260), stitched; 1.5% p.a. financing; modelled spread 0.04.",
            "risk": "apexbt RiskConfig defaults (1% risk/trade, owner limits), breaker off",
        },
        n_boot=B.N_BOOT,
        block_len=B.BLOCK_LEN,
        seed=B.SEED,
    )


configs = {}
configs["P4_BRENT_SEASONAL_D1_CENT"] = entry(
    "BRENT",
    hist("BRENT")[lambda d: d.ts < H].reset_index(drop=True),
    "REOPENED_ENERGY_SEASONALITY",
    {"exit_mode": "signal", "mode": "driving_seasonal"},
    0.2504,
    20,
    "HistData BRENT D1 (development protocol source)",
)
configs["SENSITIVITY_P4_BRENT_SEASONAL_D1_CENT_EXNESS"] = entry(
    "BRENT",
    exness("BRENT")[lambda d: d.ts < H].reset_index(drop=True),
    "REOPENED_ENERGY_SEASONALITY",
    {"exit_mode": "signal", "mode": "driving_seasonal"},
    None,
    None,
    "Exness UKOIL D1, weekend bars removed (sensitivity only)",
)
wt = exness("WTI")
configs["SENSITIVITY_WTI_T09_D1_CENT_EXNESS_NOT_REGISTERED"] = entry(
    "WTI",
    wt[wt.ts < H].reset_index(drop=True),
    "T09_DONCHIAN",
    {"channels": [10, 20, 40, 60], "exit_mode": "fixed_2p5r"},
    None,
    None,
    "Exness USOIL D1, weekend bars removed (WTI failed pre-declared rule; not registered)",
)

payload = {
    "schema_version": "1.0",
    "status": "COMPUTED ONLY - not committed (governance hold on commits/pushes)",
    "generated_at_utc": datetime.now(UTC).isoformat(),
    "development_cutoff": "2024-12-31T23:59:59Z",
    "holdout_used": False,
    "bootstrap": {
        "method": "moving_block_bootstrap",
        "block_len_days": 5,
        "n_boot": 10000,
        "seed": 20261225,
    },
    "generator": {
        "script": "research/exness-crosscheck/build_p4_forecasts.py",
        "method_source": "research/live/scripts/build_shadow_forecasts.py helpers",
    },
    "configs": configs,
}
(OUT / "shadow_candidates_p4_forecast.json").write_text(
    json.dumps(payload, indent=2, default=str) + "\n"
)
for cid, c in configs.items():
    s = c["oos_summary"]
    print(
        cid,
        "window",
        c["oos_window"]["start"][:10],
        c["oos_window"]["end"][:10],
        "sharpe rep/repro",
        s.get("reported_dev_oos_sharpe"),
        s.get("reproduced_dev_oos_sharpe"),
        "trades",
        s.get("reproduced_trades"),
        "daily ret%",
        s["daily_total_return_pct"],
        "dd%",
        s["daily_max_dd_pct"],
    )
    for h in ("30d", "60d", "90d"):
        hh = c["horizons"][h]
        print(
            "   ",
            h,
            "ret p05/p50/p95",
            hh["return_pct"]["p05"],
            hh["return_pct"]["p50"],
            hh["return_pct"]["p95"],
            "dd p50/p95",
            hh["max_dd_pct"]["p50"],
            hh["max_dd_pct"]["p95"],
            "trades p05/p50/p95",
            hh["trade_count"]["p05"],
            hh["trade_count"]["p50"],
            hh["trade_count"]["p95"],
        )
