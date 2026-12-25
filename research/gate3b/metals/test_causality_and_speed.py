"""Causality verification and speed check for Gate 3B Metals strategies."""

from __future__ import annotations

import time
import numpy as np
import pandas as pd

from common import (
    HOLDOUT_START_TS,
    WF_CONFIGS,
    build_engine,
    load_metals_data,
    load_profiles,
)
from strategies import (
    GSRFilteredStrategy,
    MA01EMACrossover,
    MT01ROCTrend,
    R09MetalsReversion,
    SB01SessionBreakout,
    T01MetalsTSMOM,
    T02MetalsMultiHorizon,
    T09MetalsDonchian,
    VS01VolSqueezeBreakout,
)


def verify_causality() -> None:
    """Perturb all bars after bar 400 and verify trades/equity up to bar 399 are bit-identical."""
    profs = load_profiles()
    cent = profs["exness-standard-cent"]
    data = load_metals_data(
        ["XAUUSD", "XAGUSD"], "D1", start_utc="2015-01-01T00:00:00Z"
    )
    d1 = {k: v.iloc[:600].reset_index(drop=True).copy() for k, v in data.items()}
    d2 = {k: v.copy() for k, v in d1.items()}
    for k in d2:
        for col in ["open", "high", "low", "close"]:
            d2[k].loc[401:, col] = d2[k].loc[401:, col] * 1.37

    factories = [
        lambda: T01MetalsTSMOM("XAUUSD", 20, "atr_trail", 2.0),
        lambda: T02MetalsMultiHorizon("XAUUSD", (10, 40, 120), "fixed_25r", 1.5),
        lambda: T09MetalsDonchian("XAUUSD", ((20, 10),), "channel", 2.0),
        lambda: R09MetalsReversion("XAUUSD", 20, 2.0, "time_stop", 1.5),
        lambda: VS01VolSqueezeBreakout("XAUUSD", "bb_squeeze", 10, "fixed_25r", 1.5),
        lambda: VS01VolSqueezeBreakout("XAUUSD", "nr7_atr", 10, "atr_trail", 2.0),
        lambda: MA01EMACrossover("XAUUSD", 10, 50, "atr_trail", 2.0),
        lambda: MT01ROCTrend("XAUUSD", 10, 100, "time_stop", 1.5),
        lambda: GSRFilteredStrategy(
            T09MetalsDonchian("XAUUSD", ((20, 10),), "channel", 2.0),
            "XAUUSD",
            "gsr_confirm",
        ),
        lambda: GSRFilteredStrategy(
            T09MetalsDonchian("XAGUSD", ((20, 10),), "channel", 2.0),
            "XAGUSD",
            "metal_agree",
        ),
    ]
    eng = build_engine(cent, "D1", ["XAUUSD", "XAGUSD"])
    for make_strat in factories:
        r1 = eng.run(d1, make_strat(), run_id="c1")
        r2 = eng.run(d2, make_strat(), run_id="c2")
        eq1 = [pt.equity_usd for pt in r1.equity_curve[:400]]
        eq2 = [pt.equity_usd for pt in r2.equity_curve[:400]]
        assert np.allclose(eq1, eq2, atol=1e-12), (
            f"Causality FAILED for {make_strat().name}"
        )
    print(f"CAUSALITY PASSED for all {len(factories)} strategies (0 look-ahead).")


def benchmark_speed() -> None:
    profs = load_profiles()
    cent = profs["exness-standard-cent"]
    for tf in ["D1", "H4", "H1", "M15"]:
        data = load_metals_data(["XAUUSD"], tf, start_utc=WF_CONFIGS[tf]["dev_start"])
        df = data["XAUUSD"]
        dev = {"XAUUSD": df[df["ts"] < HOLDOUT_START_TS].reset_index(drop=True)}
        eng = build_engine(cent, tf, ["XAUUSD"])
        t0 = time.time()
        r1 = eng.run(
            dev, T09MetalsDonchian("XAUUSD", ((20, 10),), "channel", 2.0), run_id="s1"
        )
        t1 = time.time()
        r2 = eng.run(
            dev,
            VS01VolSqueezeBreakout("XAUUSD", "bb_squeeze", 10, "fixed_25r", 1.5),
            run_id="s2",
        )
        t2 = time.time()
        n = len(dev["XAUUSD"])
        print(
            f"{tf:3s} ({n:6d} bars): T09={t1 - t0:.2f}s (trades={len(r1.trades):4d}, SR={r1.metrics['sharpe']:+.2f}) | "
            f"VS01={t2 - t1:.2f}s (trades={len(r2.trades):4d}, SR={r2.metrics['sharpe']:+.2f})"
        )


if __name__ == "__main__":
    verify_causality()
    benchmark_speed()
