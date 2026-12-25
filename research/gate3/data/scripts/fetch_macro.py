#!/usr/bin/env python3
"""Download free reference series: EIA daily spot and NYMEX WTI futures contracts 1-4,
EIA Henry Hub, FRED oil spot mirrors, and short-term interest rates per currency (carry).
Raw files -> raw/macro/. FRED CSV endpoint needs no key."""

import os, time
import requests

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "raw", "macro")
EIA = {
    "EIA_WTI_SPOT": "https://www.eia.gov/dnav/pet/hist_xls/RWTCd.xls",
    "EIA_BRENT_SPOT": "https://www.eia.gov/dnav/pet/hist_xls/RBRTEd.xls",
    "EIA_WTI_FUT_C1": "https://www.eia.gov/dnav/pet/hist_xls/RCLC1d.xls",
    "EIA_WTI_FUT_C2": "https://www.eia.gov/dnav/pet/hist_xls/RCLC2d.xls",
    "EIA_WTI_FUT_C3": "https://www.eia.gov/dnav/pet/hist_xls/RCLC3d.xls",
    "EIA_WTI_FUT_C4": "https://www.eia.gov/dnav/pet/hist_xls/RCLC4d.xls",
    "EIA_HENRYHUB_SPOT": "https://www.eia.gov/dnav/ng/hist_xls/RNGWHHDd.xls",
}
# OECD 3-month interbank rates, monthly, percent per annum (IMF/OECD via FRED)
FRED = {
    "RATE_USD_3M": "IR3TIB01USM156N",
    "RATE_EUR_3M": "IR3TIB01EZM156N",
    "RATE_GBP_3M": "IR3TIB01GBM156N",
    "RATE_JPY_3M": "IR3TIB01JPM156N",
    "RATE_CHF_3M": "IR3TIB01CHM156N",
    "RATE_AUD_3M": "IR3TIB01AUM156N",
    "RATE_NZD_3M": "IR3TIB01NZM156N",
    "RATE_CAD_3M": "IR3TIB01CAM156N",
    # daily policy / overnight references where available
    "RATE_USD_EFFR": "EFFR",
    "RATE_USD_TB3M": "DTB3",
    "RATE_EUR_ESTR": "ECBESTRVOLWGTTRMDMNRT",
    "RATE_EUR_EONIA": "EONIARATE",
    "RATE_GBP_SONIA": "IUDSOIA",
    "FRED_WTI_SPOT": "DCOILWTICO",
    "FRED_BRENT_SPOT": "DCOILBRENTEU",
}


def get(url, dest):
    for i in range(4):
        try:
            r = requests.get(url, headers={"User-Agent": "curl/8.0"}, timeout=90)
            if r.status_code == 200 and len(r.content) > 200:
                open(dest, "wb").write(r.content)
                return f"ok {len(r.content)}"
            last = f"status {r.status_code}"
        except Exception as e:
            last = str(e)
        time.sleep(3 * (i + 1))
    return "FAIL " + last


def main():
    os.makedirs(ROOT, exist_ok=True)
    for k, u in EIA.items():
        print(k, get(u, os.path.join(ROOT, k + ".xls")), flush=True)
    for k, sid in FRED.items():
        print(
            k,
            sid,
            get(
                f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}",
                os.path.join(ROOT, k + ".csv"),
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
