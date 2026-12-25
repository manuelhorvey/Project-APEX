"""Gate 3 Specialist C — S01/S02 Round-Number S/R Filter (Osler 2000) controlled OOS A/B evaluation."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from apexbt import (
    BacktestEngine,
    Strategy,
    T01TSMOMStrategy,
    TrialsLedger,
    ValidationConfig,
    hansens_spa_test,
    run_cost_sensitivity,
    run_walk_forward,
    whites_reality_check,
)
from common import (
    BARS_PER_YEAR,
    EXNESS_FX_15,
    FX_MAJORS_7,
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
from strategies import R09BollingerFXReversionStrategy, S01S02RoundNumberFilterStrategy

FILTER_GRID: dict[str, list[Any]] = {
    "level_type": ["00_50", "00_only"],
    "tol_atr_frac": [0.15, 0.30],
}

# Pre-declared horizons (D1 & H4 on 15 FX; H1 on 15 FX; M15 on 7 majors)
HORIZON_CFG: dict[str, dict[str, Any]] = {
    "D1": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 504,
        "oos_bars": 126,
        "step_bars": 126,
        "t01_lb": 60,
        "t01_reb": 21,
        "r09_params": {"bb_window": 40, "z_entry": 2.0, "geom": "ext_1p5"},
    },
    "H4": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2015-01-01T00:00:00Z",
        "is_bars": 2000,
        "oos_bars": 500,
        "step_bars": 500,
        "t01_lb": 120,
        "t01_reb": 30,
        "r09_params": {"bb_window": 40, "z_entry": 2.0, "geom": "ext_1p5"},
    },
    "H1": {
        "symbols": EXNESS_FX_15,
        "start_utc": "2018-01-01T00:00:00Z",
        "is_bars": 6000,
        "oos_bars": 2000,
        "step_bars": 2000,
        "t01_lb": 240,
        "t01_reb": 24,
        "r09_params": {"bb_window": 40, "z_entry": 2.0, "geom": "atr_stop"},
    },
    "M15": {
        "symbols": FX_MAJORS_7,
        "start_utc": "2022-01-01T00:00:00Z",
        "is_bars": 12000,
        "oos_bars": 4000,
        "step_bars": 4000,
        "t01_lb": 384,
        "t01_reb": 96,
        "r09_params": {"bb_window": 40, "z_entry": 2.5, "geom": "atr_stop"},
    },
}


def run_ab_pair(
    label: str,
    base_factory: Callable[[], Strategy],
    filter_mode: str,
    data: dict[str, Any],
    profile: Any,
    bt_cfg: Any,
    val_cfg: ValidationConfig,
    tf: str,
    ledger: TrialsLedger,
) -> dict[str, Any]:
    """Run controlled OOS walk-forward A/B comparison: Filtered (4-config grid) vs Unfiltered base."""
    # Unfiltered base on exact same walk-forward folds (1-point grid)
    wf_base = run_walk_forward(
        data=data,
        profile=profile,
        bt_config=bt_cfg,
        val_config=val_cfg,
        strategy_builder=lambda _p: base_factory(),
        param_grid={"base": [1]},
        ledger=ledger,
    )
    st_base = stitch_wf_oos(
        wf_base, initial_equity=500.0, bars_per_year=BARS_PER_YEAR[tf]
    )

    # Filtered with S01/S02 (4-config grid)
    wf_filt = run_walk_forward(
        data=data,
        profile=profile,
        bt_config=bt_cfg,
        val_config=val_cfg,
        strategy_builder=lambda p: S01S02RoundNumberFilterStrategy(
            base_factory(),
            level_type=str(p["level_type"]),
            tol_atr_frac=float(p["tol_atr_frac"]),
            mode=filter_mode,
        ),
        param_grid=FILTER_GRID,
        ledger=ledger,
    )
    st_filt = stitch_wf_oos(
        wf_filt, initial_equity=500.0, bars_per_year=BARS_PER_YEAR[tf]
    )

    # Direct Reality Check / SPA of Filtered vs Unfiltered Base
    r_f = st_filt["_oos_rets"]
    r_b = st_base["_oos_rets"]
    m = min(len(r_f), len(r_b))
    if m >= 10:
        rc_vs_base = whites_reality_check(
            r_f[:m].reshape(-1, 1), r_b[:m], n_boot=500, avg_block_len=10.0, seed=42
        )
        spa_vs_base = hansens_spa_test(
            r_f[:m].reshape(-1, 1), r_b[:m], n_boot=500, avg_block_len=10.0, seed=42
        )
        vs_base = {
            "rc_p_vs_unfiltered": round(rc_vs_base.p_value, 4),
            "spa_p_consistent_vs_unfiltered": round(spa_vs_base.p_consistent, 4),
        }
    else:
        vs_base = {"rc_p_vs_unfiltered": 1.0, "spa_p_consistent_vs_unfiltered": 1.0}

    # Benchmarks & DSR
    bench = eval_benchmarks_on_wf_folds(wf_filt, data, profile, bt_cfg, tf)
    stats = compute_stat_tests(
        r_f,
        bench,
        st_filt["oos_metrics"],
        n_trials_total=len(ledger.records),
        bars_per_year=BARS_PER_YEAR[tf],
    )

    modal_p = most_common_params(wf_filt) or {
        "level_type": "00_50",
        "tol_atr_frac": 0.30,
    }

    # Measure filter pass rate on dev data for modal config
    probe = S01S02RoundNumberFilterStrategy(
        base_factory(),
        level_type=str(modal_p["level_type"]),
        tol_atr_frac=float(modal_p["tol_atr_frac"]),
        mode=filter_mode,
    )
    BacktestEngine(profile, bt_cfg).run(data, probe)
    pass_rate = round(100.0 * probe.entries_passed / max(1, probe.entries_seen), 2)

    # Cost stress on modal filtered config
    cost_res = run_cost_sensitivity(
        data=data,
        profile=profile,
        bt_config=bt_cfg,
        strategy_factory=lambda: S01S02RoundNumberFilterStrategy(
            base_factory(),
            level_type=str(modal_p["level_type"]),
            tol_atr_frac=float(modal_p["tol_atr_frac"]),
            mode=filter_mode,
        ),
        multipliers=(1.0, 1.5, 2.0),
        ledger=ledger,
    )
    cost_summary = {
        f"{mult:.1f}x": {
            "sharpe": round(float(r.metrics.get("sharpe", 0.0)), 4),
            "total_return": round(float(r.metrics.get("total_return", 0.0)), 6),
            "max_dd": round(float(r.metrics.get("max_drawdown", 0.0)), 6),
            "trades": int(r.metrics.get("trade_count", 0)),
        }
        for mult, r in cost_res.items()
    }

    mb = st_base["oos_metrics"]
    mf = st_filt["oos_metrics"]
    return {
        "label": label,
        "filter_mode": filter_mode,
        "modal_filter_params": modal_p,
        "filter_pass_rate_pct": pass_rate,
        "unfiltered_oos": {k: v for k, v in st_base.items() if not k.startswith("_")},
        "filtered_oos": {k: v for k, v in st_filt.items() if not k.startswith("_")},
        "delta_filtered_minus_unfiltered": {
            "sharpe": round(mf["sharpe"] - mb["sharpe"], 4),
            "cagr": round(mf["cagr"] - mb["cagr"], 6),
            "max_dd": round(mf["max_drawdown"] - mb["max_drawdown"], 6),
            "profit_factor": round(mf["profit_factor"] - mb["profit_factor"], 4),
            "trades": mf["trade_count"] - mb["trade_count"],
        },
        "vs_unfiltered_tests": vs_base,
        "stat_tests": stats,
        "cost_sensitivity_dev": cost_summary,
    }


def main() -> None:
    t_start = time.time()
    profiles = load_exness_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials_s01s02.jsonl")
    all_out: dict[str, Any] = {"candidate": "S01S02_ROUND_NUM_FILTER", "runs": {}}

    for tf, hcfg in HORIZON_CFG.items():
        print(f"\n=== S01/S02 Filter Horizon {tf} ===", flush=True)
        syms = hcfg["symbols"]
        data, _ = load_fx_with_spreads(
            syms, tf, start_utc=hcfg["start_utc"], end_utc="2024-12-31T23:59:59Z"
        )
        all_out["runs"][tf] = {}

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
            rp = hcfg["r09_params"]

            res_r09 = run_ab_pair(
                label="R09_with_S01S02",
                base_factory=lambda rp=rp: R09BollingerFXReversionStrategy(
                    bb_window=rp["bb_window"], z_entry=rp["z_entry"], geom=rp["geom"]
                ),
                filter_mode="reversion_sr",
                data=data,
                profile=profile,
                bt_cfg=bt_cfg,
                val_cfg=val_cfg,
                tf=tf,
                ledger=ledger,
            )

            res_t01 = run_ab_pair(
                label="T01_with_S01S02",
                base_factory=lambda lb=hcfg["t01_lb"], reb=hcfg["t01_reb"]: (
                    T01TSMOMStrategy(lookback_bars=lb, rebalance_every_bars=reb)
                ),
                filter_mode="breakout_beyond",
                data=data,
                profile=profile,
                bt_cfg=bt_cfg,
                val_cfg=val_cfg,
                tf=tf,
                ledger=ledger,
            )

            all_out["runs"][tf][pname] = {
                "R09_filtered": res_r09,
                "T01_filtered": res_t01,
            }
            for tag, r in [("R09", res_r09), ("T01", res_t01)]:
                ub = r["unfiltered_oos"]["oos_metrics"]
                fb = r["filtered_oos"]["oos_metrics"]
                print(
                    f"  [{pname}] {tag} ({time.time() - t0:.1f}s): Unfilt Sh={ub['sharpe']:.3f} ({ub['trade_count']}tr) -> "
                    f"Filt Sh={fb['sharpe']:.3f} ({fb['trade_count']}tr, pass={r['filter_pass_rate_pct']}%) "
                    f"dSh={r['delta_filtered_minus_unfiltered']['sharpe']:+.3f} "
                    f"SPA_vs_base={r['vs_unfiltered_tests']['spa_p_consistent_vs_unfiltered']:.3f}",
                    flush=True,
                )
            save_json(OUT_DIR / "results_s01s02_dev.json", all_out)

    print(
        f"\nS01/S02 completed in {time.time() - t_start:.1f}s. Total ledger trials: {len(ledger.records)}"
    )


if __name__ == "__main__":
    main()
