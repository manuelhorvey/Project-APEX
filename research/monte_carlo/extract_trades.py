"""Extract baseline (initial stop only) per-position OOS trades for the 8 demo books.

Re-runs the canonical trade-management evaluation's baseline simulation
(research/trade_management/reconciliation/canonical_eval.py) and writes one CSV
per book. Read-only with respect to the repo and data.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from research.trade_management.reconciliation import (  # noqa: E402
    canonical_eval as ce,
)

BOOKS = [
    "T09_BTC_D1_CENT",
    "T09_BTC_H4_CENT",
    "T09_BTC_H1_CENT",
    "P2_BTCUSD_ROC_H4_CENT",
    "P3_BTCUSD_VOLEXP_H4_CENT",
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
    "P1_NZDJPY_SQZ_H4_STD",
    "P1_XAUUSD_T09_H4_CENT",
]
out = Path(__file__).resolve().parent / "inputs"
out.mkdir(exist_ok=True)
meta = {}
for source in ("gate3", "exness"):
    cands, prov = ce.load_candidates(
        Path("/workspace/apex-research/gate3/data"),
        Path("/workspace/apex-research/exness-data/parquet"),
        source,
    )
    for c in cands:
        if c.candidate_id not in BOOKS:
            continue
        from apexbt.engine import BacktestEngine

        res = BacktestEngine(c.profile, c.config).run(
            c.data, c.factory(), trade_management_hook=None
        )
        sim = {
            "trades": [
                {
                    "position_id": int(t.position_id),
                    "side": str(getattr(t.side, "value", t.side)),
                    "entry_ts": pd.Timestamp(t.entry_ts),
                    "exit_ts": pd.Timestamp(t.exit_ts),
                    "net": float(t.net_pnl_usd),
                    "gross": float(t.gross_pnl_usd),
                    "risk": float(t.initial_risk_usd),
                    "cost": float(t.spread_slippage_cost_usd)
                    + float(t.commission_usd)
                    - float(t.swap_usd),
                    "reason": t.exit_reason,
                    "bars": int(t.bars_held),
                    "lots": float(t.lots),
                    "entry_price": float(t.entry_price),
                    "stop_price": float(t.stop_price),
                }
                for t in res.trades
            ]
        }
        pos = ce.positions_from_trades(sim["trades"])
        # attach exit ts, side, cost from legs
        legs = {}
        for t in sim["trades"]:
            L = legs.setdefault(
                t["position_id"],
                {
                    "exit_ts": t["exit_ts"],
                    "side": t["side"],
                    "cost": 0.0,
                    "gross": 0.0,
                    "reason": t["reason"],
                },
            )
            L["exit_ts"] = max(L["exit_ts"], t["exit_ts"])
            L["cost"] += t["cost"]
            L["gross"] += t["gross"]
        by = {}
        for t in sim["trades"]:
            by.setdefault(t["position_id"], []).append(t)
        rows = []
        for pid, ts in by.items():
            rows.append(
                {
                    "position_id": pid,
                    "side": ts[0]["side"],
                    "entry_ts": min(x["entry_ts"] for x in ts),
                    "exit_ts": max(x["exit_ts"] for x in ts),
                    "net_usd": sum(x["net"] for x in ts),
                    "gross_usd": sum(x["gross"] for x in ts),
                    "cost_usd": sum(x["cost"] for x in ts),
                    "initial_risk_usd": sum(x["risk"] for x in ts),
                    "exit_reason": ts[-1]["reason"],
                    "legs": len(ts),
                    "lots": ts[0]["lots"],
                    "entry_price": ts[0]["entry_price"],
                    "stop_price": ts[0]["stop_price"],
                }
            )
        df = pd.DataFrame(rows).sort_values("entry_ts")
        df["oos"] = df["entry_ts"] >= c.oos_start
        df.to_csv(out / f"{source}_{c.candidate_id}.csv", index=False)
        o = df[df.oos]
        meta[f"{source}:{c.candidate_id}"] = {
            "symbol": c.symbol,
            "tf": c.timeframe,
            "profile": c.profile_id,
            "oos_start": str(c.oos_start),
            "n_all": len(df),
            "n_oos": len(o),
            "exp_usd_oos": float(o.net_usd.mean()),
            "exp_r_oos": float((o.net_usd / o.initial_risk_usd).mean()),
            "first": str(df.entry_ts.min()),
            "last_exit": str(df.exit_ts.max()),
        }
        print(source, c.candidate_id, meta[f"{source}:{c.candidate_id}"], flush=True)
with (out / "extraction_meta.json").open("w") as fh:
    json.dump(meta, fh, indent=1)
