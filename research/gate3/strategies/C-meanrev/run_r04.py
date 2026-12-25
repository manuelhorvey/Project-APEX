"""Gate 3 Specialist C — R04 FX Cointegration Pairs development evaluation."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
from apexbt import (
    BacktestEngine,
    TrialsLedger,
    ValidationConfig,
    load_universe,
    run_cost_sensitivity,
    run_parameter_sensitivity,
    run_walk_forward,
)
from common import (
    BARS_PER_YEAR,
    HOLDOUT_START_UTC,
    OUT_DIR,
    R04_OFFERED_PAIRS,
    load_exness_profiles,
    load_fx_with_spreads,
    make_bt_config,
    save_json,
)
from eval_utils import (
    compute_stat_tests,
    eval_benchmarks_on_wf_folds,
    most_common_params,
    stitch_wf_oos,
)
from strategies import R04FXCointegrationPairsStrategy, engle_granger_adf1

PAIRS = [(a, b) for a, b, _ in R04_OFFERED_PAIRS]
PAIR_SYMS = sorted({s for pair in PAIRS for s in pair})

HORIZON_CFG: dict[str, dict[str, Any]] = {
    "D1": {
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 504,
        "oos_bars": 126,
        "step_bars": 126,
        "max_hold_bars": 30,
        "recalc_every": 1,
        "param_grid": {
            "coint_window": [120, 250],
            "z_entry": [2.0, 2.5],
            "adf_crit": [-3.04, -3.34],
        },
    },
    "H4": {
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 2000,
        "oos_bars": 500,
        "step_bars": 500,
        "max_hold_bars": 60,
        "recalc_every": 6,
        "param_grid": {
            "coint_window": [200, 400],
            "z_entry": [2.0, 2.5],
            "adf_crit": [-3.04, -3.34],
        },
    },
    "H1": {
        "start_utc": "2018-01-01T00:00:00Z",
        "is_bars": 4000,
        "oos_bars": 1000,
        "step_bars": 1000,
        "max_hold_bars": 120,
        "recalc_every": 24,
        "param_grid": {
            "coint_window": [300, 600],
            "z_entry": [2.0, 2.5],
            "adf_crit": [-3.04, -3.34],
        },
    },
}


def measure_tracking_error(
    strat: R04FXCointegrationPairsStrategy,
    res: Any,
    profile: Any,
) -> dict[str, Any]:
    """Measure hedge-ratio rounding tracking error and orphan single-leg rate."""
    trades_by_tag: dict[str, Any] = {}
    for t in res.trades:
        if t.tag:
            trades_by_tag[t.tag] = t

    paired = 0
    orphans = 0
    both_skipped = 0
    rel_errors: list[float] = []
    min_lot_clamped = 0

    for entry in strat.entry_log:
        tid = entry["tag_id"]
        ta = trades_by_tag.get(f"{tid}_A")
        tb = trades_by_tag.get(f"{tid}_B")
        if ta is not None and tb is not None:
            paired += 1
            sym_a, sym_b = entry["pair"].split("/")
            beta = abs(float(entry["beta"]))
            # Ideal continuous lot ratio to dollar-neutralize log(A) - beta*log(B):
            # Notional_B / Notional_A = |beta|  =>  lots_B / lots_A = |beta| * (contract_A * P_A_usd) / (contract_B * P_B_usd)
            # Since both FX pairs have same contract_size on a profile, ratio simplifies to |beta| * (P_A_base_usd / P_B_base_usd)
            # Approximate notional per lot via entry_price * (initial_risk_usd / (abs(entry-stop)*lots))
            val_a = ta.initial_risk_usd / max(
                1e-12, abs(ta.entry_price - ta.stop_price) * ta.lots
            )
            val_b = tb.initial_risk_usd / max(
                1e-12, abs(tb.entry_price - tb.stop_price) * tb.lots
            )
            notional_a_per_lot = val_a * ta.entry_price
            notional_b_per_lot = val_b * tb.entry_price
            ideal_lot_ratio = beta * (
                notional_a_per_lot / max(1e-12, notional_b_per_lot)
            )
            actual_lot_ratio = tb.lots / max(1e-12, ta.lots)
            rel_err = abs(actual_lot_ratio - ideal_lot_ratio) / max(
                1e-12, ideal_lot_ratio
            )
            rel_errors.append(rel_err)
            if ta.lots <= 0.011 or tb.lots <= 0.011:
                min_lot_clamped += 1
        elif (ta is not None) ^ (tb is not None):
            orphans += 1
        else:
            both_skipped += 1

    total = len(strat.entry_log)
    return {
        "total_pair_signals": total,
        "paired_filled": paired,
        "orphan_single_leg": orphans,
        "both_skipped": both_skipped,
        "orphan_rate_pct": round(100.0 * orphans / max(1, paired + orphans), 2),
        "min_lot_clamped_pairs": min_lot_clamped,
        "hedge_ratio_rel_err_median_pct": round(100.0 * float(np.median(rel_errors)), 2)
        if rel_errors
        else None,
        "hedge_ratio_rel_err_p95_pct": round(
            100.0 * float(np.percentile(rel_errors, 95)), 2
        )
        if rel_errors
        else None,
    }


def unoffered_pairs_diagnostic() -> dict[str, Any]:
    """Diagnostic on AUDCAD/NZDCAD and EURCHF/USDCHF (HistData only; NOT_OFFERED on Exness profiles)."""
    diag: dict[str, Any] = {}
    for sym_a, sym_b in [("AUDCAD", "NZDCAD"), ("EURCHF", "USDCHF")]:
        u = load_universe(
            [sym_a, sym_b],
            "D1",
            start_utc="2015-01-01T00:00:00Z",
            end_utc="2024-12-31T23:59:59Z",
        )
        dfa = u[sym_a].set_index("ts")["close"]
        dfb = u[sym_b].set_index("ts")["close"]
        joined = pd.concat([dfa, dfb], axis=1, join="inner").dropna()
        la = np.log(joined.iloc[:, 0].to_numpy())
        lb = np.log(joined.iloc[:, 1].to_numpy())
        w = 250
        n_coint_5 = 0
        n_coint_10 = 0
        betas: list[float] = []
        n_win = max(0, len(la) - w)
        for i in range(w, len(la)):
            _, beta, adf_t, _, _ = engle_granger_adf1(la[i - w : i], lb[i - w : i])
            if adf_t <= -3.34:
                n_coint_5 += 1
                betas.append(beta)
            if adf_t <= -3.04:
                n_coint_10 += 1
        diag[f"{sym_a}/{sym_b}"] = {
            "broker_status": "NOT_OFFERED on Exness Standard & Cent profiles (fail-closed)",
            "d1_dev_windows": n_win,
            "coint_5pct_pct": round(100.0 * n_coint_5 / max(1, n_win), 2),
            "coint_10pct_pct": round(100.0 * n_coint_10 / max(1, n_win), 2),
            "median_beta_when_coint5": round(float(np.median(betas)), 3)
            if betas
            else None,
        }
    return diag


def main() -> None:
    t_start = time.time()
    profiles = load_exness_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials.jsonl")
    all_out: dict[str, Any] = {
        "candidate": "R04_FX_COINT_PAIRS",
        "pairs_offered": R04_OFFERED_PAIRS,
        "unoffered_pairs_diagnostic": unoffered_pairs_diagnostic(),
        "runs": {},
    }

    for tf, hcfg in HORIZON_CFG.items():
        print(f"\n=== R04 Horizon {tf} ===")
        data, spread_audit = load_fx_with_spreads(
            PAIR_SYMS, tf, start_utc=hcfg["start_utc"], end_utc="2024-12-31T23:59:59Z"
        )
        all_out["runs"][tf] = {"spread_audit": spread_audit, "profiles": {}}

        for pname, profile in profiles.items():
            t0 = time.time()
            bt_cfg = make_bt_config(tf, PAIR_SYMS)
            val_cfg = ValidationConfig(
                holdout_start_utc=HOLDOUT_START_UTC,
                wf_mode="rolling",
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                selection_metric="sharpe",
            )

            def _builder(p: dict[str, Any]) -> R04FXCointegrationPairsStrategy:
                return R04FXCointegrationPairsStrategy(
                    pairs=PAIRS,
                    coint_window=int(p["coint_window"]),
                    z_entry=float(p["z_entry"]),
                    adf_crit=float(p["adf_crit"]),
                    max_hold_bars=hcfg["max_hold_bars"],
                    recalc_every=hcfg["recalc_every"],
                )

            wf = run_walk_forward(
                data=data,
                profile=profile,
                bt_config=bt_cfg,
                val_config=val_cfg,
                strategy_builder=_builder,
                param_grid=hcfg["param_grid"],
                ledger=ledger,
            )

            stitched = stitch_wf_oos(
                wf, initial_equity=500.0, bars_per_year=BARS_PER_YEAR[tf]
            )
            bench = eval_benchmarks_on_wf_folds(wf, data, profile, bt_cfg, tf)
            n_trials = len(ledger.records)
            stats = compute_stat_tests(
                stitched["_oos_rets"],
                bench,
                stitched["oos_metrics"],
                n_trials_total=n_trials,
                bars_per_year=BARS_PER_YEAR[tf],
            )

            # Modal params for cost stress, parameter sensitivity, and tracking-error audit
            modal_p = most_common_params(wf) or {
                "coint_window": hcfg["param_grid"]["coint_window"][0],
                "z_entry": hcfg["param_grid"]["z_entry"][0],
                "adf_crit": hcfg["param_grid"]["adf_crit"][0],
            }

            # Full dev tracking-error audit on modal config
            te_strat = _builder(modal_p)
            te_res = BacktestEngine(profile, bt_cfg).run(data, te_strat)
            te_audit = measure_tracking_error(te_strat, te_res, profile)

            # Cost sensitivity (1.0x, 1.5x, 2.0x) on dev data
            cost_res = run_cost_sensitivity(
                data=data,
                profile=profile,
                bt_config=bt_cfg,
                strategy_factory=lambda: _builder(modal_p),
                multipliers=(1.0, 1.5, 2.0),
                ledger=ledger,
            )
            cost_summary = {
                f"{m:.1f}x": {
                    "sharpe": round(float(r.metrics.get("sharpe", 0.0)), 4),
                    "total_return": round(float(r.metrics.get("total_return", 0.0)), 6),
                    "max_dd": round(float(r.metrics.get("max_drawdown", 0.0)), 6),
                    "trades": int(r.metrics.get("trade_count", 0)),
                    "cost_usd": round(
                        sum(
                            t.spread_slippage_cost_usd + t.commission_usd
                            for t in r.trades
                        ),
                        4,
                    ),
                    "swap_usd": round(sum(t.swap_usd for t in r.trades), 4),
                }
                for m, r in cost_res.items()
            }

            # Parameter sensitivity across all 8 pre-declared configs on dev data
            ps_res = run_parameter_sensitivity(
                data=data,
                profile=profile,
                bt_config=bt_cfg,
                strategy_builder=_builder,
                param_grid=hcfg["param_grid"],
                ledger=ledger,
            )
            ps_summary = [
                {
                    "params": r.params,
                    "sharpe": round(float(r.metrics.get("sharpe", 0.0)), 4),
                    "total_return": round(float(r.metrics.get("total_return", 0.0)), 6),
                    "max_dd": round(float(r.metrics.get("max_drawdown", 0.0)), 6),
                    "trades": int(r.metrics.get("trade_count", 0)),
                    "skipped": len(r.skipped),
                }
                for r in ps_res
            ]

            # Clean non-serializable arrays
            stitched_clean = {
                k: v for k, v in stitched.items() if not k.startswith("_")
            }
            all_out["runs"][tf]["profiles"][pname] = {
                "modal_params": modal_p,
                "walk_forward_oos": stitched_clean,
                "stat_tests": stats,
                "tracking_error_audit": te_audit,
                "cost_sensitivity_dev": cost_summary,
                "param_sensitivity_dev": ps_summary,
            }

            om = stitched_clean["oos_metrics"]
            print(
                f"  [{pname}] ({time.time() - t0:.1f}s) OOS Sharpe={om['sharpe']:.3f}, "
                f"CAGR={om['cagr']:.2%}, DD={om['max_drawdown']:.2%}, Trades={om['trade_count']}, "
                f"Skipped={stitched_clean['total_skipped']}, Swap={om['swap_usd']:.2f}$, "
                f"DSR={stats['dsr']['dsr']:.3f}, "
                f"TrackingErrMed={te_audit['hedge_ratio_rel_err_median_pct']}%, Orphans={te_audit['orphan_single_leg']}"
            )
            save_json(OUT_DIR / "results_r04_dev.json", all_out)

    print(
        f"\nR04 completed in {time.time() - t_start:.1f}s. Total ledger trials: {len(ledger.records)}"
    )


if __name__ == "__main__":
    main()
