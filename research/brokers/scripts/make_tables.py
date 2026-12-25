"""Renders markdown tables from feasibility.json (for feasibility.md)."""

import json
from pathlib import Path

JsonDict = dict[str, object]

HERE = Path(__file__).resolve().parent.parent  # research/brokers
with (HERE / "feasibility.json").open() as fh:
    d = json.load(fh)
KS = ["0.5", "1.0", "1.5"]
order = list(d["market"].keys())


def mark(x: JsonDict) -> str:
    if x["status"] == "NOT_OFFERED":
        return "not offered"
    return "PASS" if x["tradeable"] else "FAIL"


lines = []
lines.append("| Instrument | D1 ATR14 | Last bar (UTC) | Data |")
lines.append("|---|---|---|---|")
for c in order:
    m = d["market"][c]
    proxy = f" (proxy: {m['proxy']})" if m["proxy"] else ""
    extra = "" if m["source_file"].startswith("data/") else " [data_extra]"
    lines.append(
        f"| {c} | {m['atr14_d1']:.6g} | {m['last_bar_utc'][:10]} |"
        f" {m['yahoo_symbol']}{proxy}{extra} |"
    )
lines.append("")
for pid, res in d["results"].items():
    lines.append(f"### {pid}")
    lines.append("")
    lines.append(
        "| Instrument | Broker symbol | Min-lot risk 0.5x ATR | 1x ATR | 1.5x ATR"
        " | Result 0.5x / 1x / 1.5x (gross)"
        " | Result 0.5x / 1x / 1.5x (incl. published costs)"
        " | Max stop within $5 (x ATR) | Equity needed for 1% at 1x ATR |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for c in order:
        g = res[c]["gross"]
        w = res[c]["with_costs"]
        if not g["1.0"]["offered"]:
            lines.append(f"| {c} | — | — | — | — | not offered | not offered | — | — |")
            continue
        risk = [f"${g[k]['min_lot_stop_risk_usd']:.2f}" for k in KS]
        rg = " / ".join(mark(g[k]) for k in KS)
        if w["1.0"]["min_lot_rt_cost_usd"] is None:
            rw = "costs unknown"
        else:
            rw = " / ".join(mark(w[k]) for k in KS)
            totals = [
                w[k]["min_lot_stop_risk_usd"] + w[k]["min_lot_rt_cost_usd"] for k in KS
            ]
            rw += " (" + ", ".join(f"${t:.2f}" for t in totals) + ")"
        lines.append(
            f"| {c} | {g['1.0']['broker_symbol']} | {' | '.join(risk)}"
            f" | {rg} | {rw}"
            f" | {g['1.0']['max_stop_in_atr_within_budget']:.2f}"
            f" | ${g['1.0']['equity_usd_needed_for_1pct']:,.0f} |"
        )
    lines.append("")
# summary counts
lines.append("### Pass counts (gross, out of instruments offered)")
lines.append("")
lines.append("| Profile | Offered | 0.5x ATR pass | 1x ATR pass | 1.5x ATR pass |")
lines.append("|---|---|---|---|---|")
for pid, res in d["results"].items():
    off = [c for c in order if res[c]["gross"]["1.0"]["offered"]]
    cnt = [sum(res[c]["gross"][k]["tradeable"] for c in off) for k in KS]
    lines.append(
        f"| {pid} | {len(off)}/{len(order)} | "
        + " | ".join(f"{x}/{len(off)}" for x in cnt)
        + " |"
    )
with (HERE / "feasibility_tables.md").open("w") as fh:
    fh.write("\n".join(lines) + "\n")
print("\n".join(lines))
