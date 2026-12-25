"""Export Exness MT5 history for the APEX universe through the read-only bridge.

Writes Parquet under /workspace/apex-research/exness-data/ (not committed).
Timestamps are bar open time in UTC. On Exness-MT5Trial9 server time is UTC.
The spread column is in price units; spread_points keeps the raw MT5 points.
No trading function is called.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from mt5_readonly_client import DEFAULT_BATCH_PORT, ReadOnlyBridgeClient  # noqa: E402

UNIVERSE: dict[str, str] = {
    "EURUSD": "EURUSD",
    "GBPUSD": "GBPUSD",
    "USDJPY": "USDJPY",
    "USDCHF": "USDCHF",
    "AUDUSD": "AUDUSD",
    "NZDUSD": "NZDUSD",
    "USDCAD": "USDCAD",
    "EURGBP": "EURGBP",
    "GBPJPY": "GBPJPY",
    "EURJPY": "EURJPY",
    "AUDJPY": "AUDJPY",
    "AUDCAD": "AUDCAD",
    "GBPCHF": "GBPCHF",
    "CHFJPY": "CHFJPY",
    "NZDJPY": "NZDJPY",
    "XAUUSD": "XAUUSD",
    "XAGUSD": "XAGUSD",
    "WTI": "USOIL",
    "BRENT": "UKOIL",
    "NATGAS": "XNGUSD",
    "BTCUSD": "BTCUSD",
}
TIMEFRAMES = ("D1", "H4", "H1", "M15")
DURATION_S = {"D1": 86400, "H4": 14400, "H1": 3600, "M15": 900}
DEFAULT_OUT = Path("/workspace/apex-research/exness-data")
PROFILE = HERE.parent / "profiles" / "exness-pro.json"


def load_points() -> dict[str, float]:
    profile = json.loads(PROFILE.read_text())
    points: dict[str, float] = {}
    for canonical, symbol in profile["symbols"].items():
        point = symbol.get("SYMBOL_POINT")
        if point is not None:
            points[canonical] = float(point)
    return points


def pull_symbol_tf(
    client: ReadOnlyBridgeClient,
    broker_symbol: str,
    timeframe: str,
    start_year: int,
    end: dt.datetime,
) -> object:
    import pandas as pd

    client.symbol_select(broker_symbol, True)
    parts = []
    for year in range(start_year, end.year + 1):
        start = dt.datetime(year, 1, 1, tzinfo=dt.UTC)
        stop = dt.datetime(year + 1, 1, 1, tzinfo=dt.UTC)
        if stop > end + dt.timedelta(days=2):
            stop = end + dt.timedelta(days=2)
        frame = client.copy_rates_range(broker_symbol, timeframe, start, stop)
        if frame is not None and len(frame):
            parts.append(frame)
    if not parts:
        return None
    data = pd.concat(parts, ignore_index=True)
    data = data.drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return data


def to_harness_frame(
    data: object, point: float, timeframe: str, now: dt.datetime
) -> object:
    import pandas as pd

    out = pd.DataFrame(
        {
            "ts": pd.to_datetime(data["time"], utc=True),
            "open": data["open"].astype(float),
            "high": data["high"].astype(float),
            "low": data["low"].astype(float),
            "close": data["close"].astype(float),
            "volume": data["tick_volume"].astype(float),
            "spread_points": data["spread"].astype(float),
        }
    )
    out["spread"] = out["spread_points"] * point
    duration = pd.Timedelta(seconds=DURATION_S[timeframe])
    closed = out["ts"] + duration <= pd.Timestamp(now)
    return out.loc[closed].reset_index(drop=True)


def quality_issues(frame: object, timeframe: str) -> list[str]:
    issues: list[str] = []
    if frame is None or len(frame) == 0:
        return ["no bars returned"]
    expected = DURATION_S[timeframe]
    years = frame["ts"].dt.year
    coarse_years: list[int] = []
    for year, group in frame.groupby(years):
        diffs = group["ts"].diff().dt.total_seconds().dropna()
        small = diffs[diffs <= 4 * 86400]
        if len(small) == 0:
            continue
        modal = float(small.mode().iloc[0])
        if modal > expected * 1.5:
            coarse_years.append(int(year))
    if coarse_years:
        issues.append(
            "coarser than "
            + timeframe
            + " in "
            + ", ".join(str(y) for y in coarse_years)
        )
    bad = (
        (frame["high"] < frame[["open", "close"]].max(axis=1))
        | (frame["low"] > frame[["open", "close"]].min(axis=1))
        | (frame["low"] <= 0)
    )
    if int(bad.sum()):
        issues.append(f"OHLC envelope violations: {int(bad.sum())}")
    if frame["ts"].duplicated().any():
        issues.append("duplicate timestamps remain")
    return issues


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--start-year", type=int, default=2010)
    parser.add_argument("--symbols", nargs="*", default=list(UNIVERSE))
    parser.add_argument("--timeframes", nargs="*", default=list(TIMEFRAMES))
    args = parser.parse_args()

    out_root: Path = args.out
    parquet_root = out_root / "parquet"
    parquet_root.mkdir(parents=True, exist_ok=True)
    points = load_points()
    now = dt.datetime.now(dt.UTC)
    files: list[dict[str, object]] = []

    with ReadOnlyBridgeClient(port=DEFAULT_BATCH_PORT) as client:
        client.initialize_from_env()
        account = client.account_info()
        for canonical in args.symbols:
            broker = UNIVERSE[canonical]
            point = points.get(canonical)
            if point is None:
                raise SystemExit(f"missing point size for {canonical}")
            for timeframe in args.timeframes:
                raw = pull_symbol_tf(client, broker, timeframe, args.start_year, now)
                if raw is None or len(raw) == 0:
                    files.append(
                        {
                            "symbol": canonical,
                            "timeframe": timeframe,
                            "broker_symbol": broker,
                            "path": None,
                            "rows": 0,
                            "issues": ["no bars returned"],
                        }
                    )
                    print(canonical, timeframe, "empty", flush=True)
                    continue
                frame = to_harness_frame(raw, point, timeframe, now)
                rel = Path("parquet") / canonical / f"{canonical}_{timeframe}.parquet"
                dest = out_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                frame.to_parquet(dest, index=False)
                issues = quality_issues(frame, timeframe)
                entry = {
                    "symbol": canonical,
                    "timeframe": timeframe,
                    "broker_symbol": broker,
                    "path": str(rel),
                    "source": "Exness MT5 demo via read-only bridge",
                    "price_side": "bid",
                    "has_spread": True,
                    "spread_sidecar": None,
                    "start": frame["ts"].iloc[0].isoformat(),
                    "end": frame["ts"].iloc[-1].isoformat(),
                    "rows": len(frame),
                    "canonical": True,
                    "bar_label": "bar open time, UTC",
                    "issues": issues,
                }
                files.append(entry)
                print(
                    canonical,
                    timeframe,
                    len(frame),
                    entry["start"],
                    entry["end"],
                    "; ".join(issues),
                    flush=True,
                )

    manifest = {
        "name": "Project APEX Exness MT5 history export",
        "generated_utc": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "data_root": str(out_root),
        "path_convention": "all 'path' values are relative to this data root",
        "timestamp_convention": (
            "ts = bar OPEN time, tz-aware UTC. Exness-MT5Trial9 server time "
            "is UTC (offset 0), so server timestamps are stored unchanged."
        ),
        "server": account.get("server"),
        "files": files,
    }
    (out_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    write_quality(out_root, files)
    print(f"wrote {out_root / 'manifest.json'}")


def write_quality(out_root: Path, files: list[dict[str, object]]) -> None:
    lines = [
        "# Exness MT5 history quality",
        "",
        "Generated by `research/brokers/scripts/export_exness_history.py`.",
        "Bars are bid OHLC. `spread` is in price units.",
        "",
        "| Symbol | TF | Rows | Start (UTC) | End (UTC) | Issues |",
        "| --- | --- | ---: | --- | --- | --- |",
    ]
    for item in files:
        issues = "; ".join(item.get("issues") or []) or "none"
        lines.append(
            "| {symbol} | {timeframe} | {rows} | {start} | {end} | {issues} |".format(
                symbol=item["symbol"],
                timeframe=item["timeframe"],
                rows=item.get("rows", 0),
                start=item.get("start", ""),
                end=item.get("end", ""),
                issues=issues,
            )
        )
    lines.append("")
    (out_root / "QUALITY.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
