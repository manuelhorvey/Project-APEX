"""Verify zero look-ahead causality on M03(a), M03(b), and M09 with TimeVaryingSwapBacktestEngine."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt import (
    BacktestConfig,
    ResearchOverrides,
    load_profile,
    load_universe,
    verify_no_lookahead,
)
from carry_engine import (
    PROFILES_DIR,
    CarryRateLookup,
    EIACurveLookup,
    TimeVaryingSwapBacktestEngine,
)
from strategies import M03aCarryTiltT01, M03bConcentratedCarry, M09OilBasisCarry

cent = load_profile(
    str(PROFILES_DIR / "exness-standard-cent.json"),
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)
carry = CarryRateLookup()
curve = EIACurveLookup()

fx_data = load_universe(["EURUSD", "USDJPY", "AUDJPY", "EURGBP"], "D1")
fx_sub = {
    k: v[(v["ts"] >= "2020-01-01") & (v["ts"] <= "2022-12-31")].reset_index(drop=True)
    for k, v in fx_data.items()
}

eng = TimeVaryingSwapBacktestEngine(
    profile=cent,
    config=BacktestConfig(timeframe="D1"),
    carry_lookup=carry,
    broker_markup_annual=0.015,
)

ok1, msg1 = verify_no_lookahead(
    eng, fx_sub, lambda: M03aCarryTiltT01(carry, lookback_bars=60, min_carry_pct=0.0)
)
print("M03a causality:", ok1, msg1)
assert ok1, msg1

ok2, msg2 = verify_no_lookahead(
    eng, fx_sub, lambda: M03bConcentratedCarry(carry, top_k=2, min_carry_pct=1.0)
)
print("M03b causality:", ok2, msg2)
assert ok2, msg2

oil_data = load_universe(["WTI", "BRENT"], "D1")
oil_sub = {
    k: v[(v["ts"] >= "2020-01-01") & (v["ts"] <= "2022-12-31")].reset_index(drop=True)
    for k, v in oil_data.items()
}
ok3, msg3 = verify_no_lookahead(
    eng, oil_sub, lambda: M09OilBasisCarry(curve, curve_leg="c1_c2", min_slope_pct=0.0)
)
print("M09 causality:", ok3, msg3)
assert ok3, msg3

print("ALL CAUSALITY CHECKS PASSED!")
