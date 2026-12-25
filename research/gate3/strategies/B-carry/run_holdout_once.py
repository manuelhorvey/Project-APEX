"""ONE-SHOT LOCKED HOLDOUT EVALUATION (2025-01-01 -> 2026-11-12) for Specialist B (Carry).

Evaluated ONCE per nominated configuration (<= 3 per candidate) and logged to trials_m03.jsonl with split='holdout'.
M09 is NOT evaluated on holdout because EIA WTI C1-C4 ended 2024-04-05.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt import (
    BacktestConfig,
    BuyAndHoldStrategy,
    FlatCashStrategy,
    ResearchOverrides,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    load_profile,
    load_universe,
)
from carry_engine import (
    PROFILES_DIR,
    CarryRateLookup,
    TimeVaryingSwapBacktestEngine,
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
HOLDOUT_TS = pd.Timestamp("2025-01-01", tz="UTC")


def pack(res: Any) -> dict[str, Any]:
    return {
        "metrics": res.metrics,
        "total_swap_usd": sum(t.swap_usd for t in res.trades),
        "total_gross_usd": sum(t.gross_pnl_usd for t in res.trades),
        "total_net_usd": sum(t.net_pnl_usd for t in res.trades),
        "skips": dict(Counter(s.reason.value for s in res.skipped)),
    }


def main() -> None:
    carry = CarryRateLookup()
    ledger = TrialsLedger(OUT_DIR / "trials_m03.jsonl")

    raw_d1 = load_universe(FX15, "D1")
    ho_d1 = {
        s: df[df["ts"] >= HOLDOUT_TS].reset_index(drop=True) for s, df in raw_d1.items()
    }

    raw_h1 = load_universe(FX6_INTRA, "H1")
    ho_h1 = {
        s: df[df["ts"] >= HOLDOUT_TS].reset_index(drop=True) for s, df in raw_h1.items()
    }

    out: dict[str, Any] = {
        "holdout_window": "2025-01-01..2026-11-12",
        "carry_rate_staleness_note": "EUR/GBP pairs in CARRY_3M_DIFF end 2026-01-01 and are forward-filled for 2026-02..2026-11; USD/JPY/CHF/AUD/NZD/CAD run through 2026-11-01.",
        "m09_holdout_status": "NOT_TESTABLE_EIA_ENDED_2024_04_05",
        "d1": {},
        "h1": {},
    }

    for pname, ppath in PROFILES.items():
        profile = load_profile(
            ppath, overrides=ResearchOverrides(volume_step_fallback=0.01)
        )
        bt_d1 = BacktestConfig(timeframe="D1", bars_per_year=252.0)
        eng_d1 = TimeVaryingSwapBacktestEngine(
            profile=profile,
            config=bt_d1,
            carry_lookup=carry,
            broker_markup_annual=0.015,
        )

        runs_d1 = {
            "M03a_modal": M03aCarryTiltT01(
                carry,
                lookback_bars=60,
                rebalance_every_bars=21,
                stop_atr_mult=2.0,
                min_carry_pct=-0.5,
            ),
            "M03a_strict_pos": M03aCarryTiltT01(
                carry,
                lookback_bars=60,
                rebalance_every_bars=21,
                stop_atr_mult=1.5,
                min_carry_pct=0.0,
            ),
            "M03b_modal": M03bConcentratedCarry(
                carry,
                top_k=2,
                min_carry_pct=1.0,
                rebalance_every_bars=63,
                stop_atr_mult=2.5,
            ),
            "M03b_monthly_k2": M03bConcentratedCarry(
                carry,
                top_k=2,
                min_carry_pct=1.5,
                rebalance_every_bars=21,
                stop_atr_mult=1.5,
            ),
            "Bench_T01": T01TSMOMStrategy(
                lookback_bars=60, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            "Bench_T03": T03HistoricalMeanStrategy(
                min_history_bars=252, rebalance_every_bars=21, stop_atr_mult=1.5
            ),
            "Bench_BuyAndHold": BuyAndHoldStrategy(),
            "Bench_FlatCash": FlatCashStrategy(),
        }
        out["d1"][pname] = {}
        print(f"\n=== HOLDOUT D1 [{pname}] (2025-01-01..2026-11-12) ===")
        for label, strat in runs_d1.items():
            res = eng_d1.run(ho_d1, strat, run_id=f"holdout_d1_{label}_{pname}")
            if not label.startswith("Bench_"):
                ledger.record(res, split="holdout", bars_per_year=252.0)
            out["d1"][pname][label] = pack(res)
            m = res.metrics
            print(
                f"  {label:18s}: Sharpe={m['sharpe']:+6.3f} CAGR={m['cagr'] * 100:+6.2f}% MaxDD={m['max_drawdown'] * 100:5.2f}% "
                f"Trades={m['trade_count']:3d} Swap=${sum(t.swap_usd for t in res.trades):+6.2f}"
            )

        bt_h1 = BacktestConfig(timeframe="H1", bars_per_year=252.0 * 24.0)
        eng_h1 = TimeVaryingSwapBacktestEngine(
            profile=profile,
            config=bt_h1,
            carry_lookup=carry,
            broker_markup_annual=0.015,
        )
        r_h1_m03a = eng_h1.run(
            ho_h1,
            M03aCarryTiltT01(
                carry,
                lookback_bars=120,
                rebalance_every_bars=24,
                stop_atr_mult=1.5,
                min_carry_pct=0.0,
            ),
            run_id=f"holdout_h1_M03a_{pname}",
        )
        ledger.record(r_h1_m03a, split="holdout", bars_per_year=252.0 * 24.0)
        r_h1_t01 = eng_h1.run(
            ho_h1,
            T01TSMOMStrategy(
                lookback_bars=120, rebalance_every_bars=24, stop_atr_mult=1.5
            ),
            run_id=f"holdout_h1_Bench_T01_{pname}",
        )
        out["h1"][pname] = {"M03a_h1": pack(r_h1_m03a), "Bench_T01_h1": pack(r_h1_t01)}
        print(
            f"  H1 M03a [{pname:8s}]: Sharpe={r_h1_m03a.metrics['sharpe']:+6.3f} CAGR={r_h1_m03a.metrics['cagr'] * 100:+6.2f}% "
            f"MaxDD={r_h1_m03a.metrics['max_drawdown'] * 100:5.2f}% Tr={r_h1_m03a.metrics['trade_count']} | "
            f"T01 H1 Sharpe={r_h1_t01.metrics['sharpe']:+6.3f} CAGR={r_h1_t01.metrics['cagr'] * 100:+6.2f}%"
        )

    out["total_trials_logged_after_holdout"] = ledger.count()
    (OUT_DIR / "results_holdout.json").write_text(
        json.dumps(out, indent=2, default=str)
    )
    print(
        f"\nSaved results_holdout.json (total trials in ledger={out['total_trials_logged_after_holdout']})"
    )


if __name__ == "__main__":
    main()
