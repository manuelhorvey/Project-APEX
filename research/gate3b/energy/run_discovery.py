"""Gate 3B Energy Discovery Runner (APEX-G3B-NRG).

Runs the pre-declared strategy library on Development data only (never touches 2025+ Holdout),
logs every trial to trials_energy.jsonl, and writes per-(instrument, profile, timeframe)
development walk-forward results incrementally to results/dev_<sym>_<profile>_<tf>.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

from apexbt import (
    BacktestEngine,
    BuyAndHoldStrategy,
    FlatCashStrategy,
    T01TSMOMStrategy,
    T03HistoricalMeanStrategy,
    TrialsLedger,
    run_walk_forward,
    verify_no_lookahead,
)

from common import (
    BARS_PER_YEAR,
    HERE,
    RESULTS_DIR,
    build_bt_config,
    load_energy_series,
    load_profiles,
    stitch_oos_results,
    wf_config_for,
)
from strategies import (
    BollingerRevStrategy,
    EIAInventoryStrategy,
    EnergySeasonalityStrategy,
    MACrossStrategy,
    R09ZScoreRevStrategy,
    ROCTrendStrategy,
    SessionBreakoutStrategy,
    T01EnergyStrategy,
    T02MultiHorizonStrategy,
    T09DonchianStrategy,
    VolSqueezeStrategy,
)

LEDGER_PATH = HERE / "trials_energy.jsonl"


def get_family_specs(symbol: str, timeframe: str) -> list[dict[str, Any]]:
    """Return pre-declared family specs matching PLAN.md exactly."""
    specs: list[dict[str, Any]] = []

    if timeframe == "D1":
        specs.append(
            {
                "family": "T01_TSMOM",
                "reopened": False,
                "builder": lambda p: T01EnergyStrategy(
                    lookback_bars=int(p["lookback_bars"]),
                    rebalance_every_bars=21,
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "lookback_bars": [63, 126, 252],
                    "exit_mode": ["signal", "fixed_2p5r", "atr_trail"],
                },
            }
        )
        specs.append(
            {
                "family": "T02_MULTI_HORIZON",
                "reopened": False,
                "builder": lambda p: T02MultiHorizonStrategy(
                    horizons=tuple(p["horizons"]),
                    rebalance_every_bars=int(p["rebal"]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "horizons": [(21, 63, 252), (10, 42, 126)],
                    "rebal": [5, 21],
                    "exit_mode": ["signal", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "T09_DONCHIAN",
                "reopened": False,
                "builder": lambda p: T09DonchianStrategy(
                    channels=tuple(p["channels"]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "channels": [(20, 40, 60, 80), (10, 20, 40, 60), (20,), (55,)],
                    "exit_mode": ["channel_exit", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "R09_ZSCORE_REV",
                "reopened": False,
                "builder": lambda p: R09ZScoreRevStrategy(
                    lookback=int(p["lookback"]),
                    entry_z=float(p["entry_z"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=10,
                ),
                "grid": {
                    "lookback": [20, 40],
                    "entry_z": [1.5, 2.0],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "BOLLINGER_REV",
                "reopened": False,
                "builder": lambda p: BollingerRevStrategy(
                    lookback=20,
                    std_mult=float(p["std_mult"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=10,
                ),
                "grid": {
                    "std_mult": [2.0, 2.5],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_VOL_SQUEEZE",
                "reopened": True,
                "builder": lambda p: VolSqueezeStrategy(
                    squeeze_mode=str(p["squeeze_mode"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=15,
                ),
                "grid": {
                    "squeeze_mode": ["nr7", "atr_ratio"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_MA_CROSS",
                "reopened": True,
                "builder": lambda p: MACrossStrategy(
                    fast=int(p["pair"][0]),
                    slow=int(p["pair"][1]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "pair": [(10, 30), (20, 50), (50, 200)],
                    "exit_mode": ["signal", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_ROC_TREND",
                "reopened": True,
                "builder": lambda p: ROCTrendStrategy(
                    roc_lb=int(p["roc_lb"]),
                    trend_ma=int(p["trend_ma"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=20,
                ),
                "grid": {
                    "roc_lb": [10, 20],
                    "trend_ma": [50, 100],
                    "exit_mode": ["atr_trail", "fixed_2p5r", "time_stop"],
                },
            }
        )
        if symbol in ("WTI", "BRENT"):
            specs.append(
                {
                    "family": "REOPENED_EIA_INVENTORY",
                    "reopened": True,
                    "builder": lambda p: EIAInventoryStrategy(
                        mode=str(p["mode"]),
                        timeframe="D1",
                        exit_mode=str(p["exit_mode"]),
                        max_hold_bars=3,
                    ),
                    "grid": {
                        "mode": ["wed_momentum", "thu_followthrough", "wed_fade"],
                        "exit_mode": ["time_stop", "fixed_2p5r"],
                    },
                }
            )
            specs.append(
                {
                    "family": "REOPENED_ENERGY_SEASONALITY",
                    "reopened": True,
                    "builder": lambda p: EnergySeasonalityStrategy(
                        mode=str(p["mode"]),
                        exit_mode=str(p["exit_mode"]),
                    ),
                    "grid": {
                        "mode": ["driving_seasonal", "seasonal_trend_gated"],
                        "exit_mode": ["signal", "atr_trail"],
                    },
                }
            )
        elif symbol == "NATGAS":
            specs.append(
                {
                    "family": "REOPENED_ENERGY_SEASONALITY",
                    "reopened": True,
                    "builder": lambda p: EnergySeasonalityStrategy(
                        mode=str(p["mode"]),
                        exit_mode=str(p["exit_mode"]),
                    ),
                    "grid": {
                        "mode": [
                            "winter_build_long",
                            "full_seasonal_long_short",
                            "seasonal_trend_gated",
                        ],
                        "exit_mode": ["signal", "atr_trail", "fixed_2p5r"],
                    },
                }
            )

    elif timeframe == "H4":
        specs.append(
            {
                "family": "T01_TSMOM",
                "reopened": False,
                "builder": lambda p: T01EnergyStrategy(
                    lookback_bars=int(p["lookback_bars"]),
                    rebalance_every_bars=60,
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "lookback_bars": [180, 360, 720],
                    "exit_mode": ["signal", "atr_trail"],
                },
            }
        )
        specs.append(
            {
                "family": "T02_MULTI_HORIZON",
                "reopened": False,
                "builder": lambda p: T02MultiHorizonStrategy(
                    horizons=tuple(p["horizons"]),
                    rebalance_every_bars=30,
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "horizons": [(126, 378, 1512), (60, 180, 720)],
                    "exit_mode": ["signal", "atr_trail"],
                },
            }
        )
        specs.append(
            {
                "family": "T09_DONCHIAN",
                "reopened": False,
                "builder": lambda p: T09DonchianStrategy(
                    channels=tuple(p["channels"]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "channels": [(20, 40, 60, 80), (20,), (55,)],
                    "exit_mode": ["channel_exit", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "R09_ZSCORE_REV",
                "reopened": False,
                "builder": lambda p: R09ZScoreRevStrategy(
                    lookback=int(p["lookback"]),
                    entry_z=float(p["entry_z"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=18,
                ),
                "grid": {
                    "lookback": [20, 40],
                    "entry_z": [1.5, 2.0],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "BOLLINGER_REV",
                "reopened": False,
                "builder": lambda p: BollingerRevStrategy(
                    lookback=20,
                    std_mult=float(p["std_mult"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=18,
                ),
                "grid": {
                    "std_mult": [2.0, 2.5],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_VOL_SQUEEZE",
                "reopened": True,
                "builder": lambda p: VolSqueezeStrategy(
                    squeeze_mode=str(p["squeeze_mode"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=24,
                ),
                "grid": {
                    "squeeze_mode": ["nr7", "atr_ratio"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_MA_CROSS",
                "reopened": True,
                "builder": lambda p: MACrossStrategy(
                    fast=int(p["pair"][0]),
                    slow=int(p["pair"][1]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "pair": [(10, 30), (20, 50), (50, 200)],
                    "exit_mode": ["signal", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_ROC_TREND",
                "reopened": True,
                "builder": lambda p: ROCTrendStrategy(
                    roc_lb=int(p["roc_lb"]),
                    trend_ma=int(p["trend_ma"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=24,
                ),
                "grid": {
                    "roc_lb": [10, 20],
                    "trend_ma": [50, 100],
                    "exit_mode": ["atr_trail", "fixed_2p5r", "time_stop"],
                },
            }
        )

    elif timeframe == "H1":
        specs.append(
            {
                "family": "T01_TSMOM",
                "reopened": False,
                "builder": lambda p: T01EnergyStrategy(
                    lookback_bars=int(p["lookback_bars"]),
                    rebalance_every_bars=24,
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "lookback_bars": [120, 240, 480],
                    "exit_mode": ["signal", "atr_trail"],
                },
            }
        )
        specs.append(
            {
                "family": "T02_MULTI_HORIZON",
                "reopened": False,
                "builder": lambda p: T02MultiHorizonStrategy(
                    horizons=tuple(p["horizons"]),
                    rebalance_every_bars=12,
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "horizons": [(24, 72, 240), (48, 144, 480)],
                    "exit_mode": ["signal", "atr_trail"],
                },
            }
        )
        specs.append(
            {
                "family": "T09_DONCHIAN",
                "reopened": False,
                "builder": lambda p: T09DonchianStrategy(
                    channels=tuple(p["channels"]), exit_mode=str(p["exit_mode"])
                ),
                "grid": {
                    "channels": [(20, 40, 60, 80), (24,), (72,)],
                    "exit_mode": ["channel_exit", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "R09_ZSCORE_REV",
                "reopened": False,
                "builder": lambda p: R09ZScoreRevStrategy(
                    lookback=int(p["lookback"]),
                    entry_z=float(p["entry_z"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=12,
                ),
                "grid": {
                    "lookback": [20, 40],
                    "entry_z": [1.5, 2.0],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "BOLLINGER_REV",
                "reopened": False,
                "builder": lambda p: BollingerRevStrategy(
                    lookback=20,
                    std_mult=float(p["std_mult"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=12,
                ),
                "grid": {
                    "std_mult": [2.0, 2.5],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_SESSION_BO",
                "reopened": True,
                "builder": lambda p: SessionBreakoutStrategy(
                    session=str(p["session"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=8,
                ),
                "grid": {
                    "session": ["asian_to_london", "london_open", "ny_open"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_VOL_SQUEEZE",
                "reopened": True,
                "builder": lambda p: VolSqueezeStrategy(
                    squeeze_mode=str(p["squeeze_mode"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "squeeze_mode": ["nr7", "atr_ratio"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_MA_CROSS",
                "reopened": True,
                "builder": lambda p: MACrossStrategy(
                    fast=int(p["pair"][0]),
                    slow=int(p["pair"][1]),
                    exit_mode=str(p["exit_mode"]),
                ),
                "grid": {
                    "pair": [(10, 30), (20, 50), (50, 200)],
                    "exit_mode": ["signal", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_ROC_TREND",
                "reopened": True,
                "builder": lambda p: ROCTrendStrategy(
                    roc_lb=int(p["roc_lb"]),
                    trend_ma=100,
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "roc_lb": [10, 20],
                    "exit_mode": ["atr_trail", "fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_EIA_INVENTORY",
                "reopened": True,
                "builder": lambda p: EIAInventoryStrategy(
                    mode=str(p["mode"]),
                    timeframe="H1",
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=6,
                ),
                "grid": {
                    "mode": ["post_eia_breakout", "post_eia_fade"],
                    "exit_mode": ["time_stop", "fixed_2p5r", "atr_trail"],
                },
            }
        )

    elif timeframe == "M15":
        specs.append(
            {
                "family": "T09_DONCHIAN",
                "reopened": False,
                "builder": lambda p: T09DonchianStrategy(
                    channels=tuple(p["channels"]), exit_mode=str(p["exit_mode"])
                ),
                "grid": {
                    "channels": [(20, 40, 60, 80), (32,)],
                    "exit_mode": ["channel_exit", "atr_trail", "fixed_2p5r"],
                },
            }
        )
        specs.append(
            {
                "family": "R09_ZSCORE_REV",
                "reopened": False,
                "builder": lambda p: R09ZScoreRevStrategy(
                    lookback=int(p["lookback"]),
                    entry_z=float(p["entry_z"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "lookback": [20, 40],
                    "entry_z": [1.5, 2.0],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "BOLLINGER_REV",
                "reopened": False,
                "builder": lambda p: BollingerRevStrategy(
                    lookback=20,
                    std_mult=float(p["std_mult"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "std_mult": [2.0, 2.5],
                    "exit_mode": ["fixed_2p5r", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_SESSION_BO",
                "reopened": True,
                "builder": lambda p: SessionBreakoutStrategy(
                    session=str(p["session"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "session": ["asian_to_london", "london_open", "ny_open"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_VOL_SQUEEZE",
                "reopened": True,
                "builder": lambda p: VolSqueezeStrategy(
                    squeeze_mode=str(p["squeeze_mode"]),
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=20,
                ),
                "grid": {
                    "squeeze_mode": ["nr7", "atr_ratio"],
                    "exit_mode": ["fixed_2p5r", "atr_trail", "time_stop"],
                },
            }
        )
        specs.append(
            {
                "family": "REOPENED_EIA_INVENTORY",
                "reopened": True,
                "builder": lambda p: EIAInventoryStrategy(
                    mode=str(p["mode"]),
                    timeframe="M15",
                    exit_mode=str(p["exit_mode"]),
                    max_hold_bars=16,
                ),
                "grid": {
                    "mode": ["post_eia_breakout", "post_eia_fade"],
                    "exit_mode": ["time_stop", "fixed_2p5r", "atr_trail"],
                },
            }
        )

    return specs


def run_lookahead_checks() -> None:
    profiles = load_profiles()
    prof = profiles["exness-standard-cent"]
    df_d1 = load_energy_series("BRENT", "D1", "dev").iloc[:400].reset_index(drop=True)
    df_h1 = load_energy_series("BRENT", "H1", "dev").iloc[:800].reset_index(drop=True)
    eng_d1 = BacktestEngine(profile=prof, config=build_bt_config("BRENT", "D1"))
    eng_h1 = BacktestEngine(profile=prof, config=build_bt_config("BRENT", "H1"))

    checks: list[tuple[str, BacktestEngine, dict[str, Any], Callable[[], Any]]] = [
        (
            "T01",
            eng_d1,
            {"BRENT": df_d1},
            lambda: T01EnergyStrategy(63, 21, "atr_trail"),
        ),
        (
            "T02",
            eng_d1,
            {"BRENT": df_d1},
            lambda: T02MultiHorizonStrategy((10, 42, 126), 21, "signal"),
        ),
        (
            "T09",
            eng_d1,
            {"BRENT": df_d1},
            lambda: T09DonchianStrategy((20, 40), "channel_exit"),
        ),
        (
            "R09",
            eng_d1,
            {"BRENT": df_d1},
            lambda: R09ZScoreRevStrategy(20, 1.5, "fixed_2p5r"),
        ),
        (
            "BB",
            eng_d1,
            {"BRENT": df_d1},
            lambda: BollingerRevStrategy(20, 2.0, "time_stop"),
        ),
        (
            "SQUEEZE",
            eng_d1,
            {"BRENT": df_d1},
            lambda: VolSqueezeStrategy("nr7", "atr_trail"),
        ),
        (
            "MA_CROSS",
            eng_d1,
            {"BRENT": df_d1},
            lambda: MACrossStrategy(10, 30, "signal"),
        ),
        (
            "ROC",
            eng_d1,
            {"BRENT": df_d1},
            lambda: ROCTrendStrategy(10, 50, "atr_trail"),
        ),
        (
            "EIA_D1",
            eng_d1,
            {"BRENT": df_d1},
            lambda: EIAInventoryStrategy("wed_momentum", "D1", "time_stop"),
        ),
        (
            "SEAS",
            eng_d1,
            {"BRENT": df_d1},
            lambda: EnergySeasonalityStrategy("driving_seasonal", "signal"),
        ),
        (
            "SESSION_H1",
            eng_h1,
            {"BRENT": df_h1},
            lambda: SessionBreakoutStrategy("london_open", "fixed_2p5r"),
        ),
        (
            "EIA_H1",
            eng_h1,
            {"BRENT": df_h1},
            lambda: EIAInventoryStrategy("post_eia_breakout", "H1", "time_stop"),
        ),
    ]
    for label, eng, data, factory in checks:
        ok, msg = verify_no_lookahead(eng, data, factory)
        assert ok, f"Look-ahead FAILED for {label}: {msg}"
    print(f"ALL {len(checks)} causal no-lookahead checks PASSED.", flush=True)


def run_cell(
    symbol: str, profile_id: str, timeframe: str, ledger: TrialsLedger
) -> dict[str, Any]:
    t0 = time.time()
    profiles = load_profiles()
    prof = profiles[profile_id]
    bt_cfg = build_bt_config(symbol, timeframe, spread_stress_mult=1.0)
    val_cfg = wf_config_for(timeframe, holdout_start=None)  # data is already dev-only

    out_path = RESULTS_DIR / f"dev_{symbol}_{profile_id}_{timeframe}.json"
    df = load_energy_series(symbol, timeframe, "dev")
    data = {symbol: df}

    # Check if symbol is offered on this profile
    spec = prof.get_symbol(symbol)
    if spec is None or not spec.offered:
        payload = {
            "symbol": symbol,
            "profile_id": profile_id,
            "timeframe": timeframe,
            "offered": False,
            "dev_bars": len(df),
            "dev_start": str(df["ts"].min()),
            "dev_end": str(df["ts"].max()),
            "benchmarks": {},
            "families": [],
            "elapsed_sec": round(time.time() - t0, 2),
        }
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"[SKIP NOT_OFFERED] {symbol} {profile_id} {timeframe}", flush=True)
        return payload

    # Run benchmarks over the same OOS folds (single-param WF)
    bench_results: dict[str, Any] = {}
    bench_defs = [
        (
            "T03_HISTORICAL_MEAN",
            lambda _p: T03HistoricalMeanStrategy(
                min_history_bars=60, rebalance_every_bars=21
            ),
        ),
        (
            "T01_BASELINE",
            lambda _p: T01TSMOMStrategy(
                lookback_bars=126 if timeframe == "D1" else 240,
                rebalance_every_bars=21 if timeframe == "D1" else 24,
            ),
        ),
        ("BUY_AND_HOLD", lambda _p: BuyAndHoldStrategy(warmup_bars=15)),
        ("FLAT_CASH", lambda _p: FlatCashStrategy()),
    ]
    for bname, bbuilder in bench_defs:
        wf_b = run_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            val_config=val_cfg,
            strategy_builder=bbuilder,
            param_grid={"_": [0]},
            ledger=None,
        )
        m_b, _, _ = stitch_oos_results(wf_b.folds, BARS_PER_YEAR[timeframe])
        bench_results[bname] = m_b

    # Run each pre-declared family
    fam_out: list[dict[str, Any]] = []
    for fspec in get_family_specs(symbol, timeframe):
        ft0 = time.time()
        wf = run_walk_forward(
            data=data,
            profile=prof,
            bt_config=bt_cfg,
            val_config=val_cfg,
            strategy_builder=fspec["builder"],
            param_grid=fspec["grid"],
            ledger=ledger,
        )
        m, _, _ = stitch_oos_results(wf.folds, BARS_PER_YEAR[timeframe])
        # Modal / last selected params across folds
        fold_params = [f.selected_params for f in wf.folds]
        param_strs = [json.dumps(fp, sort_keys=True) for fp in fold_params]
        modal_param = (
            json.loads(max(set(param_strs), key=param_strs.count)) if param_strs else {}
        )
        fam_out.append(
            {
                "family": fspec["family"],
                "reopened": fspec["reopened"],
                "n_is_trials": wf.n_is_trials,
                "oos_metrics": m,
                "modal_selected_params": modal_param,
                "fold_selected_params": fold_params,
                "fold_oos_sharpes": [
                    round(float(f.oos_result.metrics.get("sharpe", 0.0)), 4)
                    for f in wf.folds
                ],
                "elapsed_sec": round(time.time() - ft0, 2),
            }
        )
        print(
            f"  {symbol} {profile_id:20s} {timeframe:3s} | {fspec['family']:28s} | "
            f"SR={m['sharpe']:+.3f} ret={m['total_return']:+.1%} dd={m['max_drawdown']:.1%} "
            f"tr={m['trade_count']:4d} skip={m['skipped_total']:4d} ({time.time() - ft0:.1f}s)",
            flush=True,
        )

    payload = {
        "symbol": symbol,
        "profile_id": profile_id,
        "timeframe": timeframe,
        "offered": True,
        "dev_bars": len(df),
        "dev_start": str(df["ts"].min()),
        "dev_end": str(df["ts"].max()),
        "benchmarks": bench_results,
        "families": fam_out,
        "elapsed_sec": round(time.time() - t0, 2),
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--part", choices=["check", "swing", "h1", "m15", "all"], default="all"
    )
    args = parser.parse_args()

    if args.part == "check":
        run_lookahead_checks()
        return

    ledger_path = (
        HERE / f"trials_energy_{args.part}.jsonl" if args.part != "all" else LEDGER_PATH
    )
    if ledger_path.exists():
        ledger_path.unlink()
    ledger = TrialsLedger(ledger_path)
    jobs: list[tuple[str, str, str]] = []
    if args.part in ("swing", "all"):
        for sym in ("BRENT", "WTI"):
            for prof in ("exness-standard-cent", "exness-standard"):
                for tf in ("D1", "H4"):
                    jobs.append((sym, prof, tf))
        jobs.append(("NATGAS", "exness-standard", "D1"))
        jobs.append(("NATGAS", "exness-standard-cent", "D1"))
    if args.part in ("h1", "all"):
        for sym in ("BRENT", "WTI"):
            for prof in ("exness-standard-cent", "exness-standard"):
                jobs.append((sym, prof, "H1"))
    if args.part in ("m15", "all"):
        for sym in ("BRENT", "WTI"):
            for prof in ("exness-standard-cent", "exness-standard"):
                jobs.append((sym, prof, "M15"))

    for sym, prof, tf in jobs:
        print(f"=== Running {sym} | {prof} | {tf} ===", flush=True)
        run_cell(sym, prof, tf, ledger)


if __name__ == "__main__":
    main()
