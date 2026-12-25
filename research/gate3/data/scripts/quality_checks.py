#!/usr/bin/env python3
"""Quality checks for the Gate 3 Parquet dataset. Writes quality_report.json.

Checks per series: coverage, duplicate timestamps, OHLC consistency, zero/negative prices,
spikes (isolated bad ticks), large jumps, missing bars vs the expected session grid
(weekends excluded; FX/metals/oil session ~ Sun 17:00 - Fri 17:00 New York), weekend bars,
flat bars, and for D1 missing weekdays. Cross-source checks vs Yahoo daily / EIA spot.
"""

import glob, json, os
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PQ = os.path.join(ROOT, "parquet")
TF_MIN = {"M15": 15, "H1": 60, "H4": 240}


def spike_flags(df, k=8.0, floor=0.0015):
    """Bar whose high (low) sticks out above (below) both neighbours by more than
    max(floor, k * median H1 range) and is reversed by the next bar."""
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    rng = pd.Series(h - l)
    med = rng.rolling(24 * 20, min_periods=200).median().bfill().values
    thr = np.maximum(floor * c, k * med)
    up = np.zeros(len(df), bool)
    dn = np.zeros(len(df), bool)
    up[1:-1] = h[1:-1] - np.maximum(h[:-2], h[2:]) > thr[1:-1]
    dn[1:-1] = np.minimum(l[:-2], l[2:]) - l[1:-1] > thr[1:-1]
    return up | dn


def jump_flags(df, k=15.0, floor=0.01):
    c = df["close"]
    r = np.log(c).diff().abs()
    med = r.rolling(24 * 20, min_periods=200).median().bfill()
    thr = np.maximum(floor, k * med * 1.4826 * 5)  # robust scale proxy
    return (r > thr).values


def expected_missing(ts, minutes, crypto=False):
    """Missing bars on the regular grid between consecutive bars, excluding closures.
    A gap counts as a closure if it spans the weekend (>= 24h and includes Saturday UTC)
    or is a daily maintenance break (<= 90 min for oil/metals)."""
    t = pd.DatetimeIndex(ts)
    if len(t) < 2:
        return 0, 0, []
    d = (t[1:] - t[:-1]).total_seconds() / 60
    step = minutes
    gaps = np.where(d > step * 1.5)[0]
    missing = 0
    closure_gaps = 0
    internal = []
    for i in gaps:
        a, b = t[i], t[i + 1]
        span_h = (b - a).total_seconds() / 3600
        if crypto:
            n = int(round((b - a).total_seconds() / 60 / step)) - 1
            missing += max(n, 0)
            internal.append((str(a), str(b), round(span_h, 2)))
            continue
        # weekend: gap includes a Saturday in New York and lasts > 20h
        days = pd.date_range(
            a.tz_convert("America/New_York").normalize(),
            b.tz_convert("America/New_York").normalize(),
            freq="D",
        )
        weekend = span_h >= 20 and any(x.dayofweek == 5 for x in days)
        daily_break = span_h <= 1.75 and not weekend
        if weekend or daily_break:
            closure_gaps += 1
            continue
        n = int(round((b - a).total_seconds() / 60 / step)) - 1
        missing += max(n, 0)
        internal.append((str(a), str(b), round(span_h, 2)))
    internal.sort(key=lambda x: -x[2])
    return missing, len(internal), internal[:8]


def check_series(path, sym, tf, source, crypto=False):
    df = pd.read_parquet(path)
    ts = pd.DatetimeIndex(df["ts"])
    res = {
        "symbol": sym,
        "tf": tf,
        "source": source,
        "rows": int(len(df)),
        "start": str(ts.min()),
        "end": str(ts.max()),
        "duplicate_ts": int(ts.duplicated().sum()),
        "sorted": bool(ts.is_monotonic_increasing),
    }
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    nonpos = (o <= 0) | (h <= 0) | (l <= 0) | (c <= 0)
    res["nonpositive_prices"] = int(nonpos.sum())
    if nonpos.any():
        res["nonpositive_examples"] = [str(x) for x in ts[nonpos.values][:5]]
    bad = (
        (h < l) | (h < o - 1e-12) | (h < c - 1e-12) | (l > o + 1e-12) | (l > c + 1e-12)
    )
    res["ohlc_inconsistent"] = int(bad.sum())
    res["nan_prices"] = int(
        df[["open", "high", "low", "close"]].isna().any(axis=1).sum()
    )
    res["flat_bars"] = int(((h == l) & (o == c)).sum())
    ny = ts.tz_convert("America/New_York")
    res["bars_saturday_ny"] = (
        int((ny.dayofweek == 5).sum()) if not crypto else int((ts.dayofweek == 5).sum())
    )
    if tf in TF_MIN:
        sp = spike_flags(df)
        res["spike_bars"] = int(sp.sum())
        res["spike_examples"] = [str(x) for x in ts[sp][:6]]
        jf = jump_flags(df)
        res["large_jumps"] = int(jf.sum())
        res["jump_examples"] = [str(x) for x in ts[jf][:6]]
        miss, ngaps, top = expected_missing(ts, TF_MIN[tf], crypto)
        res["missing_bars_excl_closures"] = int(miss)
        res["internal_gaps"] = int(ngaps)
        res["largest_internal_gaps"] = top
        # expected bars estimate
        res["missing_pct_of_expected"] = round(100 * miss / max(len(df) + miss, 1), 3)
    if tf == "D1":
        if "trading_date" in df.columns:
            days = pd.DatetimeIndex(pd.to_datetime(df["trading_date"]))
        else:
            days = ts.tz_convert("UTC").normalize().tz_localize(None)
        res["duplicate_days"] = int(days.duplicated().sum())
        alld = (
            pd.bdate_range(days.min(), days.max())
            if not crypto
            else pd.date_range(days.min(), days.max())
        )
        missing = alld.difference(days)
        res["missing_weekdays" if not crypto else "missing_days"] = int(len(missing))
        by_year = pd.Series(missing.year).value_counts().sort_index()
        res["missing_days_by_year"] = {int(k): int(v) for k, v in by_year.items()}
        # largest close-to-close moves (roll gaps / shocks)
        r = np.log(c).diff()
        big = r.abs().sort_values(ascending=False).head(6)
        res["largest_daily_moves"] = [
            {"date": str(days[i].date()), "log_ret": round(float(r.iloc[i]), 4)}
            for i in big.index
        ]
        if "n_m1" in df.columns:
            res["thin_days_lt_300_m1"] = int((df["n_m1"] < 300).sum())
    return res


def cross_check(sym, other_path, other_name, date_col=None):
    p = os.path.join(PQ, "histdata", sym, f"{sym}_D1.parquet")
    if not os.path.exists(p) or not os.path.exists(other_path):
        return None
    a = pd.read_parquet(p)
    a["d"] = pd.to_datetime(a["trading_date"])
    b = pd.read_parquet(other_path)
    if date_col:
        b["d"] = pd.to_datetime(b[date_col])
    elif other_name == "yahoo_D1" and sym not in (
        "XAUUSD",
        "XAGUSD",
        "WTI",
        "BRENT",
        "NATGAS",
    ):
        b["d"] = pd.to_datetime(b["ts"].dt.tz_convert("Europe/London").dt.date)
    else:
        b["d"] = pd.to_datetime(b["ts"].dt.tz_convert("UTC").dt.date)
    if "close" not in b.columns and "value" in b.columns:
        b = b.rename(columns={"value": "close"})
    b = b.drop_duplicates("d", keep="last")
    if "close" not in b.columns and "value" in b.columns:
        b = b.rename(columns={"value": "close"})
    if other_name == "yahoo_D1" and sym not in (
        "XAUUSD",
        "XAGUSD",
        "WTI",
        "BRENT",
        "NATGAS",
    ):
        # Yahoo FX daily bars are stamped at 00:00 London of day D; open==close ~= price at
        # 00:00 UTC at the START of D. Compare with HistData H1 close at 00:00 UTC on D.
        h = pd.read_parquet(os.path.join(PQ, "histdata", sym, f"{sym}_H1.parquet"))
        end = h["ts"] + pd.Timedelta(hours=1)
        sel = end.dt.hour == 0
        a = pd.DataFrame(
            {"d": pd.to_datetime(end[sel].dt.date), "close": h.loc[sel, "close"].values}
        )
        other_name = "yahoo_D1 (FX compared at 00:00 UTC)"
    m = (
        a[["d", "close"]]
        .merge(b[["d", "close"]], on="d", suffixes=("_a", "_b"))
        .dropna()
    )
    if len(m) < 50:
        return {"other": other_name, "overlap_days": int(len(m))}
    ratio = m["close_a"] / m["close_b"]
    rel = (ratio / ratio.median() - 1).abs()
    ra = np.log(m["close_a"]).diff()
    rb = np.log(m["close_b"]).diff()
    return {
        "other": other_name,
        "overlap_days": int(len(m)),
        "overlap_start": str(m["d"].min().date()),
        "overlap_end": str(m["d"].max().date()),
        "median_ratio": round(float(ratio.median()), 5),
        "median_abs_rel_diff_pct": round(float(rel.median() * 100), 4),
        "p99_abs_rel_diff_pct": round(float(rel.quantile(0.99) * 100), 4),
        "days_rel_diff_gt_1pct": int((rel > 0.01).sum()),
        "daily_return_corr": round(float(ra.corr(rb)), 4),
        "daily_return_corr_2015plus": round(
            float(ra[m["d"] >= "2015-01-01"].corr(rb[m["d"] >= "2015-01-01"])), 4
        ),
        "daily_return_corr_pre2015": round(
            float(ra[m["d"] < "2015-01-01"].corr(rb[m["d"] < "2015-01-01"])), 4
        ),
    }


def main():
    report = {"series": [], "cross_checks": {}}
    for d in sorted(glob.glob(os.path.join(PQ, "histdata", "*"))):
        sym = os.path.basename(d)
        for tf in ["M15", "H1", "H4", "D1"]:
            p = os.path.join(d, f"{sym}_{tf}.parquet")
            if os.path.exists(p):
                report["series"].append(check_series(p, sym, tf, "histdata"))
                print("checked", sym, tf, flush=True)
    for tf in ["M15", "H1", "H4", "D1"]:
        p = os.path.join(PQ, "binance", "BTCUSD", f"BTCUSD_{tf}.parquet")
        if os.path.exists(p):
            report["series"].append(
                check_series(p, "BTCUSD", tf, "binance", crypto=True)
            )
    for d in sorted(glob.glob(os.path.join(PQ, "histdata", "*"))):
        sym = os.path.basename(d)
        cc = cross_check(
            sym, os.path.join(PQ, "yahoo", sym, f"{sym}_D1.parquet"), "yahoo_D1"
        )
        if cc:
            report["cross_checks"][sym] = cc
    for sym, eia in [("WTI", "EIA_WTI_SPOT"), ("BRENT", "EIA_BRENT_SPOT")]:
        cc = cross_check(
            sym, os.path.join(PQ, "macro", eia + ".parquet"), eia, date_col="date"
        )
        if cc:
            report["cross_checks"][sym + "_vs_eia"] = cc
    # BTC vs Yahoo
    p = os.path.join(PQ, "binance", "BTCUSD", "BTCUSD_D1.parquet")
    y = os.path.join(PQ, "yahoo", "BTCUSD", "BTCUSD_D1.parquet")
    if os.path.exists(p) and os.path.exists(y):
        a = pd.read_parquet(p)
        b = pd.read_parquet(y)
        a["d"] = a["ts"].dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize()
        b["d"] = b["ts"].dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize()
        m = (
            a[["d", "close"]]
            .merge(b[["d", "close"]], on="d", suffixes=("_a", "_b"))
            .dropna()
        )
        rel = (m["close_a"] / m["close_b"] - 1).abs()
        report["cross_checks"]["BTCUSD"] = {
            "other": "yahoo_BTC-USD_D1",
            "overlap_days": int(len(m)),
            "median_abs_rel_diff_pct": round(float(rel.median() * 100), 4),
            "daily_return_corr": round(
                float(np.log(m.close_a).diff().corr(np.log(m.close_b).diff())), 4
            ),
        }
    with open(os.path.join(ROOT, "quality_report.json"), "w") as f:
        json.dump(report, f, indent=1, default=str)
    print("QUALITY DONE")


if __name__ == "__main__":
    main()
