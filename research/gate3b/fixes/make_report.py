"""Render REPORT.md tables from results_dev_rerun.json."""

from __future__ import annotations

import json
from pathlib import Path

FIX = Path(__file__).resolve().parent
d = json.loads((FIX / "results_dev_rerun.json").read_text())


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def table(rows: list[dict], seasonal: bool) -> str:
    hdr = (
        "| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD "
        "| Trades | Long (n / PnL) | Short (n / PnL) |"
    )
    sep = "|---|---|---|---|---|---|---|---|---|---|---|---|"
    if seasonal:
        hdr += " BST (n / PnL) | GMT (n / PnL) |"
        sep += "---|---|"
    lines = [hdr, sep]
    for r in rows:
        ss = r["side_split"]
        line = (
            f"| {r['version']} | {'20d 6%' if r['breaker'] != 'off' else 'off'} | {r['cost_mult']:.1f}x "
            f"| {r['sharpe']:+.2f} | {pct(r['cagr'])} | {pct(r['total_return'])} | {pct(r['max_drawdown'])} "
            f"| {pct(r['rolling_5d_dd'])} | {pct(r['rolling_20d_dd'])} | {r['trades']} "
            f"| {ss['long']['trades']} / {ss['long']['net_pnl_usd']:+.2f} "
            f"| {ss['short']['trades']} / {ss['short']['net_pnl_usd']:+.2f} |"
        )
        if seasonal:
            se = r["season_split"]
            line += (
                f" {se['BST']['trades']} / {se['BST']['net_pnl_usd']:+.2f} "
                f"| {se['GMT']['trades']} / {se['GMT']['net_pnl_usd']:+.2f} |"
            )
        lines.append(line)
    return "\n".join(lines)


def years(rows: list[dict]) -> str:
    lines = ["| Version | Breaker | ", "|---|---|"]
    ys = sorted({y for r in rows for y in r["by_year_pnl_usd"]})
    lines = [
        "| Version | Breaker | " + " | ".join(ys) + " |",
        "|---|---|" + "---|" * len(ys),
    ]
    for r in rows:
        if r["cost_mult"] != 1.0:
            continue
        lines.append(
            f"| {r['version']} | {'20d 6%' if r['breaker'] != 'off' else 'off'} | "
            + " | ".join(f"{r['by_year_pnl_usd'].get(y, 0.0):+.1f}" for y in ys)
            + " |"
        )
    return "\n".join(lines)


out: list[str] = []
out.append("## Appendix: full tables (generated from `results_dev_rerun.json`)\n")
out.append("### XAUUSD Cent H4 `T01_lb30_atr_trail__GSR_metal_agree`\n")
out.append(table(d["metals"], False))
out.append("\nNet PnL by entry year (USD, 1.0x costs):\n")
out.append(years(d["metals"]))
for strat in ("ORBLON_7_8_time_stop", "ORBASIA_0_6_time_stop"):
    for prof in ("exness-standard-cent", "exness-standard"):
        rows = [
            r for r in d["fx_majors"] if r["strategy"] == strat and r["profile"] == prof
        ]
        out.append(f"\n### USDJPY {prof} M15 `{strat}`\n")
        out.append(table(rows, True))
        out.append("\nNet PnL by entry year (USD, 1.0x costs):\n")
        out.append(years(rows))
out.append("")
(FIX / "tables_appendix.md").write_text("\n".join(out))
print("ok")
