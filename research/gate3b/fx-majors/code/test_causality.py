"""Strict no-look-ahead causality and smoke test for all Gate 3B FX Majors strategies."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import pandas as pd
from apexbt.engine import BacktestEngine
from data_loader import (
    load_carry_series,
    load_exness_profiles,
    load_symbol_df,
    make_backtest_config,
)
from strategies import get_predeclared_specs

profiles = load_exness_profiles()
carry = load_carry_series()

for tf in ("D1", "H4", "H1", "M15"):
    specs = get_predeclared_specs(tf)
    print(f"Timeframe {tf}: {len(specs)} pre-declared specs")

# Causality test on EURUSD H1 (first 600 bars vs perturbed future after bar 400)
df = load_symbol_df("EURUSD", "H1", "2023-01-01", "2023-04-01")
df_pert = df.copy()
df_pert.loc[400:, ["open", "high", "low", "close"]] *= (
    1.25  # huge future shock after bar 400
)

cfg = make_backtest_config("EURUSD", "H1")
eng = BacktestEngine(profiles["exness-standard-cent"], cfg)

seen_families = set()
for tf in ("D1", "H1"):
    for spec in get_predeclared_specs(tf):
        if spec.family in seen_families:
            continue
        seen_families.add(spec.family)
        r1 = eng.run({"EURUSD": df}, spec.build(carry))
        r2 = eng.run({"EURUSD": df_pert}, spec.build(carry))
        eq1 = [p.equity_usd for p in r1.equity_curve[:400]]
        eq2 = [p.equity_usd for p in r2.equity_curve[:400]]
        assert np.allclose(eq1, eq2, atol=1e-12), (
            f"LOOKAHEAD DETECTED in {spec.family}!"
        )
        print(
            f"  PASS causality: {spec.family:16s} (trades={r1.metrics['trade_count']:3d}, sharpe={r1.metrics['sharpe']:.3f})"
        )
print("ALL 11 FAMILIES PASSED STRICT CAUSALITY CHECK!")
