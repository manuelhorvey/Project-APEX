import os
from pathlib import Path

import pandas as pd
from apexbt import load_universe

DATA_ROOT = Path(
    os.environ.get(
        "APEX_DATA_ROOT",
        Path(__file__).resolve().parents[3] / "research" / "gate3" / "data",
    )
)

df1 = pd.read_parquet(str(DATA_ROOT / "parquet/macro/CARRY_3M_DIFF.parquet"))
fx15 = [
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
print("=== CARRY_3M_DIFF coverage for 15 Exness FX pairs ===")
for s in fx15:
    sub = df1[df1["symbol"] == s].dropna(subset=["diff_base_minus_quote"])
    print(
        f"  {s:6s}: {sub['date'].min().date()} -> {sub['date'].max().date()} (n={len(sub)}, mean={sub['diff_base_minus_quote'].mean():+.2f}%, std={sub['diff_base_minus_quote'].std():.2f}%)"
    )

df2 = pd.read_parquet(str(DATA_ROOT / "parquet/macro/WTI_CURVE_EIA.parquet"))
print("\n=== WTI_CURVE_EIA ===")
print("shape:", df2.shape, "cols:", list(df2.columns))
print(df2.head(3))
print(df2.tail(5))
print("date min/max:", df2["date"].min(), "->", df2["date"].max())
print("non-null counts:\n", df2.notna().sum())

print("\n=== Oil & Spot Macro Files ===")
for name, p in [
    ("HistData WTI D1", str(DATA_ROOT / "parquet/histdata/WTI/WTI_D1.parquet")),
    ("HistData BRENT D1", str(DATA_ROOT / "parquet/histdata/BRENT/BRENT_D1.parquet")),
    ("Yahoo WTI D1", str(DATA_ROOT / "parquet/yahoo/WTI/WTI_D1.parquet")),
    ("Yahoo BRENT D1", str(DATA_ROOT / "parquet/yahoo/BRENT/BRENT_D1.parquet")),
    ("EIA_WTI_SPOT", str(DATA_ROOT / "parquet/macro/EIA_WTI_SPOT.parquet")),
    ("FRED_WTI_SPOT", str(DATA_ROOT / "parquet/macro/FRED_WTI_SPOT.parquet")),
    ("FRED_BRENT_SPOT", str(DATA_ROOT / "parquet/macro/FRED_BRENT_SPOT.parquet")),
]:
    d = pd.read_parquet(p)
    col = "ts" if "ts" in d.columns else "date"
    print(
        f"  {name:18s}: {d[col].min()} -> {d[col].max()} (n={len(d)}, cols={list(d.columns)})"
    )

print("\n=== HistData FX15 D1 start/end ===")
u = load_universe(fx15, "D1")
for s, d in u.items():
    print(
        f"  {s:6s}: {d['ts'].min().date()} -> {d['ts'].max().date()} (n={len(d)}, has_spread={'spread' in d.columns})"
    )
