"""Gate 3 Specialist C — R09 Bollinger / Z-Score Single-Pair FX Reversion development evaluation."""

from __future__ import annotations

import time
from typing import Any

from apexbt import (
    BacktestEngine,
    TrialsLedger,
    ValidationConfig,
    run_cost_sensitivity,
    run_parameter_sensitivity,
    run_walk_forward,
)
from common import (
    BARS_PER_YEAR,
    EXNESS_FX_15,
    FX_MAJORS_7,
    HISTDATA_UNOFFERED_FX_13,
    HOLDOUT_START_UTC,
    OUT_DIR,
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
from strategies import R09BollingerFXReversionStrategy

PARAM_GRID: dict[str, list[Any]] = {
    "bb_window": [20, 40],
    "z_entry": [2.0, 2.5],
    "geom": ["mean_target", "ext_1p5", "atr_stop"],
}

HORIZON_CFG: dict[str, dict[str, Any]] = {
    "D1": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 504,
        "oos_bars": 126,
        "step_bars": 126,
    },
    "H4": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 2000,
        "oos_bars": 500,
        "step_bars": 500,
    },
    "H1": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2018-01-01T00:00:00Z",
        "is_bars": 6000,
        "oos_bars": 2000,
        "step_bars": 2000,
    },
    "M15": {
        "symbols": FX_MAJORS_7,
        "start_utc": "2022-01-01T00:00:00Z",
        "is_bars": 12000,
        "oos_bars": 4000,
        "step_bars": 4000,
    },
}


def main() -> None:
    t_start = time.time()
    profiles = load_exness_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials.jsonl")

    all_out: dict[str, Any] = {
        "candidate": "R09_BB_FX_REVERSION",
        "offered_fx_15": EXNESS_FX_15,
        "unoffered_fx_13_note": (
            f"13 of 28 HistData FX crosses ({', '.join(HISTDATA_UNOFFERED_FX_13)}) "
            "are not in the Exness Standard / Cent broker profiles and fail closed (NOT_OFFERED)."
        ),
        "runs": {},
    }

    for tf, hcfg in HORIZON_CFG.items():
        print(
            f"\n=== R09 Horizon {tf} ({len(hcfg['symbols'])} FX pairs) ===", flush=True
        )
        syms = hcfg["symbols"]
        data, spread_audit = load_fx_with_spreads(
            syms, tf, start_utc=hcfg["start_utc"], end_utc="2024-12-31T23:59:59Z"
        )
        all_out["runs"][tf] = {"spread_audit": spread_audit, "profiles": {}}

        for pname, profile in profiles.items():
            t0 = time.time()
            bt_cfg = make_bt_config(tf, syms)
            val_cfg = ValidationConfig(
                holdout_start_utc=HOLDOUT_START_UTC,
                wf_mode="rolling",
                is_bars=hcfg["is_bars"],
                oos_bars=hcfg["oos_bars"],
                step_bars=hcfg["step_bars"],
                selection_metric="sharpe",
            )

            def _builder(p: dict[str, Any]) -> R09BollingerFXReversionStrategy:
                return R09BollingerFXReversionStrategy(
                    bb_window=int(p["bb_window"]),
                    z_entry=float(p["z_entry"]),
                    geom=str(p["geom"]),
                )

            wf = run_walk_forward(
                data=data,
                profile=profile,
                bt_config=bt_cfg,
                val_config=val_cfg,
                strategy_builder=_builder,
                param_grid=PARAM_GRID,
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

            modal_p = most_common_params(wf) or {
                "bb_window": 20,
                "z_entry": 2.0,
                "geom": "atr_stop",
            }

            # Cost sensitivity (1.0x, 1.5x, 2.0x) on dev data for modal config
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

            # Full geometry comparison (12 compliant configs + 4 diagnostic unconstrained_z0 ablations)
            ps_res = run_parameter_sensitivity(
                data=data,
                profile=profile,
                bt_config=bt_cfg,
                strategy_builder=_builder,
                param_grid=PARAM_GRID,
                ledger=ledger,
            )
            ps_summary = [
                {
                    "params": r.params,
                    "sharpe": round(float(r.metrics.get("sharpe", 0.0)), 4),
                    "total_return": round(float(r.metrics.get("total_return", 0.0)), 6),
                    "max_dd": round(float(r.metrics.get("max_drawdown", 0.0)), 6),
                    "win_rate": round(float(r.metrics.get("win_rate", 0.0)), 4),
                    "profit_factor": round(
                        float(r.metrics.get("profit_factor", 0.0)), 4
                    ),
                    "trades": int(r.metrics.get("trade_count", 0)),
                    "skipped": len(r.skipped),
                    "gross_pnl_usd": round(sum(t.gross_pnl_usd for t in r.trades), 4),
                    "cost_usd": round(
                        sum(
                            t.spread_slippage_cost_usd + t.commission_usd
                            for t in r.trades
                        ),
                        4,
                    ),
                    "swap_usd": round(sum(t.swap_usd for t in r.trades), 4),
                    "net_pnl_usd": round(sum(t.net_pnl_usd for t in r.trades), 4),
                }
                for r in ps_res
            ]

            # Diagnostic ablation: unconstrained z=0 exit (non-compliant with 1:2.5 R:R; diagnostic only)
            ablation_rows: list[dict[str, Any]] = []
            eng = BacktestEngine(profile, bt_cfg)
            for bw in [20, 40]:
                for ze in [2.0, 2.5]:
                    s_ab = R09BollingerFXReversionStrategy(
                        bb_window=bw, z_entry=ze, geom="unconstrained_z0"
                    )
                    r_ab = eng.run(data, s_ab)
                    ablation_rows.append(
                        {
                            "params": s_ab.params(),
                            "sharpe": round(float(r_ab.metrics.get("sharpe", 0.0)), 4),
                            "total_return": round(
                                float(r_ab.metrics.get("total_return", 0.0)), 6
                            ),
                            "max_dd": round(
                                float(r_ab.metrics.get("max_drawdown", 0.0)), 6
                            ),
                            "win_rate": round(
                                float(r_ab.metrics.get("win_rate", 0.0)), 4
                            ),
                            "profit_factor": round(
                                float(r_ab.metrics.get("profit_factor", 0.0)), 4
                            ),
                            "trades": int(r_ab.metrics.get("trade_count", 0)),
                            "gross_pnl_usd": round(
                                sum(t.gross_pnl_usd for t in r_ab.trades), 4
                            ),
                            "cost_usd": round(
                                sum(
                                    t.spread_slippage_cost_usd + t.commission_usd
                                    for t in r_ab.trades
                                ),
                                4,
                            ),
                            "swap_usd": round(sum(t.swap_usd for t in r_ab.trades), 4),
                            "net_pnl_usd": round(
                                sum(t.net_pnl_usd for t in r_ab.trades), 4
                            ),
                        }
                    )

            stitched_clean = {
                k: v for k, v in stitched.items() if not k.startswith("_")
            }
            all_out["runs"][tf]["profiles"][pname] = {
                "modal_params": modal_p,
                "walk_forward_oos": stitched_clean,
                "stat_tests": stats,
                "cost_sensitivity_dev": cost_summary,
                "param_sensitivity_dev": ps_summary,
                "unconstrained_z0_diagnostic_ablation": ablation_rows,
            }

            om = stitched_clean["oos_metrics"]
            best_ab = max(ablation_rows, key=lambda x: x["sharpe"])
            print(
                f"  [{pname}] ({time.time() - t0:.1f}s) OOS Sharpe={om['sharpe']:.3f}, "
                f"CAGR={om['cagr']:.2%}, DD={om['max_drawdown']:.2%}, Trades={om['trade_count']}, "
                f"WR={om['win_rate']:.1%}, PF={om['profit_factor']:.2f}, "
                f"DSR={stats['dsr']['dsr']:.3f}, Modal={modal_p} | "
                f"Unconstrained_z0 best Sharpe={best_ab['sharpe']:.3f} (gross={best_ab['gross_pnl_usd']:.1f}$, net={best_ab['net_pnl_usd']:.1f}$)",
                flush=True,
            )
            save_json(OUT_DIR / "results_r09_dev.json", all_out)

    print(
        f"\nR09 completed in {time.time() - t_start:.1f}s. Total ledger trials: {len(ledger.records)}"
    )


if __name__ == "__main__":
    main()
