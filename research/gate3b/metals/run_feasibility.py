"""Quantify Exness Standard vs Exness Standard Cent min-lot feasibility on XAUUSD & XAGUSD."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from common import (
    HOLDOUT_START_TS,
    RESULTS_DIR,
    WF_CONFIGS,
    load_metals_data,
    load_profiles,
)


def main() -> None:
    profiles = load_profiles()
    rows = []

    for tf in ["D1", "H4", "H1", "M15"]:
        dev_start = WF_CONFIGS[tf]["dev_start"]
        data = load_metals_data(["XAUUSD", "XAGUSD"], tf, start_utc=dev_start)
        for sym in ["XAUUSD", "XAGUSD"]:
            df = data[sym]
            df = df[df["ts"] < HOLDOUT_START_TS].reset_index(drop=True)
            h = df["high"].to_numpy(dtype=np.float64)
            lo = df["low"].to_numpy(dtype=np.float64)
            c = df["close"].to_numpy(dtype=np.float64)
            prev_c = np.roll(c, 1)
            prev_c[0] = c[0]
            tr = np.maximum(h - lo, np.maximum(np.abs(h - prev_c), np.abs(lo - prev_c)))
            atr14 = pd.Series(tr).rolling(14).mean().dropna().to_numpy()

            for prof_name, prof in profiles.items():
                spec = prof.get_symbol(sym)
                min_lot = float(spec.volume_min)
                contract = float(spec.contract_size)
                # Value per $1 price move at 0.01 lot = contract * 0.01 (both XAUUSD and XAGUSD profit in USD)
                usd_per_price_at_min = contract * min_lot
                risk_1atr = atr14 * usd_per_price_at_min
                risk_15atr = 1.5 * atr14 * usd_per_price_at_min
                pct_blocked_1atr = float(np.mean(risk_1atr > 5.0) * 100.0)
                pct_blocked_15atr = float(np.mean(risk_15atr > 5.0) * 100.0)
                rows.append(
                    {
                        "symbol": sym,
                        "timeframe": tf,
                        "profile": prof_name,
                        "contract_size_oz": contract,
                        "min_lot": min_lot,
                        "min_lot_oz": contract * min_lot,
                        "median_atr14_usd": round(float(np.median(atr14)), 4),
                        "p90_atr14_usd": round(float(np.percentile(atr14, 90)), 4),
                        "median_risk_1atr_usd": round(float(np.median(risk_1atr)), 2),
                        "median_risk_15atr_usd": round(float(np.median(risk_15atr)), 2),
                        "pct_bars_blocked_1atr": round(pct_blocked_1atr, 2),
                        "pct_bars_blocked_15atr": round(pct_blocked_15atr, 2),
                    }
                )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "feasibility.json"
    out_path.write_text(json.dumps(rows, indent=2))
    df_out = pd.DataFrame(rows)
    print(df_out.to_string(index=False))


if __name__ == "__main__":
    main()
