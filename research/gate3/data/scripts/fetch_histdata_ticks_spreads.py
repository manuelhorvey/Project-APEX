#!/usr/bin/env python3
"""Download HistData.com free ASCII TICK files (bid AND ask) month by month and reduce each
month immediately to spread statistics per M15 / H1 / D1 bar. Raw ticks are not kept.

Spread = ask - bid, in price units. Per bar: mean, median, min, max, last (spread at bar close),
and n_ticks. Output: raw/spreads/<SYM>/<SYM>_<YYYYMM>.parquet (long format with column tf).
Usage: python fetch_histdata_ticks_spreads.py --start 2015-01 --workers 5 [--symbols EURUSD,...]
"""

import argparse, io, os, re, time, zipfile, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import requests

BASE = "https://www.histdata.com"
PAGE = (
    BASE
    + "/download-free-forex-historical-data/?/ascii/tick-data-quotes/{pair}/{y}/{m}"
)
GET = BASE + "/get.php"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "raw", "spreads")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ProjectAPEX-research"}

SYMBOLS = {
    "EURUSD": "eurusd",
    "GBPUSD": "gbpusd",
    "USDJPY": "usdjpy",
    "USDCHF": "usdchf",
    "AUDUSD": "audusd",
    "NZDUSD": "nzdusd",
    "USDCAD": "usdcad",
    "EURGBP": "eurgbp",
    "EURJPY": "eurjpy",
    "EURCHF": "eurchf",
    "EURAUD": "euraud",
    "EURNZD": "eurnzd",
    "EURCAD": "eurcad",
    "GBPJPY": "gbpjpy",
    "GBPCHF": "gbpchf",
    "GBPAUD": "gbpaud",
    "GBPCAD": "gbpcad",
    "GBPNZD": "gbpnzd",
    "AUDJPY": "audjpy",
    "AUDCHF": "audchf",
    "AUDCAD": "audcad",
    "AUDNZD": "audnzd",
    "NZDJPY": "nzdjpy",
    "NZDCHF": "nzdchf",
    "NZDCAD": "nzdcad",
    "CADJPY": "cadjpy",
    "CADCHF": "cadchf",
    "CHFJPY": "chfjpy",
    "XAUUSD": "xauusd",
    "XAGUSD": "xagusd",
    "WTI": "wtiusd",
    "BRENT": "bcousd",
}
PRIORITY = [
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "AUDUSD",
    "NZDUSD",
    "USDCAD",
    "XAUUSD",
    "WTI",
    "BRENT",
    "XAGUSD",
]

_local = threading.local()


def session():
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers.update(UA)
    return _local.s


from build_dataset import histdata_to_utc  # shared, verified source-clock conversion


def reduce_ticks(csv_bytes):
    df = pd.read_csv(
        io.BytesIO(csv_bytes),
        header=None,
        names=["t", "bid", "ask", "v"],
        dtype={"t": str},
    )
    naive = pd.to_datetime(
        df["t"].str.slice(0, 15), format="%Y%m%d %H%M%S", errors="coerce"
    )
    ok = naive.notna()
    df = df[ok]
    ts = histdata_to_utc(naive[ok])
    df = df[ts.notna()].copy()
    df["ts"] = ts[ts.notna()]
    df["spread"] = df["ask"] - df["bid"]
    n_neg = int((df["spread"] < 0).sum())
    df = df[df["spread"] >= 0]
    df = df.sort_values("ts", kind="stable")
    out = []
    idx = df.set_index("ts")
    for tf, rule in [("M15", "15min"), ("H1", "1h")]:
        g = idx["spread"].resample(rule, label="left", closed="left")
        o = pd.DataFrame(
            {
                "spread_mean": g.mean(),
                "spread_median": g.median(),
                "spread_min": g.min(),
                "spread_max": g.max(),
                "spread_close": g.last(),
                "n_ticks": g.count(),
            }
        )
        o = o[o["n_ticks"] > 0].reset_index()
        o.insert(0, "tf", tf)
        out.append(o)
    ny = idx.index.tz_convert("America/New_York").tz_localize(None) + pd.Timedelta(
        hours=7
    )
    key = ny.normalize()
    g = idx["spread"].groupby(key)
    o = pd.DataFrame(
        {
            "spread_mean": g.mean(),
            "spread_median": g.median(),
            "spread_min": g.min(),
            "spread_max": g.max(),
            "spread_close": g.last(),
            "n_ticks": g.count(),
        }
    )
    start_naive = o.index - pd.Timedelta(days=1) + pd.Timedelta(hours=17)
    o.insert(
        0,
        "ts",
        start_naive.tz_localize(
            "America/New_York", ambiguous="NaT", nonexistent="shift_forward"
        ).tz_convert("UTC"),
    )
    o = o.reset_index(drop=True)
    o.insert(0, "tf", "D1")
    out.append(o)
    res = pd.concat(out, ignore_index=True)
    return res, {"ticks": int(len(df)), "negative_spread_ticks": n_neg}


def job(sym, y, m):
    d = os.path.join(OUT, sym)
    os.makedirs(d, exist_ok=True)
    dest = os.path.join(d, f"{sym}_{y}{m:02d}.parquet")
    if os.path.exists(dest):
        return sym, y, m, "skip", {}
    pair = SYMBOLS[sym]
    url = PAGE.format(pair=pair, y=y, m=m)
    err = None
    for attempt in range(6):
        try:
            s = session()
            r = s.get(url, timeout=60)
            mt = re.search(r'name="tk" id="tk" value="([^"]*)"', r.text)
            if not mt or not mt.group(1):
                return sym, y, m, "NOTLISTED", {}
            data = {
                "tk": mt.group(1),
                "date": str(y),
                "datemonth": f"{y}{m:02d}",
                "platform": "ASCII",
                "timeframe": "T",
                "fxpair": pair.upper(),
            }
            p = s.post(GET, data=data, headers={"Referer": url}, timeout=300)
            if p.status_code == 200 and p.content[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(p.content))
                name = [n for n in z.namelist() if n.endswith(".csv")][0]
                res, info = reduce_ticks(z.read(name))
                res.to_parquet(dest + ".part", index=False, compression="zstd")
                os.replace(dest + ".part", dest)
                info["zip_bytes"] = len(p.content)
                return sym, y, m, "ok", info
            err = f"bad response {p.status_code}"
        except Exception as e:
            err = str(e)
        time.sleep(3 * (attempt + 1))
    return sym, y, m, f"FAIL {err}", {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--symbols",
        default=",".join(PRIORITY + [s for s in SYMBOLS if s not in PRIORITY]),
    )
    ap.add_argument("--start", default="2015-01")
    ap.add_argument("--end", default="2026-11")
    ap.add_argument("--workers", type=int, default=5)
    a = ap.parse_args()
    sy, sm = map(int, a.start.split("-"))
    ey, em = map(int, a.end.split("-"))
    months = []
    y, m = sy, sm
    while (y, m) <= (ey, em):
        months.append((y, m))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    jobs = [(s, y, m) for s in a.symbols.split(",") for (y, m) in months]
    print("jobs", len(jobs), flush=True)
    done = 0
    stats = {}
    with ThreadPoolExecutor(a.workers) as ex:
        futs = [ex.submit(job, *j) for j in jobs]
        for f in as_completed(futs):
            sym, y, m, res, info = f.result()
            done += 1
            stats[res.split()[0]] = stats.get(res.split()[0], 0) + 1
            if done % 20 == 0 or not res.startswith(("ok", "skip")):
                print(
                    f"{done}/{len(jobs)} {sym} {y}-{m:02d} {res} {info} {stats}",
                    flush=True,
                )
    print("DONE", stats, flush=True)


if __name__ == "__main__":
    main()
