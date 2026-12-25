import os
from pathlib import Path
from dataclasses import asdict
import pandas as pd
from apexbt import (
    load_profile,
    ResearchOverrides,
    load_ohlc_parquet,
    resolve_parquet_path,
)

crosses = [
    "EURGBP",
    "GBPJPY",
    "EURJPY",
    "AUDJPY",
    "AUDCAD",
    "GBPCHF",
    "CHFJPY",
    "NZDJPY",
]
conv_map = {
    "EURGBP": "GBPUSD",
    "GBPJPY": "USDJPY",
    "EURJPY": "USDJPY",
    "AUDJPY": "USDJPY",
    "AUDCAD": "USDCAD",
    "GBPCHF": "USDCHF",
    "CHFJPY": "USDJPY",
    "NZDJPY": "USDJPY",
}

print("=== D1 DATE RANGES & SPREAD CHECK ===")
for sym in crosses:
    df = load_ohlc_parquet(resolve_parquet_path(sym, "D1"))
    ts = df["ts"]
    sp_nn = int(df["spread"].notna().sum()) if "spread" in df.columns else 0
    df_2009 = df[ts >= "2009-01-01"]
    df_2025 = df[ts >= "2025-01-01"]
    print(
        f"  {sym:7s}: {str(ts.min())[:10]}..{str(ts.max())[:10]} | D1>=2009:{len(df_2009)} | D1>=2025:{len(df_2025)} | sp_nonnull:{sp_nn} | cols:{list(df.columns)}"
    )

print("\n=== CONV PAIRS D1 COVERAGE ===")
for sym in sorted(set(conv_map.values())):
    df = load_ohlc_parquet(resolve_parquet_path(sym, "D1"))
    print(
        f"  {sym:7s}: {str(df['ts'].min())[:10]}..{str(df['ts'].max())[:10]} | rows:{len(df)}"
    )

print("\n=== CARRY_3M_DIFF SYMBOLS ===")
df_c = pd.read_parquet(resolve_parquet_path("CARRY_3M_DIFF", "D1"))
for sym in crosses:
    sub = df_c[df_c["symbol"] == sym]
    if len(sub):
        print(
            f"  {sym:7s}: {len(sub)} rows, {str(sub['date'].min())[:10]}..{str(sub['date'].max())[:10]}, mean_diff={sub['diff_base_minus_quote'].mean():.4f}"
        )
    else:
        print(f"  {sym:7s}: NOT IN CARRY_3M_DIFF")

for pname in ["exness-standard.json", "exness-standard-cent.json"]:
    p = load_profile(
        os.path.join(
            os.environ.get(
                "APEX_PROFILES_DIR",
                str(
                    Path(__file__).resolve().parents[3]
                    / "research"
                    / "brokers"
                    / "profiles"
                ),
            ),
            pname,
        ),
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )
    print(f"\n=== Profile: {pname} (unit_factor={p.account_currency_unit_factor}) ===")
    for sym in crosses:
        s = p.symbols.get(sym)
        if s:
            d = asdict(s)
            print(
                f"  {sym}: offered={d['offered']} cs={d['contract_size']} min={d['volume_min']} step={d['volume_step']} sp={d['spread_typical']} ccy_prof={d['currency_profit']} swap_l={d['swap_long']} swap_s={d['swap_short']}"
            )
        else:
            print(f"  {sym}: MISSING")
