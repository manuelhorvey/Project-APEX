"""Build small offline fixtures for P1-P3 live/backtest parity tests.

Sources (local research data, not committed): HistData H4/M15 for NZDJPY, USDJPY, XAUUSD and
Binance BTCUSD H4. Each fixture keeps the spread column when the research loader provides one.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

DATA = Path("/workspace/apex-research/gate3/data/parquet")
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def _write(df: pd.DataFrame, name: str, start: str, end: str) -> None:
    df = df.copy()
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    sub = df[(df["ts"] >= pd.Timestamp(start, tz="UTC")) & (df["ts"] < pd.Timestamp(end, tz="UTC"))]
    cols = [c for c in ["ts", "open", "high", "low", "close", "volume", "spread"] if c in sub]
    sub = sub[cols]
    if "volume" not in sub:
        sub["volume"] = 0.0
    sub.to_csv(OUT / name, index=False, float_format="%.6f")
    print(name, len(sub), sub["ts"].min(), sub["ts"].max(), cols)


def main() -> None:
    hd = DATA / "histdata"
    _write(
        pd.read_parquet(hd / "NZDJPY" / "NZDJPY_H4.parquet"),
        "nzdjpy_h4_fixture.csv",
        "2024-06-01",
        "2025-07-01",
    )
    _write(
        pd.read_parquet(hd / "USDJPY" / "USDJPY_H4.parquet"),
        "usdjpy_h4_fixture.csv",
        "2024-06-01",
        "2025-07-01",
    )
    _write(
        pd.read_parquet(hd / "XAUUSD" / "XAUUSD_H4.parquet"),
        "xauusd_h4_fixture.csv",
        "2024-06-01",
        "2025-07-01",
    )
    btc_dir = DATA / "binance" / "BTCUSD"
    h4 = sorted(btc_dir.glob("*H4*.parquet"))
    _write(pd.read_parquet(h4[0]), "btcusd_h4_fixture.csv", "2024-06-01", "2025-07-01")
    _write(
        pd.read_parquet(hd / "USDJPY" / "USDJPY_M15.parquet"),
        "usdjpy_m15_fixture.csv",
        "2024-10-01",
        "2025-03-01",
    )


if __name__ == "__main__":
    main()
