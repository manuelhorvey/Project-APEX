"""Gate 3 Specialist B — M03(a) & M03(b) Development Walk-Forward, Benchmarks, Cost & Markup Sensitivity.

STRICTLY DEVELOPMENT ONLY (<= 2024-12-31). Holdout (>= 2025-01-01) is locked and never touched here.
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
    BuyAndHoldStrategy,
    EquityPoint,
    FlatCashStrategy,
    ResearchOverrides,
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
    PROFILES_DIR,
    CarryRateLookup,
    TimeVaryingSwapBacktestEngine,
    run_cost_sensitivity_tv,
    run_walk_forward_tv,
)
from strategies import M03aCarryTiltT01, M03bConcentratedCarry

OUT_DIR = Path(__file__).resolve().parent
PROFILES = {
    "cent": str(PROFILES_DIR / "exness-standard-cent.json"),
    "standard": str(PROFILES_DIR / "exness-standard.json"),
}
FX15 = [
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
]
FX6_INTRA = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURGBP", "AUDJPY"]
DEV_START = pd.Timestamp("2008-01-01", tz="UTC")
HOLDOUT_START = "2025-01-01T00:00:00Z"
HOLDOUT_TS = pd.Timestamp(HOLDOUT_START)


def stitch_wf_oos(wf_folds: list[Any], bars_per_year: float = 252.0) -> dict[str, Any]:
    """Stitch non-overlapping OOS folds into a single continuous EquityPoint list and trade list."""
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
    total_swap = sum(t.swap_usd for t in all_trades)
    total_gross = sum(t.gross_pnl_usd for t in all_trades)
    total_net = sum(t.net_pnl_usd for t in all_trades)
    skips = dict(Counter(s.reason.value for s in all_skipped))
    mc = monte_carlo_trade_resampling(
        all_trades, initial_equity=500.0, n_iter=1000, seed=42
    )
    eq_rets = equity_returns(stitched_ec)
    bci = bootstrap_sharpe_ci(eq_rets, bars_per_year=bars_per_year, n_boot=500, seed=42)
    return {
        "metrics": metrics,
        "total_swap_usd": total_swap,
        "total_gross_usd": total_gross,
        "total_net_usd": total_net,
        "skips": skips,
        "mc_dd_p95": mc.max_dd_p95,
        "mc_dd_p50": mc.max_dd_p50,
        "mc_prob_loss": mc.prob_loss,
        "sharpe_ci": [bci.ci_low, bci.ci_high],
        "equity_curve": stitched_ec,
        "trades": all_trades,
    }


def summarize_result(res: Any, bars_per_year: float = 252.0) -> dict[str, Any]:
    skips = dict(Counter(s.reason.value for s in res.skipped))
    eq_rets = equity_returns(res.equity_curve)
    mc = monte_carlo_trade_resampling(
        res.trades, initial_equity=500.0, n_iter=1000, seed=42
    )
    bci = bootstrap_sharpe_ci(eq_rets, bars_per_year=bars_per_year, n_boot=500, seed=42)
    return {
        "metrics": res.metrics,
        "total_swap_usd": sum(t.swap_usd for t in res.trades),
        "total_gross_usd": sum(t.gross_pnl_usd for t in res.trades),
        "total_net_usd": sum(t.net_pnl_usd for t in res.trades),
        "skips": skips,
        "mc_dd_p95": mc.max_dd_p95,
        "sharpe_ci": [bci.ci_low, bci.ci_high],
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
    # Handle potential duplicate timestamps at fold boundaries
    sa = sa[~sa.index.duplicated(keep="last")]
    sb = sb[~sb.index.duplicated(keep="last")]
    idx = sa.index.intersection(sb.index)
    return sa.loc[idx].to_numpy(dtype=np.float64), sb.loc[idx].to_numpy(
        dtype=np.float64
    )


def main() -> None:
    t0 = time.time()
    carry = CarryRateLookup()
    ledger_path = OUT_DIR / "trials_m03.jsonl"
    if ledger_path.exists():
        ledger_path.unlink()
    ledger = TrialsLedger(ledger_path)

    print("Loading FX15 D1 data (dev <= 2024-12-31)...")
    raw_d1 = load_universe(FX15, "D1")
    dev_d1 = {
        sym: df[(df["ts"] >= DEV_START) & (df["ts"] < HOLDOUT_TS)].reset_index(
            drop=True
        )
        for sym, df in raw_d1.items()
    }

    m03a_grid = {
        "lookback_bars": [20, 60, 120],
        "rebalance_every_bars": [21],
        "stop_atr_mult": [1.5, 2.0],
        "min_carry_pct": [0.0, 0.5, -0.5],
    }
    m03b_grid = {
        "top_k": [1, 2],
        "min_carry_pct": [1.0, 1.5, 2.5],
        "rebalance_every_bars": [21, 63],
        "stop_atr_mult": [1.5, 2.5],
    }

    val_d1 = ValidationConfig(
        holdout_start_utc=HOLDOUT_START,
        wf_mode="rolling",
        is_bars=1008,
        oos_bars=504,
        step_bars=504,
        selection_metric="sharpe",
    )

    out: dict[str, Any] = {
        "m03a_d1": {},
        "m03b_d1": {},
        "benchmarks_d1": {},
        "m03a_h1": {},
    }

    for pname, ppath in PROFILES.items():
        print(f"\n=== PROFILE: {pname} (Swing D1) ===")
        profile = load_profile(
            ppath, overrides=ResearchOverrides(volume_step_fallback=0.01)
        )
        bt_cfg = BacktestConfig(timeframe="D1", bars_per_year=252.0)
        eng_factory = lambda prof, cfg, mk=0.015: TimeVaryingSwapBacktestEngine(
            profile=prof, config=cfg, carry_lookup=carry, broker_markup_annual=mk
        )

        # --- M03(a) Walk-Forward ---
        wf_a = run_walk_forward_tv(
            data=dev_d1,
            profile=profile,
            bt_config=bt_cfg,
            val_config=val_d1,
            strategy_builder=lambda p: M03aCarryTiltT01(
                carry,
                lookback_bars=int(p["lookback_bars"]),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
                min_carry_pct=float(p["min_carry_pct"]),
            ),
            param_grid=m03a_grid,
            engine_factory=eng_factory,
            ledger=ledger,
            min_is_trades=5,
        )
        st_a = stitch_wf_oos(wf_a.folds, bars_per_year=252.0)
        folds_a = [
            {
                "fold": f.fold_idx,
                "oos": f"{f.oos_start[:10]}..{f.oos_end[:10]}",
                "params": f.selected_params,
                "is_sharpe": round(f.is_metric, 3),
                "oos_sharpe": round(float(f.oos_result.metrics.get("sharpe", 0.0)), 3),
                "oos_ret": round(
                    float(f.oos_result.metrics.get("total_return", 0.0)), 4
                ),
                "oos_trades": int(f.oos_result.metrics.get("trade_count", 0)),
            }
            for f in wf_a.folds
        ]
        param_counts_a = Counter(
            json.dumps(f.selected_params, sort_keys=True) for f in wf_a.folds
        )
        modal_a = json.loads(param_counts_a.most_common(1)[0][0])

        # --- M03(b) Walk-Forward ---
        wf_b = run_walk_forward_tv(
            data=dev_d1,
            profile=profile,
            bt_config=bt_cfg,
            val_config=val_d1,
            strategy_builder=lambda p: M03bConcentratedCarry(
                carry,
                top_k=int(p["top_k"]),
                min_carry_pct=float(p["min_carry_pct"]),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
            ),
            param_grid=m03b_grid,
            engine_factory=eng_factory,
            ledger=ledger,
            min_is_trades=3,
        )
        st_b = stitch_wf_oos(wf_b.folds, bars_per_year=252.0)
        folds_b = [
            {
                "fold": f.fold_idx,
                "oos": f"{f.oos_start[:10]}..{f.oos_end[:10]}",
                "params": f.selected_params,
                "is_sharpe": round(f.is_metric, 3),
                "oos_sharpe": round(float(f.oos_result.metrics.get("sharpe", 0.0)), 3),
                "oos_ret": round(
                    float(f.oos_result.metrics.get("total_return", 0.0)), 4
                ),
                "oos_trades": int(f.oos_result.metrics.get("trade_count", 0)),
            }
            for f in wf_b.folds
        ]
        param_counts_b = Counter(
            json.dumps(f.selected_params, sort_keys=True) for f in wf_b.folds
        )
        modal_b = json.loads(param_counts_b.most_common(1)[0][0])

        # --- Benchmarks over exact OOS span ---
        oos_t0 = pd.Timestamp(wf_a.folds[0].oos_start)
        oos_t1 = pd.Timestamp(wf_a.folds[-1].oos_end)
        oos_span_data = {
            s: df[(df["ts"] >= oos_t0) & (df["ts"] <= oos_t1)].reset_index(drop=True)
            for s, df in dev_d1.items()
        }
        eng_base = eng_factory(profile, bt_cfg, 0.015)
        bench_t01 = eng_base.run(
            oos_span_data,
            T01TSMOMStrategy(
                lookback_bars=60, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            run_id=f"bench_t01_{pname}",
        )
        bench_t03 = eng_base.run(
            oos_span_data,
            T03HistoricalMeanStrategy(
                min_history_bars=252, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            run_id=f"bench_t03_{pname}",
        )
        bench_bh = eng_base.run(
            oos_span_data, BuyAndHoldStrategy(), run_id=f"bench_bh_{pname}"
        )
        bench_flat = eng_base.run(
            oos_span_data, FlatCashStrategy(), run_id=f"bench_flat_{pname}"
        )

        out["benchmarks_d1"][pname] = {
            "oos_window": f"{oos_t0.date()}..{oos_t1.date()}",
            "T01_lb60": summarize_result(bench_t01),
            "T03_hist_mean": summarize_result(bench_t03),
            "BuyAndHold": summarize_result(bench_bh),
            "FlatCash": summarize_result(bench_flat),
        }
        print(
            f"  BENCH [{pname}]: T01 Sharpe={bench_t01.metrics['sharpe']:.3f} CAGR={bench_t01.metrics['cagr'] * 100:.2f}% Tr={bench_t01.metrics['trade_count']} | "
            f"T03 Sharpe={bench_t03.metrics['sharpe']:.3f} Tr={bench_t03.metrics['trade_count']} | "
            f"B&H Sharpe={bench_bh.metrics['sharpe']:.3f} Tr={bench_bh.metrics['trade_count']}"
        )

        # --- DSR, White RC, Hansen SPA, Cost & Markup Sensitivity ---
        n_trials_now = max(1, ledger.count())
        for label, st_obj, modal_p, strat_fn in [
            (
                "m03a_d1",
                st_a,
                modal_a,
                lambda m=modal_a: M03aCarryTiltT01(
                    carry,
                    lookback_bars=int(m["lookback_bars"]),
                    rebalance_every_bars=21,
                    stop_atr_mult=float(m["stop_atr_mult"]),
                    min_carry_pct=float(m["min_carry_pct"]),
                ),
            ),
            (
                "m03b_d1",
                st_b,
                modal_b,
                lambda m=modal_b: M03bConcentratedCarry(
                    carry,
                    top_k=int(m["top_k"]),
                    min_carry_pct=float(m["min_carry_pct"]),
                    rebalance_every_bars=int(m["rebalance_every_bars"]),
                    stop_atr_mult=float(m["stop_atr_mult"]),
                ),
            ),
        ]:
            ec = st_obj["equity_curve"]
            rets = equity_returns(ec)
            dsr = deflated_sharpe_ratio(
                observed_sr=float(st_obj["metrics"]["sharpe"]),
                n_trials=n_trials_now,
                n_obs=max(2, len(rets)),
                skew=float(st_obj["metrics"].get("skewness", 0.0)),
                excess_kurtosis=float(st_obj["metrics"].get("excess_kurtosis", 0.0)),
                annualized=True,
                bars_per_year=252.0,
            )

            r_strat_t01, r_b_t01 = align_returns(ec, bench_t01.equity_curve)
            rc_t01 = whites_reality_check(r_strat_t01, r_b_t01, n_boot=500, seed=42)
            spa_t01 = hansens_spa_test(r_strat_t01, r_b_t01, n_boot=500, seed=42)

            r_strat_t03, r_b_t03 = align_returns(ec, bench_t03.equity_curve)
            rc_t03 = whites_reality_check(r_strat_t03, r_b_t03, n_boot=500, seed=42)
            spa_t03 = hansens_spa_test(r_strat_t03, r_b_t03, n_boot=500, seed=42)

            cs = run_cost_sensitivity_tv(
                data=oos_span_data,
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
                    "n_trades": v.metrics["trade_count"],
                    "swap_usd": sum(t.swap_usd for t in v.trades),
                }
                for k, v in cs.items()
            }

            markup_sens = {}
            for mk in (0.0, 0.015, 0.025, 0.035):
                eng_mk = eng_factory(profile, bt_cfg, mk)
                r_mk = eng_mk.run(
                    oos_span_data, strat_fn(), run_id=f"{label}_{pname}_mk{mk}"
                )
                ledger.record(r_mk, split="sensitivity", bars_per_year=252.0)
                markup_sens[f"{mk * 100:.1f}%"] = {
                    "sharpe": r_mk.metrics["sharpe"],
                    "cagr": r_mk.metrics["cagr"],
                    "max_dd": r_mk.metrics["max_drawdown"],
                    "n_trades": r_mk.metrics["trade_count"],
                    "swap_usd": sum(t.swap_usd for t in r_mk.trades),
                    "net_usd": sum(t.net_pnl_usd for t in r_mk.trades),
                }

            out[label][pname] = {
                "wf_folds": folds_a if label == "m03a_d1" else folds_b,
                "modal_params": modal_p,
                "stitched_oos": {
                    k: v
                    for k, v in st_obj.items()
                    if k not in ("equity_curve", "trades")
                },
                "dsr": {
                    "dsr": dsr.dsr,
                    "observed_sr": dsr.observed_sr,
                    "expected_max_sr": dsr.expected_max_sr,
                    "n_trials": dsr.n_trials,
                },
                "vs_T01": {"rc_p": rc_t01.p_value, "spa_p": spa_t01.p_consistent},
                "vs_T03": {"rc_p": rc_t03.p_value, "spa_p": spa_t03.p_consistent},
                "cost_sensitivity": cost_sens,
                "markup_sensitivity": markup_sens,
            }

            m = st_obj["metrics"]
            print(
                f"  {label.upper()} [{pname}]: OOS Sharpe={m['sharpe']:.3f} CAGR={m['cagr'] * 100:.2f}% "
                f"MaxDD={m['max_drawdown'] * 100:.2f}% Trades={m['trade_count']} Swap=${st_obj['total_swap_usd']:.2f} "
                f"DSR={dsr.dsr:.3f} SPA_vs_T01={spa_t01.p_consistent:.3f} modal={modal_p}"
            )

    # --- Intraday H1 test ---
    print("\n=== INTRADAY H1 CARRY FILTER TEST (2018-2024, 6 liquid FX pairs) ===")
    raw_h1 = load_universe(FX6_INTRA, "H1")
    h1_start = pd.Timestamp("2018-01-01", tz="UTC")
    dev_h1 = {
        sym: df[(df["ts"] >= h1_start) & (df["ts"] < HOLDOUT_TS)].reset_index(drop=True)
        for sym, df in raw_h1.items()
    }
    h1_grid = {
        "lookback_bars": [24, 120, 480],
        "rebalance_every_bars": [24],
        "stop_atr_mult": [1.5, 2.0],
        "min_carry_pct": [0.0, 0.5],
    }
    val_h1 = ValidationConfig(
        holdout_start_utc=HOLDOUT_START,
        wf_mode="rolling",
        is_bars=6000,
        oos_bars=3000,
        step_bars=3000,
        selection_metric="sharpe",
    )
    for pname, ppath in PROFILES.items():
        profile = load_profile(
            ppath, overrides=ResearchOverrides(volume_step_fallback=0.01)
        )
        bt_cfg_h1 = BacktestConfig(timeframe="H1", bars_per_year=252.0 * 24.0)
        eng_factory = lambda prof, cfg, mk=0.015: TimeVaryingSwapBacktestEngine(
            profile=prof, config=cfg, carry_lookup=carry, broker_markup_annual=mk
        )
        wf_h1 = run_walk_forward_tv(
            data=dev_h1,
            profile=profile,
            bt_config=bt_cfg_h1,
            val_config=val_h1,
            strategy_builder=lambda p: M03aCarryTiltT01(
                carry,
                lookback_bars=int(p["lookback_bars"]),
                rebalance_every_bars=int(p["rebalance_every_bars"]),
                stop_atr_mult=float(p["stop_atr_mult"]),
                min_carry_pct=float(p["min_carry_pct"]),
            ),
            param_grid=h1_grid,
            engine_factory=eng_factory,
            ledger=ledger,
            min_is_trades=5,
        )
        st_h1 = stitch_wf_oos(wf_h1.folds, bars_per_year=252.0 * 24.0)
        oos_t0 = pd.Timestamp(wf_h1.folds[0].oos_start)
        oos_t1 = pd.Timestamp(wf_h1.folds[-1].oos_end)
        oos_h1_data = {
            s: df[(df["ts"] >= oos_t0) & (df["ts"] <= oos_t1)].reset_index(drop=True)
            for s, df in dev_h1.items()
        }
        bench_h1_t01 = eng_factory(profile, bt_cfg_h1, 0.015).run(
            oos_h1_data,
            T01TSMOMStrategy(
                lookback_bars=120, rebalance_every_bars=24, stop_atr_mult=1.5
            ),
            run_id=f"bench_h1_t01_{pname}",
        )
        r_s, r_b = align_returns(st_h1["equity_curve"], bench_h1_t01.equity_curve)
        spa_h1 = hansens_spa_test(r_s, r_b, n_boot=500, seed=42)
        dsr_h1 = deflated_sharpe_ratio(
            observed_sr=float(st_h1["metrics"]["sharpe"]),
            n_trials=max(1, ledger.count()),
            n_obs=max(2, len(r_s)),
            skew=float(st_h1["metrics"].get("skewness", 0.0)),
            excess_kurtosis=float(st_h1["metrics"].get("excess_kurtosis", 0.0)),
            annualized=True,
            bars_per_year=252.0 * 24.0,
        )
        out["m03a_h1"][pname] = {
            "n_folds": len(wf_h1.folds),
            "oos_window": f"{oos_t0.date()}..{oos_t1.date()}",
            "stitched_oos": {
                k: v for k, v in st_h1.items() if k not in ("equity_curve", "trades")
            },
            "bench_T01_h1": summarize_result(bench_h1_t01, bars_per_year=252.0 * 24.0),
            "dsr": {
                "dsr": dsr_h1.dsr,
                "observed_sr": dsr_h1.observed_sr,
                "expected_max_sr": dsr_h1.expected_max_sr,
                "n_trials": dsr_h1.n_trials,
            },
            "spa_vs_T01_h1": spa_h1.p_consistent,
        }
        m = st_h1["metrics"]
        mb = bench_h1_t01.metrics
        print(
            f"  M03A H1 [{pname}]: OOS Sharpe={m['sharpe']:.3f} CAGR={m['cagr'] * 100:.2f}% MaxDD={m['max_drawdown'] * 100:.2f}% "
            f"Trades={m['trade_count']} | Bench T01 H1 Sharpe={mb['sharpe']:.3f} Trades={mb['trade_count']} | SPA={spa_h1.p_consistent:.3f}"
        )

    out["total_trials_logged"] = ledger.count()
    out["runtime_sec"] = round(time.time() - t0, 1)
    (OUT_DIR / "results_m03_dev.json").write_text(
        json.dumps(out, indent=2, default=str)
    )
    print(
        f"\nSaved results_m03_dev.json (total trials={out['total_trials_logged']}, elapsed={out['runtime_sec']}s)"
    )


if __name__ == "__main__":
    main()
