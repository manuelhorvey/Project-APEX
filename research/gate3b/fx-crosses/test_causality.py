"""Verify bit-for-bit zero look-ahead on every Gate 3B FX Crosses strategy."""

import os
from pathlib import Path
import numpy as np
import pandas as pd
from apexbt import (
    BacktestConfig,
    BacktestEngine,
    ResearchOverrides,
    load_ohlc_parquet,
    load_profile,
    resolve_parquet_path,
    verify_no_lookahead,
)
from strategies import (
    FxxBollingerStrategy,
    FxxCarryTiltStrategy,
    FxxMACrossStrategy,
    FxxR09ZScoreStrategy,
    FxxROCTrendStrategy,
    FxxSessionBreakoutStrategy,
    FxxT01Strategy,
    FxxT02Strategy,
    FxxT09DonchianStrategy,
    FxxVolSqueezeStrategy,
    WarmupGatedStrategy,
)

prof = load_profile(
    str(
        Path(
            os.environ.get(
                "APEX_PROFILES_DIR",
                Path(__file__).resolve().parents[3]
                / "research"
                / "brokers"
                / "profiles",
            )
        )
        / "exness-standard-cent.json"
    ),
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)

df_d1 = load_ohlc_parquet(resolve_parquet_path("EURJPY", "D1"))
df_d1 = df_d1[(df_d1["ts"] >= "2018-01-01") & (df_d1["ts"] < "2020-06-01")].reset_index(
    drop=True
)
df_c1 = load_ohlc_parquet(resolve_parquet_path("USDJPY", "D1"))
df_c1 = df_c1[(df_c1["ts"] >= "2018-01-01") & (df_c1["ts"] < "2020-06-01")].reset_index(
    drop=True
)

df_h1 = load_ohlc_parquet(resolve_parquet_path("EURJPY", "H1"))
df_h1 = df_h1[(df_h1["ts"] >= "2022-01-01") & (df_h1["ts"] < "2022-04-01")].reset_index(
    drop=True
)
df_ch1 = load_ohlc_parquet(resolve_parquet_path("USDJPY", "H1"))
df_ch1 = df_ch1[
    (df_ch1["ts"] >= "2022-01-01") & (df_ch1["ts"] < "2022-04-01")
].reset_index(drop=True)

df_carry = pd.read_parquet(resolve_parquet_path("CARRY_3M_DIFF", "D1"))
sub_c = df_carry[df_carry["symbol"] == "EURJPY"].sort_values("date")
c_dates = np.array(
    [pd.Timestamp(d).to_pydatetime().toordinal() for d in sub_c["date"]], dtype=np.int64
)
c_diffs = sub_c["diff_base_minus_quote"].to_numpy(dtype=float)

eng_d1 = BacktestEngine(prof, BacktestConfig(timeframe="D1"))
eng_h1 = BacktestEngine(prof, BacktestConfig(timeframe="H1"))

d1_builders = [
    ("T01", lambda: WarmupGatedStrategy(FxxT01Strategy(60, 10, "atr_trail"), "EURJPY")),
    (
        "T02",
        lambda: WarmupGatedStrategy(
            FxxT02Strategy((21, 63, 180), 10, "fixed_2p5r"), "EURJPY"
        ),
    ),
    (
        "T09",
        lambda: WarmupGatedStrategy(
            FxxT09DonchianStrategy(20, "channel_exit"), "EURJPY"
        ),
    ),
    (
        "R09",
        lambda: WarmupGatedStrategy(
            FxxR09ZScoreStrategy(20, 2.0, "time_stop"), "EURJPY"
        ),
    ),
    (
        "BB",
        lambda: WarmupGatedStrategy(
            FxxBollingerStrategy(20, 2.0, "channel_exit"), "EURJPY"
        ),
    ),
    (
        "CARRY",
        lambda: WarmupGatedStrategy(
            FxxCarryTiltStrategy(c_dates, c_diffs, 20, "channel_exit"), "EURJPY"
        ),
    ),
    (
        "SQZ",
        lambda: WarmupGatedStrategy(
            FxxVolSqueezeStrategy(60, 10, "atr_trail"), "EURJPY"
        ),
    ),
    (
        "MA",
        lambda: WarmupGatedStrategy(FxxMACrossStrategy(10, 30, "atr_trail"), "EURJPY"),
    ),
    (
        "ROC",
        lambda: WarmupGatedStrategy(
            FxxROCTrendStrategy(20, 100, 5, "atr_trail"), "EURJPY"
        ),
    ),
]

all_ok = True
for label, bld in d1_builders:
    ok = verify_no_lookahead(eng_d1, {"EURJPY": df_d1, "USDJPY": df_c1}, bld)
    print(f"  {label:8s} (D1): {'PASS' if ok else 'FAIL'}")
    all_ok = all_ok and ok

for sess in ["london_open", "ny_open"]:
    ok = verify_no_lookahead(
        eng_h1,
        {"EURJPY": df_h1, "USDJPY": df_ch1},
        lambda s=sess: WarmupGatedStrategy(
            FxxSessionBreakoutStrategy(s, "time_stop"), "EURJPY"
        ),
    )
    print(f"  SESS_{sess[:3].upper()} (H1): {'PASS' if ok else 'FAIL'}")
    all_ok = all_ok and ok

assert all_ok, "Causality check failed!"
print("ALL 11 CAUSALITY CHECKS PASSED!")
