#!/usr/bin/env python3
"""Download free HistData.com ASCII M1 files (no account needed).

Yearly zip for completed years, monthly zips for the current year.
Usage: python fetch_histdata.py [--symbols EURUSD,...] [--start 2000] [--workers 6]
Files land in raw/histdata/<SYMBOL>/<zipname>. Skips files already present.
"""

import argparse, os, re, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests

BASE = "https://www.histdata.com"
PAGE = (
    BASE
    + "/download-free-forex-historical-data/?/ascii/1-minute-bar-quotes/{pair}{suffix}"
)
GET = BASE + "/get.php"
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "raw", "histdata")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ProjectAPEX-research"}

SYMBOLS = {
    # APEX symbol -> histdata pair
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

_local = threading.local()


def session():
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
        _local.s.headers.update(UA)
    return _local.s


def list_periods(pair):
    """Return list of (suffix, datemonth) available for pair."""
    r = session().get(PAGE.format(pair=pair, suffix=""), timeout=60)
    r.raise_for_status()
    found = sorted(
        set(
            re.findall(
                rf"1-minute-bar-quotes/{pair}/(\d{{4}})(?:/(\d{{1,2}}))?", r.text
            )
        )
    )
    out = []
    for y, m in found:
        if m:
            out.append((f"/{y}/{int(m)}", f"{y}{int(m):02d}"))
        else:
            out.append((f"/{y}", y))
    return out


def download(sym, pair, suffix, datemonth, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 1000:
        return "skip"
    url = PAGE.format(pair=pair, suffix=suffix)
    for attempt in range(6):
        try:
            s = session()
            r = s.get(url, timeout=60)
            m = re.search(r'name="tk" id="tk" value="([^"]*)"', r.text)
            if not m or not m.group(1):
                raise RuntimeError("no token")
            data = {
                "tk": m.group(1),
                "date": datemonth[:4],
                "datemonth": datemonth,
                "platform": "ASCII",
                "timeframe": "M1",
                "fxpair": pair.upper(),
            }
            p = s.post(GET, data=data, headers={"Referer": url}, timeout=180)
            if p.status_code == 200 and p.content[:2] == b"PK":
                tmp = dest + ".part"
                with open(tmp, "wb") as f:
                    f.write(p.content)
                os.replace(tmp, dest)
                return "ok"
            raise RuntimeError(f"bad response {p.status_code} {len(p.content)}")
        except Exception as e:
            err = e
            time.sleep(2 * (attempt + 1))
    return f"FAIL {err}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--start", type=int, default=2000)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    jobs = []
    for sym in a.symbols.split(","):
        pair = SYMBOLS[sym]
        d = os.path.join(ROOT, sym)
        os.makedirs(d, exist_ok=True)
        try:
            periods = list_periods(pair)
        except Exception as e:
            print(sym, "LIST FAIL", e, flush=True)
            continue
        for suffix, dm in periods:
            if int(dm[:4]) < a.start:
                continue
            dest = os.path.join(d, f"HISTDATA_{sym}_M1_{dm}.zip")
            jobs.append((sym, pair, suffix, dm, dest))
        print(sym, "periods", len(periods), flush=True)
    print("jobs", len(jobs), flush=True)
    fails = []
    done = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(download, *j): j for j in jobs}
        for f in as_completed(futs):
            j = futs[f]
            res = f.result()
            done += 1
            if res.startswith("FAIL"):
                fails.append((j[0], j[3], res))
            if done % 25 == 0 or res.startswith("FAIL"):
                print(f"{done}/{len(jobs)} {j[0]} {j[3]} {res}", flush=True)
    print("DONE fails:", fails, flush=True)


if __name__ == "__main__":
    main()
