#!/usr/bin/env python3
"""Build UTC OHLC Parquet files from the raw downloads.

Outputs (under parquet/):
  histdata/<SYM>/<SYM>_<TF>.parquet   TF in M1, M15, H1, H4, D1   (bid prices, HistData)
  binance/BTCUSD/BTCUSD_<TF>.parquet TF in M15, H1, H4, D1       (Binance BTCUSDT spot, last trade)
  yahoo/<SYM>/<SYM>_D1.parquet                                   (second-source daily, cross-check only)
  macro/<SERIES>.parquet                                         (EIA / FRED reference and rates)

Timestamps: 'ts' is the bar OPEN time, tz-aware UTC.
HistData clock: verified empirically to be New York time EXCEPT in the weeks when US and EU
daylight-saving dates differ, when it runs one hour behind New York. That equals
London local time minus 5 hours, so UTC = localize(ts + 5h, Europe/London) -> UTC.
D1 for FX/metals/oil: trading day 17:00 -> 17:00 America/New_York, ts = session start in UTC,
labelled by the session END date in NY (trading_date). BTC D1: UTC calendar day.
"""

import glob, io, json, os, sys, zipfile
from multiprocessing import Pool
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
RAW = os.path.join(ROOT, "raw")
OUT = os.path.join(ROOT, "parquet")
BUILD_INFO = {}

FX_LIKE = None  # all histdata symbols use NY-17:00 trading day

SWITCH = pd.Timestamp(
    "2019-01-01"
)  # source clock convention changes between 2018-11 and 2019-03


def histdata_to_utc(naive: pd.Series) -> pd.DatetimeIndex:
    """HistData source clock -> UTC.
    Before 2019: source clock == America/New_York local time (verified: 08:30 NY news spikes
      sit at 08:30 on the source clock in the 2007-2018 US/EU DST-mismatch weeks).
    From 2019: source clock == Europe/London local time minus 5 h (verified: spikes stay at
      08:30 New York in the 2019-2026 mismatch weeks only under this rule).
    Outside mismatch weeks both rules agree."""
    naive = pd.Series(naive).reset_index(drop=True)
    out = pd.Series(pd.NaT, index=naive.index, dtype="datetime64[ns, UTC]")
    pre = naive < SWITCH
    if pre.any():
        loc = naive[pre].dt.tz_localize(
            "America/New_York", ambiguous="NaT", nonexistent="NaT"
        )
        out[pre] = loc.dt.tz_convert("UTC")
    post = ~pre
    if post.any():
        lon = naive[post] + pd.Timedelta(hours=5)
        loc = lon.dt.tz_localize("Europe/London", ambiguous="NaT", nonexistent="NaT")
        out[post] = loc.dt.tz_convert("UTC")
    return pd.DatetimeIndex(out)


def read_histdata(sym):
    files = sorted(glob.glob(os.path.join(RAW, "histdata", sym, "*.zip")))
    parts = []
    bad = []
    for f in files:
        try:
            z = zipfile.ZipFile(f)
            name = [n for n in z.namelist() if n.endswith(".csv")][0]
            df = pd.read_csv(
                z.open(name),
                sep=";",
                header=None,
                names=["t", "open", "high", "low", "close", "volume"],
                dtype={"t": str},
            )
            parts.append(df)
        except Exception as e:
            bad.append((os.path.basename(f), str(e)))
    df = pd.concat(parts, ignore_index=True)
    naive = pd.to_datetime(df["t"], format="%Y%m%d %H%M%S", errors="coerce")
    info = {
        "files": len(files),
        "bad_files": bad,
        "raw_rows": int(len(df)),
        "unparsable_ts": int(naive.isna().sum()),
    }
    df = df.drop(columns="t")
    df["naive"] = naive
    df = df.dropna(subset=["naive"])
    # duplicates on the source clock
    df = df.sort_values("naive", kind="stable")
    dup = df["naive"].duplicated(keep=False)
    info["duplicate_source_ts"] = int(df["naive"].duplicated().sum())
    if dup.any():
        g = df[dup].groupby("naive")[["open", "high", "low", "close"]]
        info["duplicate_conflicting"] = int((g.nunique().max(axis=1) > 1).sum())
    else:
        info["duplicate_conflicting"] = 0
    df = df.drop_duplicates("naive", keep="last")
    ts = histdata_to_utc(df["naive"])
    info["dst_unresolved_dropped"] = int(ts.isna().sum())
    df = df[ts.notna()].copy()
    df["ts"] = ts[ts.notna()]
    df = df.sort_values("ts", kind="stable")
    info["duplicate_utc_ts"] = int(df["ts"].duplicated().sum())
    df = df.drop_duplicates("ts", keep="last")
    nonpos = (df[["open", "high", "low", "close"]] <= 0).any(axis=1)
    info["nonpositive_rows_dropped"] = int(nonpos.sum())
    df = df[~nonpos]
    ny = pd.DatetimeIndex(df["ts"]).tz_convert("America/New_York")
    dow = ny.dayofweek
    wknd = (dow == 5) | ((dow == 4) & (ny.hour >= 17)) | ((dow == 6) & (ny.hour < 17))
    info["weekend_window_rows_dropped"] = int(wknd.sum())
    df = df[~wknd]
    df = df.reset_index(drop=True)
    # Bad-tick filter: a bar is bad if its close deviates > 8% from the median close of the
    # +/-30 neighbouring bars AND it is isolated (<= 10 consecutive flagged bars). Sustained
    # moves (e.g. CHFJPY 2015-01-15 SNB, oil Apr-2020) are kept. Known corrupt block
    # AUDJPY 2005-05-01..2005-05-15 (mixed 0.68 / 135 / 82 prints) is dropped entirely.
    med = df["close"].rolling(61, center=True, min_periods=10).median()
    flag = (
        ((df["close"] / med - 1).abs() > 0.08)
        | ((df["high"] / med - 1) > 0.08)
        | ((1 - df["low"] / med) > 0.08)
    )
    grp = (flag != flag.shift()).cumsum()
    runlen = flag.groupby(grp).transform("size")
    bad = flag & (runlen <= 10)
    if sym in ("WTI", "BRENT", "XAGUSD", "XAUUSD"):
        bad = pd.Series(
            False, index=df.index
        )  # genuine extreme moves in commodities; flag only
    if sym == "AUDJPY":
        t = df["ts"]
        bad = bad | (
            (t >= pd.Timestamp("2005-05-01", tz="UTC"))
            & (t < pd.Timestamp("2005-05-16", tz="UTC"))
        )
    info["bad_tick_rows_dropped"] = int(bad.sum())
    info["bad_tick_examples"] = [str(x) for x in df.loc[bad, "ts"].head(12)]
    df = df[~bad]
    out = df[["ts", "open", "high", "low", "close", "volume"]].reset_index(drop=True)
    for c in ["open", "high", "low", "close", "volume"]:
        out[c] = out[c].astype("float64")
    out["volume"] = (
        np.nan
    )  # HistData volume column is always 0 -> no volume information
    return out, info


AGG = {"open": "first", "high": "max", "low": "min", "close": "last"}


def resample_fixed(m1, rule):
    g = m1.set_index("ts").resample(rule, label="left", closed="left")
    o = g.agg(AGG)
    o["n_m1"] = g["close"].count()
    o = o[o["n_m1"] > 0].reset_index()
    return o


def resample_fx_daily(m1):
    idx = m1.set_index("ts")
    ny = idx.index.tz_convert("America/New_York")
    shifted = ny.tz_localize(None) + pd.Timedelta(hours=7)  # 17:00 NY -> 00:00 next day
    key = shifted.normalize()
    g = idx.groupby(key)
    o = g.agg(AGG)
    o["n_m1"] = g["close"].count()
    # session start = trading_date - 1 day + 17:00 NY
    start_naive = o.index - pd.Timedelta(days=1) + pd.Timedelta(hours=17)
    start = start_naive.tz_localize(
        "America/New_York", ambiguous="NaT", nonexistent="shift_forward"
    ).tz_convert("UTC")
    o.insert(0, "ts", start)
    o.insert(1, "trading_date", o.index.date)
    o = o.reset_index(drop=True)
    o = o[o["ts"].notna()]
    # drop Saturday-labelled sessions if any stray bars exist (label Sat = Fri 17:00 -> Sat 17:00)
    lab_dow = pd.to_datetime(o["trading_date"]).dt.dayofweek
    o = o[~lab_dow.isin([5, 6])]  # stray weekend-labelled sessions (early years)
    return o.reset_index(drop=True)


def write(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_parquet(path, index=False, compression="zstd")


def build_histdata(sym):
    m1, info = read_histdata(sym)
    d = os.path.join(OUT, "histdata", sym)
    write(m1, os.path.join(d, f"{sym}_M1.parquet"))
    for tf, rule in [("M15", "15min"), ("H1", "1h"), ("H4", "4h")]:
        write(resample_fixed(m1, rule), os.path.join(d, f"{sym}_{tf}.parquet"))
    write(resample_fx_daily(m1), os.path.join(d, f"{sym}_D1.parquet"))
    info["m1_rows"] = int(len(m1))
    print(sym, json.dumps(info), flush=True)
    return sym, info


def read_binance(tf):
    rows = []
    for f in sorted(glob.glob(os.path.join(RAW, "binance", tf, "*.zip"))):
        z = zipfile.ZipFile(f)
        name = z.namelist()[0]
        raw = z.read(name)
        first = raw.split(b"\n", 1)[0]
        hdr = 0 if first[:1].isdigit() else 1
        df = pd.read_csv(
            io.BytesIO(raw), header=None, skiprows=hdr, usecols=[0, 1, 2, 3, 4, 5]
        )
        df.columns = ["t", "open", "high", "low", "close", "volume"]
        t = df["t"].astype("int64")
        unit = np.where(t > 10**14, 1000, 1)  # microseconds from 2025 -> ms
        df["ts"] = pd.to_datetime(t // unit, unit="ms", utc=True)
        rows.append(df.drop(columns="t"))
    df = pd.concat(rows, ignore_index=True).sort_values("ts")
    dups = int(df["ts"].duplicated().sum())
    df = df.drop_duplicates("ts", keep="last").reset_index(drop=True)
    return df[["ts", "open", "high", "low", "close", "volume"]], dups


def build_binance():
    info = {}
    d = os.path.join(OUT, "binance", "BTCUSD")
    for tf, name in [("15m", "M15"), ("1h", "H1"), ("1d", "D1")]:
        df, dups = read_binance(tf)
        info[name] = {"rows": int(len(df)), "duplicates_removed": dups}
        write(df, os.path.join(d, f"BTCUSD_{name}.parquet"))
        if name == "H1":
            h4 = resample_fixed(df.assign(volume=df["volume"]), "4h")
            h4 = h4.rename(columns={"n_m1": "n_h1"})
            # volume for H4 = sum
            v = df.set_index("ts")["volume"].resample("4h").sum()
            h4["volume"] = v.reindex(pd.DatetimeIndex(h4["ts"])).values
            write(h4, os.path.join(d, "BTCUSD_H4.parquet"))
    print("BTCUSD", json.dumps(info), flush=True)
    return info


def build_yahoo():
    info = {}
    for f in sorted(glob.glob(os.path.join(RAW, "yahoo", "*.json"))):
        sym = os.path.basename(f)[:-5]
        j = json.load(open(f))
        res = j["chart"]["result"]
        if not res:
            continue
        r = res[0]
        if "timestamp" not in r:
            continue
        q = r["indicators"]["quote"][0]
        df = pd.DataFrame(
            {
                "ts": pd.to_datetime(r["timestamp"], unit="s", utc=True),
                "open": q["open"],
                "high": q["high"],
                "low": q["low"],
                "close": q["close"],
                "volume": q.get("volume"),
            }
        )
        df["date"] = df["ts"].dt.date
        df = df.dropna(subset=["open", "high", "low", "close"])
        info[sym] = {
            "rows": int(len(df)),
            "yahoo_symbol": r["meta"].get("symbol"),
            "exchange_tz": r["meta"].get("exchangeTimezoneName"),
        }
        write(df, os.path.join(OUT, "yahoo", sym, f"{sym}_D1.parquet"))
    return info


def build_macro():
    info = {}
    d = os.path.join(OUT, "macro")
    os.makedirs(d, exist_ok=True)
    for f in sorted(glob.glob(os.path.join(RAW, "macro", "EIA_*.xls"))):
        name = os.path.basename(f)[:-4]
        df = pd.read_excel(f, sheet_name="Data 1", skiprows=2)
        df.columns = ["date", "value"]
        df["date"] = pd.to_datetime(df["date"])
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        df = df.dropna()
        write(df, os.path.join(d, name + ".parquet"))
        info[name] = {
            "rows": int(len(df)),
            "start": str(df.date.min().date()),
            "end": str(df.date.max().date()),
        }
    for f in sorted(glob.glob(os.path.join(RAW, "macro", "*.csv"))):
        name = os.path.basename(f)[:-4]
        df = pd.read_csv(f)
        df.columns = ["date", "value"]
        df["date"] = pd.to_datetime(df["date"])
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        df = df.dropna()
        write(df, os.path.join(d, name + ".parquet"))
        info[name] = {
            "rows": int(len(df)),
            "start": str(df.date.min().date()),
            "end": str(df.date.max().date()),
        }
    # WTI curve slope from EIA futures contracts 1..4 (ends 2024-04-05: EIA discontinued)
    c = {}
    for i in range(1, 5):
        c[i] = pd.read_parquet(os.path.join(d, f"EIA_WTI_FUT_C{i}.parquet")).set_index(
            "date"
        )["value"]
    curve = pd.DataFrame({f"c{i}": c[i] for i in range(1, 5)}).dropna(
        subset=["c1", "c2"]
    )
    curve["spread_c2_c1"] = curve["c2"] - curve["c1"]
    curve["slope_c2_c1_pct"] = (curve["c2"] / curve["c1"] - 1) * 100
    curve["backwardation"] = curve["c1"] > curve["c2"]
    curve = curve.reset_index()
    write(curve, os.path.join(d, "WTI_CURVE_EIA.parquet"))
    info["WTI_CURVE_EIA"] = {
        "rows": int(len(curve)),
        "start": str(curve.date.min().date()),
        "end": str(curve.date.max().date()),
    }
    # carry: 3m interbank rate differential per FX pair, monthly, percent p.a.
    rates = {}
    for ccy in ["USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"]:
        rates[ccy] = pd.read_parquet(
            os.path.join(d, f"RATE_{ccy}_3M.parquet")
        ).set_index("date")["value"]
    syms = sorted(
        os.path.basename(p) for p in glob.glob(os.path.join(RAW, "histdata", "*"))
    )
    out = []
    for s in syms:
        b, q = s[:3], s[3:]
        if b in rates and q in rates:
            df = pd.DataFrame({"base_rate": rates[b], "quote_rate": rates[q]}).dropna()
            df["diff_base_minus_quote"] = df["base_rate"] - df["quote_rate"]
            df = df.reset_index()
            df.insert(0, "symbol", s)
            out.append(df)
    carry = pd.concat(out, ignore_index=True)
    write(carry, os.path.join(d, "CARRY_3M_DIFF.parquet"))
    info["CARRY_3M_DIFF"] = {
        "rows": int(len(carry)),
        "pairs": int(carry.symbol.nunique()),
        "start": str(carry.date.min().date()),
        "end": str(carry.date.max().date()),
    }
    return info


def main():
    syms = sorted(
        os.path.basename(p)
        for p in glob.glob(os.path.join(RAW, "histdata", "*"))
        if os.path.isdir(p)
    )
    if len(sys.argv) > 1:
        syms = sys.argv[1:]
    info = {"histdata": {}}
    with Pool(4) as pool:
        for sym, i in pool.imap_unordered(build_histdata, syms):
            info["histdata"][sym] = i
    info["binance"] = build_binance()
    info["yahoo"] = build_yahoo()
    info["macro"] = build_macro()
    with open(os.path.join(ROOT, "build_info.json"), "w") as f:
        json.dump(info, f, indent=1, default=str)
    print("BUILD DONE", flush=True)


if __name__ == "__main__":
    main()
