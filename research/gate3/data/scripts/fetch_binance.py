#!/usr/bin/env python3
"""Download Binance public klines (data.binance.vision) for BTCUSDT as BTCUSD proxy.
Monthly zips from 2017-08; daily zips for the current (incomplete) month.
Raw zips -> raw/binance/<tf>/. No account or API key needed.
"""

import os, io, zipfile, datetime as dt
from concurrent.futures import ThreadPoolExecutor
import requests

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "raw", "binance")
SYM = "BTCUSDT"
TFS = ["1d", "1h", "15m"]


def fetch(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 100:
        return "skip"
    for i in range(5):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 404:
                return "404"
            r.raise_for_status()
            zipfile.ZipFile(io.BytesIO(r.content))  # validate
            with open(dest + ".part", "wb") as f:
                f.write(r.content)
            os.replace(dest + ".part", dest)
            return "ok"
        except Exception as e:
            err = e
    return f"FAIL {err}"


def main():
    today = dt.date.today()
    jobs = []
    for tf in TFS:
        d = os.path.join(ROOT, tf)
        os.makedirs(d, exist_ok=True)
        y, m = 2017, 8
        while (y, m) < (today.year, today.month):
            name = f"{SYM}-{tf}-{y}-{m:02d}.zip"
            jobs.append(
                (
                    f"https://data.binance.vision/data/spot/monthly/klines/{SYM}/{tf}/{name}",
                    os.path.join(d, name),
                )
            )
            m += 1
            if m == 13:
                y, m = y + 1, 1
        day = dt.date(today.year, today.month, 1)
        while day < today:
            name = f"{SYM}-{tf}-{day.isoformat()}.zip"
            jobs.append(
                (
                    f"https://data.binance.vision/data/spot/daily/klines/{SYM}/{tf}/{name}",
                    os.path.join(d, name),
                )
            )
            day += dt.timedelta(days=1)
    res = {}
    with ThreadPoolExecutor(8) as ex:
        for (url, dest), r in zip(jobs, ex.map(lambda j: fetch(*j), jobs)):
            res[r] = res.get(r, 0) + 1
            if r not in ("ok", "skip"):
                print(r, url)
    print("jobs", len(jobs), res)


if __name__ == "__main__":
    main()
