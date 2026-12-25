"""Verify zero look-ahead (verify_no_lookahead) for Base, Q07, Q01 (HMM), and Q02 (Jump)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt import (
    BacktestConfig,
    BacktestEngine,
    ResearchOverrides,
    load_profile,
    load_universe,
    verify_no_lookahead,
)
from strategies import (
    Q01HMMFilteredStrategy,
    Q02JumpFilteredStrategy,
    Q07RegimeFilteredStrategy,
    fit_hmm_models_on_is,
    fit_jump_models_on_is,
    make_base_strategy,
)

# Broker profiles: override with APEX_PROFILES_DIR; default is relative to the repository.
PROFILES_DIR = Path(
    os.environ.get(
        "APEX_PROFILES_DIR",
        Path(__file__).resolve().parents[4] / "research" / "brokers" / "profiles",
    )
)
profile = load_profile(
    PROFILES_DIR / "exness-standard-cent.json",
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)
# Use IS slice (2015-2017) to fit HMM/Jump, and OOS slice (2018-2020) for lookahead test
is_data = load_universe(
    ["EURUSD", "USDJPY", "XAUUSD"], "D1", start_utc="2015-01-01", end_utc="2017-12-31"
)
oos_data = load_universe(
    ["EURUSD", "USDJPY", "XAUUSD"], "D1", start_utc="2018-01-01", end_utc="2020-12-31"
)

hmm2 = fit_hmm_models_on_is(is_data, n_states=2)
hmm3 = fit_hmm_models_on_is(is_data, n_states=3)
jmp2 = fit_jump_models_on_is(is_data, n_states=2, jump_penalty=15.0)
jmp3 = fit_jump_models_on_is(is_data, n_states=3, jump_penalty=20.0)

engine = BacktestEngine(
    profile=profile, config=BacktestConfig(timeframe="D1", bars_per_year=252.0)
)

tests = [
    ("T01_BASE", lambda: make_base_strategy("T01", "D1")),
    ("BB_REV_BASE", lambda: make_base_strategy("BB_REV", "D1")),
    (
        "T01+Q07",
        lambda: Q07RegimeFilteredStrategy(
            make_base_strategy("T01", "D1"), mode="trend", adx_thresh=20.0, vol_cap=0.85
        ),
    ),
    (
        "BB_REV+Q07",
        lambda: Q07RegimeFilteredStrategy(
            make_base_strategy("BB_REV", "D1"),
            mode="reversion",
            adx_thresh=25.0,
            vol_cap=0.80,
        ),
    ),
    (
        "T01+Q01_K2",
        lambda: Q01HMMFilteredStrategy(
            make_base_strategy("T01", "D1"),
            hmm2,
            rule="avoid_high_vol",
            prob_thresh=0.50,
        ),
    ),
    (
        "T01+Q01_K3",
        lambda: Q01HMMFilteredStrategy(
            make_base_strategy("T01", "D1"),
            hmm3,
            rule="avoid_extreme_vol",
            prob_thresh=0.65,
        ),
    ),
    (
        "BB_REV+Q01_K2",
        lambda: Q01HMMFilteredStrategy(
            make_base_strategy("BB_REV", "D1"), hmm2, rule="calm_only", prob_thresh=0.65
        ),
    ),
    (
        "T01+Q02_K2",
        lambda: Q02JumpFilteredStrategy(
            make_base_strategy("T01", "D1"), jmp2, rule="avoid_high_vol"
        ),
    ),
    (
        "T01+Q02_K3",
        lambda: Q02JumpFilteredStrategy(
            make_base_strategy("T01", "D1"), jmp3, rule="avoid_extreme_vol"
        ),
    ),
    (
        "BB_REV+Q02_K2",
        lambda: Q02JumpFilteredStrategy(
            make_base_strategy("BB_REV", "D1"), jmp2, rule="calm_only"
        ),
    ),
]

all_ok = True
for label, factory in tests:
    ok, msg = verify_no_lookahead(engine, oos_data, factory, split_frac=0.6)
    print(f"{label:15s} -> {'PASS' if ok else 'FAIL'} ({msg})")
    if not ok:
        all_ok = False

if not all_ok:
    sys.exit(1)
print("ALL CAUSALITY CHECKS PASSED.")
