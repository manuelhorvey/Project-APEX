"""Build the historical high-impact event calendar for the event_risk follow-up.

Source: Hugging Face dataset Ehsanrs2/Forex_Factory_Calendar,
forex_factory_cache.csv (MIT licence), snapshot 2007-01-01 to 2025-04-07,
SHA-256 f4e92bca4168cfe6e4598d3d2a69ac933dfd6c7c94550e056498a418e3efaf5e.

Repairs are the ones declared in PREREGISTRATION.md section 5. Output is a
CSV of high-impact USD, JPY and NZD events with repaired UTC times, plus a
coverage report. No event is invented: rows whose time cannot be recovered
are dropped and counted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

import pandas as pd

SOURCE_SHA256 = "f4e92bca4168cfe6e4598d3d2a69ac933dfd6c7c94550e056498a418e3efaf5e"
CURRENCIES = ("USD", "JPY", "NZD")
TZ = {"USD": "America/New_York", "JPY": "Asia/Tokyo", "NZD": "Pacific/Auckland"}

SIBLINGS: dict[tuple[str, str], tuple[str, ...]] = {
    ("USD", "Unemployment Rate"): (
        "Non-Farm Employment Change",
        "Average Hourly Earnings m/m",
    ),
    ("USD", "CPI m/m"): ("Core CPI m/m",),
    ("USD", "CPI y/y"): ("Core CPI m/m", "CPI m/m"),
    ("USD", "Retail Sales m/m"): ("Core Retail Sales m/m",),
    ("USD", "Core PPI m/m"): ("PPI m/m",),
    ("USD", "PPI m/m"): ("Core PPI m/m",),
    ("USD", "FOMC Statement"): ("Federal Funds Rate",),
    ("USD", "Federal Funds Rate"): ("FOMC Statement",),
    ("USD", "FOMC Economic Projections"): ("Federal Funds Rate", "FOMC Statement"),
    ("USD", "Average Hourly Earnings m/m"): ("Non-Farm Employment Change",),
    ("USD", "Non-Farm Employment Change"): (
        "Average Hourly Earnings m/m",
        "Unemployment Rate",
    ),
    ("NZD", "Unemployment Rate"): ("Employment Change q/q",),
    ("NZD", "RBNZ Rate Statement"): ("Official Cash Rate",),
    ("NZD", "RBNZ Monetary Policy Statement"): ("Official Cash Rate",),
    ("NZD", "RBNZ Press Conference"): ("Official Cash Rate",),
}

STANDARD: dict[tuple[str, str], str] = {
    **{
        ("USD", e): "08:30"
        for e in (
            "Non-Farm Employment Change",
            "Unemployment Rate",
            "Average Hourly Earnings m/m",
            "CPI m/m",
            "CPI y/y",
            "Core CPI m/m",
            "PPI m/m",
            "Core PPI m/m",
            "Retail Sales m/m",
            "Core Retail Sales m/m",
            "Unemployment Claims",
            "Trade Balance",
            "Building Permits",
            "Core Durable Goods Orders m/m",
            "Durable Goods Orders m/m",
            "Advance GDP q/q",
            "Prelim GDP q/q",
            "Final GDP q/q",
            "Core PCE Price Index m/m",
            "Employment Cost Index q/q",
            "Personal Spending m/m",
            "Empire State Manufacturing Index",
        )
    },
    ("USD", "ADP Non-Farm Employment Change"): "08:15",
    **{
        ("USD", e): "10:00"
        for e in (
            "ISM Manufacturing PMI",
            "ISM Services PMI",
            "CB Consumer Confidence",
            "JOLTS Job Openings",
            "Pending Home Sales m/m",
            "New Home Sales",
            "Existing Home Sales",
        )
    },
    ("USD", "Crude Oil Inventories"): "10:30",
    ("USD", "Flash Manufacturing PMI"): "09:45",
    ("USD", "Flash Services PMI"): "09:45",
    ("USD", "FOMC Meeting Minutes"): "14:00",
    ("USD", "FOMC Press Conference"): "14:30",
    **{
        ("JPY", e): "08:50"
        for e in ("Prelim GDP q/q", "Current Account", "Tankan Manufacturing Index")
    },
    **{
        ("NZD", e): "10:45"
        for e in (
            "Employment Change q/q",
            "Unemployment Rate",
            "GDP q/q",
            "CPI q/q",
            "Trade Balance",
            "Retail Sales q/q",
            "Retail Sales m/m",
        )
    },
}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_source(path: Path) -> pd.DataFrame:
    got = _sha(path)
    if got != SOURCE_SHA256:
        raise SystemExit(f"source sha256 mismatch: {got}")
    d = pd.read_csv(path, usecols=["DateTime", "Currency", "Impact", "Event"])
    d["placeholder"] = d["DateTime"].str.contains("T00:00:00")
    d["offset"] = d["DateTime"].str[-6:]
    d["local_date"] = d["DateTime"].str[:10]
    ts = pd.to_datetime(d["DateTime"], utc=True)
    fix = (d["offset"] == "+04:30") & (d["local_date"] >= "2023-01-01")
    d["dst_fix_applied"] = fix & ~d["placeholder"]
    d["ts"] = ts + pd.to_timedelta(fix.astype(int), unit="h")
    return d


def _local_clock(ts: pd.Timestamp, cur: str) -> str:
    return ts.tz_convert(TZ[cur]).strftime("%H:%M")


def _at_local(day: str, clock: str, cur: str) -> pd.Timestamp:
    naive = pd.Timestamp(f"{day} {clock}")
    return naive.tz_localize(
        TZ[cur], nonexistent="shift_forward", ambiguous=True
    ).tz_convert("UTC")


def _row(r: object, ts: object, method: str) -> dict[str, Any]:
    return {
        "currency": r.Currency,
        "event": r.Event,
        "impact": "HIGH",
        "local_date": r.local_date,
        "source_datetime": r.DateTime,
        "scheduled_at_utc": "" if pd.isna(ts) else pd.Timestamp(ts).isoformat(),
        "time_method": method,
        "dst_fix_applied": bool(r.dst_fix_applied),
    }


def build(d: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    d = d[d["Currency"].isin(CURRENCIES)].copy()
    high = d[d["Impact"] == "High Impact Expected"].copy()
    timed = d[~d["placeholder"]].copy()
    timed["clock"] = ""
    for cur in CURRENCIES:
        m = timed["Currency"] == cur
        timed.loc[m, "clock"] = [_local_clock(t, cur) for t in timed.loc[m, "ts"]]
    modes: dict[tuple[str, str, str], tuple[str, int, float]] = {}
    for (cur, ev, reg), g in timed.groupby(["Currency", "Event", "offset"]):
        vc = g["clock"].value_counts()
        modes[(str(cur), str(ev), str(reg))] = (
            str(vc.index[0]),
            len(g),
            float(vc.iloc[0] / len(g)),
        )
    timed_by_day: dict[tuple[str, str, str], pd.Timestamp] = {}
    for r in timed.itertuples():
        timed_by_day.setdefault((r.Currency, r.local_date, r.Event), r.ts)

    rows: list[dict[str, Any]] = []
    for r in high.itertuples():
        cur, ev, day = str(r.Currency), str(r.Event), str(r.local_date)
        if not r.placeholder:
            rows.append(_row(r, r.ts, "recorded"))
            continue
        ts: pd.Timestamp | None = None
        method: str | None = None
        for sib in SIBLINGS.get((cur, ev), ()):
            if (cur, day, sib) in timed_by_day:
                ts, method = timed_by_day[(cur, day, sib)], f"sibling:{sib}"
                break
        if ts is None:
            key = (cur, ev, str(r.offset))
            if key in modes and modes[key][1] >= 3 and modes[key][2] >= 0.6:
                ts, method = _at_local(day, modes[key][0], cur), "modal_clock"
        if (
            ts is None
            and (cur, ev) in {("USD", "FOMC Statement"), ("USD", "Federal Funds Rate")}
            and day >= "2013-03-20"
        ):
            ts, method = _at_local(day, "14:00", cur), "standard"
        if ts is None and (cur, ev) in STANDARD:
            ts, method = _at_local(day, STANDARD[(cur, ev)], cur), "standard"
        if ts is None:
            rows.append(_row(r, pd.NaT, "unresolved"))
            continue
        rows.append(_row(r, ts, method or "unresolved"))
    out = pd.DataFrame(rows)
    cov: dict[str, Any] = {"by_currency": {}}
    for cur in CURRENCIES:
        x = out[out["currency"] == cur]
        cov["by_currency"][cur] = {
            "high_impact_rows": len(x),
            "by_method": {
                k: int(v) for k, v in x["time_method"].value_counts().items()
            },
            "unresolved_by_event": {
                k: int(v)
                for k, v in x[x["time_method"] == "unresolved"]["event"]
                .value_counts()
                .items()
            },
            "dst_fix_applied_timed_rows": int(x["dst_fix_applied"].sum()),
        }
    return out, cov


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    src = Path(args.source)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    d = load_source(src)
    cal, cov = build(d)
    cal = cal.sort_values(["local_date", "currency", "event"]).reset_index(drop=True)
    cal_path = out_dir / "historical_high_impact_calendar.csv"
    cal.to_csv(cal_path, index=False)
    cov["source"] = {
        "dataset": "https://huggingface.co/datasets/Ehsanrs2/Forex_Factory_Calendar",
        "file": "forex_factory_cache.csv",
        "sha256": SOURCE_SHA256,
        "rows": len(d),
        "first_local_date": str(d["local_date"].min()),
        "last_local_date": str(d["local_date"].max()),
    }
    cov["output_sha256"] = _sha(cal_path)
    (out_dir / "calendar_coverage.json").write_text(json.dumps(cov, indent=1) + "\n")
    print(json.dumps(cov, indent=1))


if __name__ == "__main__":
    main()
