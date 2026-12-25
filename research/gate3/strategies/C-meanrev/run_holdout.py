"""Gate 3 Specialist C — STRICTLY ONE-SHOT LOCKED HOLDOUT evaluation (2025-01-01 -> end).

Evaluates at most 3 pre-nominated configurations per candidate (selected strictly from
2015-2024 development walk-forward results) on the untouched 2025-01-01 -> 2026-11-13 holdout.
Logs every holdout evaluation to trials_holdout.jsonl (split='holdout_oneshot').
"""

from __future__ import annotations

import time
from typing import Any

from apexbt import (
    BacktestEngine,
    T01TSMOMStrategy,
    TrialsLedger,
)
from common import (
    EXNESS_FX_15,
    HOLDOUT_START_UTC,
    OUT_DIR,
    R04_OFFERED_PAIRS,
    load_exness_profiles,
    load_fx_with_spreads,
    make_bt_config,
    save_json,
    summarize_result,
)
from strategies import (
    R04FXCointegrationPairsStrategy,
    R09BollingerFXReversionStrategy,
    S01S02RoundNumberFilterStrategy,
)

PAIRS = [(a, b) for a, b, _ in R04_OFFERED_PAIRS]
PAIR_SYMS = sorted({s for pair in PAIRS for s in pair})


def main() -> None:
    t0 = time.time()
    profiles = load_exness_profiles()
    ledger = TrialsLedger(OUT_DIR / "trials_holdout.jsonl")

    holdout_data: dict[str, dict[str, Any]] = {}
    for tf in ["D1", "H4", "H1"]:
        holdout_data[tf], _ = load_fx_with_spreads(
            EXNESS_FX_15, tf, start_utc=HOLDOUT_START_UTC, end_utc=None
        )

    out: dict[str, Any] = {
        "holdout_start_utc": HOLDOUT_START_UTC,
        "evaluated_once": True,
        "R04": {},
        "R09": {},
        "S01S02": {},
    }

    # --- R04 (3 nominated configs: D1, H4, H1) ---
    r04_noms = [
        (
            "R04_D1",
            "D1",
            {
                "coint_window": 120,
                "z_entry": 2.5,
                "adf_crit": -3.04,
                "max_hold_bars": 30,
                "recalc_every": 1,
            },
        ),
        (
            "R04_H4",
            "H4",
            {
                "coint_window": 400,
                "z_entry": 2.0,
                "adf_crit": -3.04,
                "max_hold_bars": 60,
                "recalc_every": 6,
            },
        ),
        (
            "R04_H1",
            "H1",
            {
                "coint_window": 600,
                "z_entry": 2.5,
                "adf_crit": -3.34,
                "max_hold_bars": 120,
                "recalc_every": 24,
            },
        ),
    ]
    for label, tf, p in r04_noms:
        out["R04"][label] = {}
        sub_data = {s: holdout_data[tf][s] for s in PAIR_SYMS}
        bt_cfg = make_bt_config(tf, PAIR_SYMS)
        for pname, prof in profiles.items():
            strat = R04FXCointegrationPairsStrategy(pairs=PAIRS, **p)
            res = BacktestEngine(prof, bt_cfg).run(sub_data, strat)
            ledger.record(res, split="holdout_oneshot")
            s = summarize_result(res)
            out["R04"][label][pname] = s
            m = s["metrics"]
            print(
                f"[HOLDOUT] {label} {pname}: Sh={m['sharpe']:.3f} Ret={m['total_return']:.2%} DD={m['max_drawdown']:.2%} Tr={m['trade_count']} PF={m['profit_factor']:.2f} Swap={s['swap_usd']:.2f}$"
            )

    # --- R09 (3 nominated configs: D1, H4, H1) ---
    r09_noms = [
        ("R09_D1", "D1", {"bb_window": 40, "z_entry": 2.0, "geom": "ext_1p5"}),
        ("R09_H4", "H4", {"bb_window": 40, "z_entry": 2.0, "geom": "ext_1p5"}),
        ("R09_H1", "H1", {"bb_window": 40, "z_entry": 2.5, "geom": "ext_1p5"}),
    ]
    for label, tf, p in r09_noms:
        out["R09"][label] = {}
        bt_cfg = make_bt_config(tf, EXNESS_FX_15)
        for pname, prof in profiles.items():
            strat = R09BollingerFXReversionStrategy(**p)
            res = BacktestEngine(prof, bt_cfg).run(holdout_data[tf], strat)
            ledger.record(res, split="holdout_oneshot")
            s = summarize_result(res)
            out["R09"][label][pname] = s
            m = s["metrics"]
            print(
                f"[HOLDOUT] {label} {pname}: Sh={m['sharpe']:.3f} Ret={m['total_return']:.2%} DD={m['max_drawdown']:.2%} Tr={m['trade_count']} WR={m['win_rate']:.1%} PF={m['profit_factor']:.2f} Swap={s['swap_usd']:.2f}$ Cost={s['cost_usd']:.2f}$"
            )

    # --- S01/S02 (3 nominated configs: R09_D1, R09_H4, T01_D1, each paired with unfiltered base) ---
    s01_noms = [
        (
            "S01_R09_D1",
            "D1",
            lambda: R09BollingerFXReversionStrategy(
                bb_window=40, z_entry=2.0, geom="ext_1p5"
            ),
            {"level_type": "00_50", "tol_atr_frac": 0.15, "mode": "reversion_sr"},
        ),
        (
            "S01_R09_H4",
            "H4",
            lambda: R09BollingerFXReversionStrategy(
                bb_window=40, z_entry=2.0, geom="ext_1p5"
            ),
            {"level_type": "00_50", "tol_atr_frac": 0.30, "mode": "reversion_sr"},
        ),
        (
            "S01_T01_D1",
            "D1",
            lambda: T01TSMOMStrategy(lookback_bars=60, rebalance_every_bars=21),
            {"level_type": "00_50", "tol_atr_frac": 0.30, "mode": "breakout_beyond"},
        ),
    ]
    for label, tf, base_fn, fp in s01_noms:
        out["S01S02"][label] = {}
        bt_cfg = make_bt_config(tf, EXNESS_FX_15)
        for pname, prof in profiles.items():
            eng = BacktestEngine(prof, bt_cfg)
            res_u = eng.run(holdout_data[tf], base_fn())
            filt_strat = S01S02RoundNumberFilterStrategy(base_fn(), **fp)
            res_f = eng.run(holdout_data[tf], filt_strat)
            ledger.record(res_f, split="holdout_oneshot")
            su = summarize_result(res_u)
            sf = summarize_result(res_f)
            pass_rate = round(
                100.0 * filt_strat.entries_passed / max(1, filt_strat.entries_seen), 2
            )
            out["S01S02"][label][pname] = {
                "unfiltered": su,
                "filtered": sf,
                "filter_pass_rate_pct": pass_rate,
                "delta_sharpe": round(
                    sf["metrics"]["sharpe"] - su["metrics"]["sharpe"], 4
                ),
            }
            print(
                f"[HOLDOUT] {label} {pname}: Unf Sh={su['metrics']['sharpe']:.3f} ({su['metrics']['trade_count']}tr) -> "
                f"Filt Sh={sf['metrics']['sharpe']:.3f} ({sf['metrics']['trade_count']}tr, pass={pass_rate}%) "
                f"dSh={sf['metrics']['sharpe'] - su['metrics']['sharpe']:+.3f}"
            )

    save_json(OUT_DIR / "results_holdout_oneshot.json", out)
    print(
        f"\nOne-shot holdout complete in {time.time() - t0:.1f}s. Holdout trials logged: {len(ledger.records)}"
    )


if __name__ == "__main__":
    main()
