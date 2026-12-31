"""Write RESULTS.md tables for the event_risk / time_stop follow-up."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
RES = HERE / "results"


def f(x: object, n: int = 3) -> str:
    if x is None:
        return "n/a"
    return f"{float(str(x)):+.{n}f}"


def pf(m: dict[str, Any]) -> str:
    v = m["profit_factor"]
    return "n/a" if v is None else f"{v:.2f}"


def best(c: dict[str, Any], prefix: str) -> str:
    ids = [v for v in c["variants"] if v.startswith(prefix)]
    return max(
        ids,
        key=lambda v: (
            c["variants"][v]["cost_1x"]["sharpe"],
            c["variants"][v]["cost_1x"]["expectancy_usd"],
        ),
    )


def row(vid: str, v: dict[str, Any]) -> str:
    m = v["cost_1x"]
    p = v.get("paired_sharpe_diff_vs_baseline")
    ci = (
        "baseline"
        if p is None
        else f"{p['diff']:+.3f} [{p['lo']:+.3f}, {p['hi']:+.3f}]"
    )
    cr = v.get("criteria")
    verdict = "BASELINE" if cr is None else "ADOPTED" if cr["adopted"] else "REJECTED"
    fb = "" if v.get("folds_better") is None else f"{v['folds_better']}/4"
    cells = [
        vid,
        str(m["trades"]),
        f(m["expectancy_usd"]),
        f(m["expectancy_r"]),
        pf(m),
        f(m["sharpe"]),
        f"{m['max_dd_pct']:.2f}",
        f(v["cost_1_5x"]["sharpe"]),
        f(v["cost_2x"]["sharpe"]),
        ci,
        fb,
        f"{v['dsr']['dsr_n_followup_63']:.3f}",
        f"{v['dsr']['dsr_n_tm_family_387']:.3f}",
        f"{v['dsr']['dsr_n_cumulative']:.3f}",
        f(v["holdout_2025plus_consistency"].get("sharpe")),
        str(m["applied_tm_proposals"]),
        verdict,
    ]
    return "| " + " | ".join(cells) + " |"


HEAD = (
    "| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe "
    "| Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] "
    "| Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe "
    "| TM actions applied | Verdict |\n"
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|"
    "---:|---:|---|"
)


def main() -> None:
    d = json.loads((RES / "results.json").read_text())
    out: list[str] = []
    out.append("## Summary: baseline vs best variant of each rule (by OOS Sharpe)\n")
    out.append(
        "| Book | Baseline exp. USD / R | Baseline PF | Baseline Sharpe "
        "| Baseline DD % | Best time_stop | exp. USD / R | PF | Sharpe | DD % "
        "| Best event_risk | exp. USD / R | PF | Sharpe | DD % | PBO | Adopted |"
    )
    out.append(
        "|---|---|---:|---:|---:|---|---|---:|---:|---:|---|---|---:|---:|"
        "---:|---:|---|"
    )
    for cid, c in d["candidates"].items():
        b = c["variants"]["baseline_off"]["cost_1x"]
        ts, er = best(c, "time_stop"), best(c, "event_risk")
        t, e = c["variants"][ts]["cost_1x"], c["variants"][er]["cost_1x"]
        adopted = [
            v
            for v, x in c["variants"].items()
            if (x.get("criteria") or {}).get("adopted")
        ]
        cells = [
            cid,
            f"{f(b['expectancy_usd'])} / {f(b['expectancy_r'])}",
            pf(b),
            f(b["sharpe"]),
            f"{b['max_dd_pct']:.2f}",
            ts,
            f"{f(t['expectancy_usd'])} / {f(t['expectancy_r'])}",
            pf(t),
            f(t["sharpe"]),
            f"{t['max_dd_pct']:.2f}",
            er,
            f"{f(e['expectancy_usd'])} / {f(e['expectancy_r'])}",
            pf(e),
            f(e["sharpe"]),
            f"{e['max_dd_pct']:.2f}",
            f"{c['cscv_pbo'].get('pbo', float('nan')):.3f}",
            ", ".join(adopted) if adopted else "none",
        ]
        out.append("| " + " | ".join(cells) + " |")
    out.append("\n## Criteria failed per configuration\n")
    out.append("| Book | Configuration | Failed criteria |\n|---|---|---|")
    for cid, c in d["candidates"].items():
        for vid, v in c["variants"].items():
            cr = v.get("criteria")
            if cr is None:
                continue
            fails = [k for k, x in cr.items() if k != "adopted" and x is not True]
            joined = ", ".join(fails) if fails else "none"
            out.append(f"| {cid} | {vid} | {joined} |")
    out.append("\n## Per-book detail\n")
    for cid, c in d["candidates"].items():
        pbo = c["cscv_pbo"].get("pbo", float("nan"))
        out.append(
            f"### {cid} ({c['symbol']} {c['timeframe']}, {c['profile_id']})\n\n"
            f"Development OOS window {c['oos_start'][:10]} to 2024-12-31, 4 folds. "
            f"CSCV PBO across baseline + 7 configurations: {pbo:.3f}.\n"
        )
        out.append(HEAD)
        for vid, v in c["variants"].items():
            out.append(row(vid, v))
        out.append("")
    (RES / "tables.md").write_text("\n".join(out) + "\n")
    print("wrote tables")


if __name__ == "__main__":
    main()
