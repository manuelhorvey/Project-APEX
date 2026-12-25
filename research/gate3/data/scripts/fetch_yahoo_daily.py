#!/usr/bin/env python3
"""Download Yahoo Finance daily chart JSON (free, unofficial chart API) as an independent
second source for cross-checking. Raw JSON -> raw/yahoo/<APEX symbol>.json.
Note: Yahoo FX 'daily' bars and commodity futures (GC=F, SI=F, CL=F, BZ=F) are proxies."""

import os, time, json
import requests

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "raw", "yahoo")
MAP = {
    "EURUSD": "EURUSD=X",
    "GBPUSD": "GBPUSD=X",
    "USDJPY": "USDJPY=X",
    "USDCHF": "USDCHF=X",
    "AUDUSD": "AUDUSD=X",
    "NZDUSD": "NZDUSD=X",
    "USDCAD": "USDCAD=X",
    "EURGBP": "EURGBP=X",
    "EURJPY": "EURJPY=X",
    "EURCHF": "EURCHF=X",
    "EURAUD": "EURAUD=X",
    "EURNZD": "EURNZD=X",
    "EURCAD": "EURCAD=X",
    "GBPJPY": "GBPJPY=X",
    "GBPCHF": "GBPCHF=X",
    "GBPAUD": "GBPAUD=X",
    "GBPCAD": "GBPCAD=X",
    "GBPNZD": "GBPNZD=X",
    "AUDJPY": "AUDJPY=X",
    "AUDCHF": "AUDCHF=X",
    "AUDCAD": "AUDCAD=X",
    "AUDNZD": "AUDNZD=X",
    "NZDJPY": "NZDJPY=X",
    "NZDCHF": "NZDCHF=X",
    "NZDCAD": "NZDCAD=X",
    "CADJPY": "CADJPY=X",
    "CADCHF": "CADCHF=X",
    "CHFJPY": "CHFJPY=X",
    "XAUUSD": "GC=F",
    "XAGUSD": "SI=F",
    "WTI": "CL=F",
    "BRENT": "BZ=F",
    "XAUUSD_SPOT": "XAUUSD=X",
    "BTCUSD": "BTC-USD",
    "NATGAS": "NG=F",
}


def main():
    os.makedirs(ROOT, exist_ok=True)
    for sym, y in MAP.items():
        dest = os.path.join(ROOT, f"{sym}.json")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{y}?period1=0&period2=9999999999&interval=1d&events=div%2Csplit"
        for i in range(4):
            try:
                r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
                if r.status_code == 200 and '"timestamp"' in r.text:
                    open(dest, "w").write(r.text)
                    n = len(
                        json.loads(r.text)["chart"]["result"][0].get("timestamp", [])
                    )
                    print(sym, y, "ok", n, flush=True)
                    break
                print(sym, y, "status", r.status_code, flush=True)
            except Exception as e:
                print(sym, "err", e, flush=True)
            time.sleep(3 * (i + 1))
        time.sleep(0.5)


if __name__ == "__main__":
    main()
