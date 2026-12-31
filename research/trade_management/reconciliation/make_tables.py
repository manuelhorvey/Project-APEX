import json
import sys
from pathlib import Path

d = json.loads(Path(sys.argv[1]).read_text())
out = []
for cid, c in d["candidates"].items():
    out.append(f"\n#### {cid} ({c['symbol']} {c['timeframe']}, {c['profile_id']})\n")
    out.append(
        f"Development OOS window {c['oos_start'][:10]} to 2024-12-31, 4 folds. CSCV "
        f"PBO across the 18 variants: "
        f"{c['cscv_pbo'].get('pbo', float('nan')):.3f}.\n"
    )
    out.append(
        "| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | Sharpe | Max "
        "DD % | Sharpe 1.5x | Sharpe 2.0x | ΔSharpe vs baseline [95% CI] | Folds "
        "better | DSR N=324 | DSR N=42,338 | 2025+ Sharpe (consistency) | TM "
        "actions applied |"
    )
    out.append("|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|")
    b = c["variants"]["baseline_off"]
    for v, r in c["variants"].items():
        m = r["cost_1x"]
        p = r.get("paired_sharpe_diff_vs_baseline")
        ds = (
            "baseline"
            if p is None
            else f"{p['diff']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}]"
        )
        fw = (
            ""
            if p is None
            else str(
                sum(
                    1
                    for f, g in zip(r["folds"], b["folds"], strict=False)
                    if f.get("sharpe", 0) > g.get("sharpe", 0)
                )
            )
            + "/4"
        )
        ho = r["holdout_2025plus_consistency"].get("sharpe", float("nan"))
        out.append(
            f"| `{v}` | {m['trades']} | {m['expectancy_usd']:+.3f} | "
            f"{m['expectancy_r']:+.3f} | {m['sharpe']:+.3f} | {m['max_dd_pct']:.2f} "
            f"| {r['cost_1_5x']['sharpe']:+.3f} | {r['cost_2x']['sharpe']:+.3f} | "
            f"{ds} | {fw} | {r['dsr']['dsr_n_tm_union_324']:.3f} | "
            f"{r['dsr']['dsr_n_project_plus_tm']:.3f} | {ho:+.3f} | "
            f"{m['applied_tm_proposals']} |"
        )
print("\n".join(out))
