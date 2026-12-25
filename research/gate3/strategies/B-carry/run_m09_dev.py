"""Gate 3 Specialist B — M09 Commodity Carry/Basis (WTI & Brent) Development Walk-Forward.

Uses EIA WTI futures curve C1-C4 (ends 2024-04-05) lagged by 1 trading day.
Development window: 2010-11-15 to 2024-04-05.
Also checks correlation of (FRED_WTI_SPOT - Yahoo CL=F) / Yahoo CL=F proxy with EIA C1-C2.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    BuyAndHoldStrategy,
    CostConfig,
    EquityPoint,
    FlatCashStrategy,
    ResearchOverrides,
    SwapRateConfig,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    ValidationConfig,
    bootstrap_sharpe_ci,
    deflated_sharpe_ratio,
    hansens_spa_test,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    whites_reality_check,
)
from apexbt.metrics import compute_metrics, equity_returns
from carry_engine import (
    DATA_ROOT,
    PROFILES_DIR,
    EIACurveLookup,
    run_cost_sensitivity_tv,
    run_walk_forward_tv,
)
from strategies import M09OilBasisCarry

OUT_DIR = Path(__file__).resolve().parent
PROFILES = {
    "cent": str(PROFILES_DIR / "exness-standard-cent.json"),
    "standard": str(PROFILES_DIR / "exness-standard.json"),
}
DEV_START = pd.Timestamp("2010-11-15", tz="UTC")
EIA_END = pd.Timestamp("2024-04-06", tz="UTC")


def make_oil_bt_config(
    oil_markup: float = 0.015, spread_mult: float = 1.0
) -> BacktestConfig:
    swaps = {
        "WTI": SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=oil_markup,
        ),
        "BRENT": SwapRateConfig(
            mode="rate_diff",
            base_rate_annual=0.0,
            quote_rate_annual=0.0,
            broker_markup_annual=oil_markup,
        ),
    }
    return BacktestConfig(
        timeframe="D1",
        bars_per_year=252.0,
        costs=CostConfig(spread_stress_mult=spread_mult, swaps=swaps),
    )


def stitch_wf_oos(wf_folds: list[Any], bars_per_year: float = 252.0) -> dict[str, Any]:
    stitched_ec: list[EquityPoint] = []
    all_trades = []
    all_skipped = []
    cum_scale = 1.0
    for f in wf_folds:
        res = f.oos_result
        ec: list[EquityPoint] = res.equity_curve
        if ec:
            init_eq = float(ec[0].equity_usd) if ec[0].equity_usd > 0 else 500.0
            factor = (500.0 * cum_scale) / init_eq
            for p in ec:
                stitched_ec.append(
                    EquityPoint(
                        ts=p.ts,
                        balance_usd=p.balance_usd * factor,
                        equity_usd=p.equity_usd * factor,
                        open_positions=p.open_positions,
                        open_risk_usd=p.open_risk_usd * factor,
                        daily_dd_pct=p.daily_dd_pct,
                        halted=p.halted,
                    )
                )
            cum_scale = stitched_ec[-1].equity_usd / 500.0
        all_trades.extend(res.trades)
        all_skipped.extend(res.skipped)
    metrics = compute_metrics(
        stitched_ec,
        all_trades,
        all_skipped,
        initial_equity=500.0,
        bars_per_year=bars_per_year,
    )
    mc = monte_carlo_trade_resampling(
        all_trades, initial_equity=500.0, n_iter=1000, seed=42
    )
    rets = equity_returns(stitched_ec)
    bci = bootstrap_sharpe_ci(rets, bars_per_year=bars_per_year, n_boot=500, seed=42)
    return {
        "metrics": metrics,
        "total_swap_usd": sum(t.swap_usd for t in all_trades),
        "total_gross_usd": sum(t.gross_pnl_usd for t in all_trades),
        "total_net_usd": sum(t.net_pnl_usd for t in all_trades),
        "skips": dict(Counter(s.reason.value for s in all_skipped)),
        "mc_dd_p95": mc.max_dd_p95,
        "sharpe_ci": [bci.ci_low, bci.ci_high],
        "equity_curve": stitched_ec,
        "trades": all_trades,
    }


def align_returns(
    ec_a: list[EquityPoint], ec_b: list[EquityPoint]
) -> tuple[np.ndarray, np.ndarray]:
    sa = (
        pd.Series(
            [p.equity_usd for p in ec_a], index=pd.DatetimeIndex([p.ts for p in ec_a])
        )
        .pct_change()
        .dropna()
    )
    sb = (
        pd.Series(
            [p.equity_usd for p in ec_b], index=pd.DatetimeIndex([p.ts for p in ec_b])
        )
        .pct_change()
        .dropna()
    )
    sa = sa[~sa.index.duplicated(keep="last")]
    sb = sb[~sb.index.duplicated(keep="last")]
    idx = sa.index.intersection(sb.index)
    return sa.loc[idx].to_numpy(dtype=np.float64), sb.loc[idx].to_numpy(
        dtype=np.float64
    )


def check_proxy_correlation() -> dict[str, Any]:
    eia = pd.read_parquet(DATA_ROOT / "parquet" / "macro" / "WTI_CURVE_EIA.parquet")
    eia["date"] = pd.to_datetime(eia["date"]).dt.normalize()
    eia["eia_slope_12_pct"] = (eia["c1"] - eia["c2"]) / eia["c1"] * 100.0

    spot = pd.read_parquet(DATA_ROOT / "parquet" / "macro" / "FRED_WTI_SPOT.parquet")
    spot["date"] = pd.to_datetime(spot["date"]).dt.normalize()
    spot = spot.rename(columns={"value": "spot"})

    y_wti = pd.read_parquet(DATA_ROOT / "parquet" / "yahoo" / "WTI" / "WTI_D1.parquet")
    y_wti["date"] = pd.to_datetime(y_wti["date"]).dt.normalize()
    y_wti = y_wti[y_wti["close"] > 0][["date", "close"]].rename(
        columns={"close": "clf"}
    )

    m = (
        eia[["date", "eia_slope_12_pct"]]
        .merge(spot, on="date")
        .merge(y_wti, on="date")
        .dropna()
    )
    m = m[(m["date"] >= "2010-11-15") & (m["date"] <= "2024-04-05")]
    m["proxy_basis_pct"] = (m["spot"] - m["clf"]) / m["clf"] * 100.0
    corr = float(m["eia_slope_12_pct"].corr(m["proxy_basis_pct"]))
    sign_agree = float(
        ((m["eia_slope_12_pct"] > 0) == (m["proxy_basis_pct"] > 0)).mean()
    )
    return {
        "n_days": int(len(m)),
        "pearson_corr": round(corr, 4),
        "sign_agreement": round(sign_agree, 4),
        "note": "Spot-vs-CL=F proxy compares physical Cushing spot to front-month futures; EIA C1-C2 is front-vs-second-month roll.",
    }


def main() -> None:
    t0 = time.time()
    curve = EIACurveLookup()
    ledger_path = OUT_DIR / "trials_m09.jsonl"
    if ledger_path.exists():
        ledger_path.unlink()
    ledger = TrialsLedger(ledger_path)

    raw_oil = load_universe(["WTI", "BRENT"], "D1")
    dev_oil = {
        s: df[(df["ts"] >= DEV_START) & (df["ts"] < EIA_END)].reset_index(drop=True)
        for s, df in raw_oil.items()
    }

    m09_grid = {
        "curve_leg": ["c1_c2", "c1_c4"],
        "min_slope_pct": [0.0, 0.3, 0.75],
        "direction_mode": ["both", "long_only"],
        "stop_atr_mult": [1.5, 2.0],
        "rebalance_every_bars": [21],
    }

    val_oil = ValidationConfig(
        holdout_start_utc=None,
        wf_mode="rolling",
        is_bars=756,
        oos_bars=378,
        step_bars=378,
        selection_metric="sharpe",
    )

    out: dict[str, Any] = {
        "proxy_check": check_proxy_correlation(),
        "m09_d1": {},
        "benchmarks_d1": {},
    }
    print("Proxy check (FRED WTI Spot - Yahoo CL=F vs EIA C1-C2):", out["proxy_check"])

    eng_factory = lambda prof, cfg: BacktestEngine(profile=prof, config=cfg)

    for pname, ppath in PROFILES.items():
        print(f"\n=== M09 PROFILE: {pname} (WTI + BRENT D1, 2010-11..2024-04) ===")
        profile = load_profile(
            ppath, overrides=ResearchOverrides(volume_step_fallback=0.01)
        )
        bt_cfg = make_oil_bt_config(oil_markup=0.015, spread_mult=1.0)

        wf = run_walk_forward_tv(
            data=dev_oil,
            profile=profile,
            bt_config=bt_cfg,
            val_config=val_oil,
            strategy_builder=lambda p: M09OilBasisCarry(
                curve,
                curve_leg=str(p["curve_leg"]),
                min_slope_pct=float(p["min_slope_pct"]),
                direction_mode=str(p["direction_mode"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
            ),
            param_grid=m09_grid,
            engine_factory=eng_factory,
            ledger=ledger,
            min_is_trades=3,
        )
        st = stitch_wf_oos(wf.folds, bars_per_year=252.0)
        folds = [
            {
                "fold": f.fold_idx,
                "oos": f"{f.oos_start[:10]}..{f.oos_end[:10]}",
                "params": f.selected_params,
                "is_sharpe": round(f.is_metric, 3)
                if np.isfinite(f.is_metric)
                else None,
                "oos_sharpe": round(float(f.oos_result.metrics.get("sharpe", 0.0)), 3),
                "oos_ret": round(
                    float(f.oos_result.metrics.get("total_return", 0.0)), 4
                ),
                "oos_trades": int(f.oos_result.metrics.get("trade_count", 0)),
            }
            for f in wf.folds
        ]
        modal_p = json.loads(
            Counter(
                json.dumps(f.selected_params, sort_keys=True) for f in wf.folds
            ).most_common(1)[0][0]
        )

        oos_t0 = pd.Timestamp(wf.folds[0].oos_start)
        oos_t1 = pd.Timestamp(wf.folds[-1].oos_end)
        oos_data = {
            s: df[(df["ts"] >= oos_t0) & (df["ts"] <= oos_t1)].reset_index(drop=True)
            for s, df in dev_oil.items()
        }

        eng = BacktestEngine(profile=profile, config=bt_cfg)
        b_t01 = eng.run(
            oos_data,
            T01TSMOMStrategy(
                lookback_bars=60, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            run_id=f"m09_t01_{pname}",
        )
        b_t03 = eng.run(
            oos_data,
            T03HistoricalMeanStrategy(
                min_history_bars=252, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            run_id=f"m09_t03_{pname}",
        )
        b_bh = eng.run(oos_data, BuyAndHoldStrategy(), run_id=f"m09_bh_{pname}")
        b_flat = eng.run(oos_data, FlatCashStrategy(), run_id=f"m09_flat_{pname}")

        out["benchmarks_d1"][pname] = {
            "oos_window": f"{oos_t0.date()}..{oos_t1.date()}",
            "T01_lb60": b_t01.metrics,
            "T03_hist_mean": b_t03.metrics,
            "BuyAndHold": b_bh.metrics,
            "FlatCash": b_flat.metrics,
        }

        ec = st["equity_curve"]
        rets = equity_returns(ec)
        dsr = deflated_sharpe_ratio(
            observed_sr=float(st["metrics"]["sharpe"]),
            n_trials=max(1, ledger.count()),
            n_obs=max(2, len(rets)),
            skew=float(st["metrics"].get("skewness", 0.0)),
            excess_kurtosis=float(st["metrics"].get("excess_kurtosis", 0.0)),
            annualized=True,
            bars_per_year=252.0,
        )
        r_s, r_b1 = align_returns(ec, b_t01.equity_curve)
        rc_t01 = whites_reality_check(r_s, r_b1, n_boot=500, seed=42)
        spa_t01 = hansens_spa_test(r_s, r_b1, n_boot=500, seed=42)

        r_s2, r_bh = align_returns(ec, b_bh.equity_curve)
        spa_bh = hansens_spa_test(r_s2, r_bh, n_boot=500, seed=42)

        strat_fn = lambda m=modal_p: M09OilBasisCarry(
            curve,
            curve_leg=str(m["curve_leg"]),
            min_slope_pct=float(m["min_slope_pct"]),
            direction_mode=str(m["direction_mode"]),
            stop_atr_mult=float(m["stop_atr_mult"]),
            rebalance_every_bars=int(m["rebalance_every_bars"]),
        )
        cs = run_cost_sensitivity_tv(
            data=oos_data,
            profile=profile,
            bt_config=bt_cfg,
            strategy_factory=strat_fn,
            engine_factory=eng_factory,
            multipliers=(1.0, 1.5, 2.0),
            ledger=ledger,
        )
        cost_sens = {
            str(k): {
                "sharpe": v.metrics["sharpe"],
                "cagr": v.metrics["cagr"],
                "max_dd": v.metrics["max_drawdown"],
                "trade_count": v.metrics["trade_count"],
            }
            for k, v in cs.items()
        }

        markup_sens = {}
        for mk in (0.0, 0.015, 0.030):
            r_mk = BacktestEngine(
                profile=profile, config=make_oil_bt_config(oil_markup=mk)
            ).run(oos_data, strat_fn(), run_id=f"m09_{pname}_mk{mk}")
            ledger.record(r_mk, split="sensitivity", bars_per_year=252.0)
            markup_sens[f"{mk * 100:.1f}%"] = {
                "sharpe": r_mk.metrics["sharpe"],
                "cagr": r_mk.metrics["cagr"],
                "max_dd": r_mk.metrics["max_drawdown"],
                "trade_count": r_mk.metrics["trade_count"],
                "swap_usd": sum(t.swap_usd for t in r_mk.trades),
            }

        out["m09_d1"][pname] = {
            "wf_folds": folds,
            "modal_params": modal_p,
            "stitched_oos": {
                k: v for k, v in st.items() if k not in ("equity_curve", "trades")
            },
            "dsr": {
                "dsr": dsr.dsr,
                "observed_sr": dsr.observed_sr,
                "expected_max_sr": dsr.expected_max_sr,
                "n_trials": dsr.n_trials,
            },
            "vs_T01": {"rc_p": rc_t01.p_value, "spa_p": spa_t01.p_consistent},
            "vs_BuyAndHold": {"spa_p": spa_bh.p_consistent},
            "cost_sensitivity": cost_sens,
            "markup_sensitivity": markup_sens,
        }
        m = st["metrics"]
        print(
            f"  M09 [{pname}]: OOS Sharpe={m['sharpe']:.3f} CAGR={m['cagr'] * 100:.2f}% MaxDD={m['max_drawdown'] * 100:.2f}% "
            f"Trades={m['trade_count']} Skips={st['skips']} DSR={dsr.dsr:.3f} SPA_vs_T01={spa_t01.p_consistent:.3f} modal={modal_p}"
        )
        print(
            f"  BENCH [{pname}]: T01 Sharpe={b_t01.metrics['sharpe']:.3f} Tr={b_t01.metrics['trade_count']} | "
            f"T03 Sharpe={b_t03.metrics['sharpe']:.3f} | B&H Sharpe={b_bh.metrics['sharpe']:.3f}"
        )

    out["total_trials_logged"] = ledger.count()
    out["runtime_sec"] = round(time.time() - t0, 1)
    (OUT_DIR / "results_m09_dev.json").write_text(
        json.dumps(out, indent=2, default=str)
    )
    print(
        f"\nSaved results_m09_dev.json (trials={out['total_trials_logged']}, elapsed={out['runtime_sec']}s)"
    )


if __name__ == "__main__":
    main()
