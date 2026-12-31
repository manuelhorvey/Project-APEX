import json
import sys
from pathlib import Path

path = sys.argv[1]
d = json.loads(Path(path).read_text())
variants = list(next(iter(d["candidates"].values()))["variants"].keys())
rows = []
for v in variants:
    if v == "baseline_off":
        continue
    agg = {
        "variant": v,
        "cands": 0,
        "noop": 0,
        "sh_better": 0,
        "exp_better": 0,
        "both": 0,
        "c15_better": 0,
        "dd_ok": 0,
        "ci_pos": 0,
        "folds3": 0,
        "adopt": 0,
        "dsr_max": 0.0,
        "dsr95": 0,
        "adopted_on": [],
    }
    dsh = []
    for cid, c in d["candidates"].items():
        b = c["variants"]["baseline_off"]
        r = c["variants"][v]
        bm, rm = b["cost_1x"], r["cost_1x"]
        agg["cands"] += 1
        if rm["applied_tm_proposals"] == 0:
            agg["noop"] += 1
        dlt = rm["sharpe"] - bm["sharpe"]
        dsh.append(dlt)
        s1 = dlt >= 0.02
        s2 = rm["expectancy_usd"] > bm["expectancy_usd"]
        s3 = (
            r["cost_1_5x"]["sharpe"] > b["cost_1_5x"]["sharpe"]
            and r["cost_1_5x"]["sharpe"] > 0
        )
        s4 = rm["max_dd_pct"] <= max(bm["max_dd_pct"] * 1.10, bm["max_dd_pct"] + 0.50)
        pd_ = r.get("paired_sharpe_diff_vs_baseline", {})
        ci = pd_.get("lo", 0) > 0
        fw = sum(
            1
            for f, g in zip(r["folds"], b["folds"], strict=False)
            if f.get("sharpe", 0) > g.get("sharpe", 0)
        )
        agg["sh_better"] += s1
        agg["exp_better"] += s2
        agg["both"] += s1 and s2
        agg["c15_better"] += s3
        agg["dd_ok"] += s4
        agg["ci_pos"] += ci
        agg["folds3"] += fw >= 3
        dsr = r["dsr"]["dsr_n_tm_union_324"]
        agg["dsr_max"] = max(agg["dsr_max"], dsr)
        agg["dsr95"] += dsr >= 0.95
        # adoption: PLAN criteria 1-4 (criterion 5 needs grid neighbours;
        # N/A for fixed defaults) + CI + DSR
        if (
            s1
            and s2
            and s3
            and s4
            and ci
            and dsr >= 0.95
            and rm["applied_tm_proposals"] > 0
        ):
            agg["adopt"] += 1
            agg["adopted_on"].append(cid)
        agg.setdefault("plan14", 0)
        if s1 and s2 and s3 and s4 and rm["applied_tm_proposals"] > 0:
            agg["plan14"] += 1
            agg.setdefault("plan14_on", []).append(cid)
    agg["mean_dsharpe"] = sum(dsh) / len(dsh)
    rows.append(agg)
print(
    "| Rule | No-op candidates | Mean ΔSharpe vs baseline | Sharpe ≥ base+0.02 | "
    "Expectancy > base | Both | 1.5x cost survives | DD guardrail | PLAN crit. 1-4 "
    "all | Paired CI > 0 | ≥3/4 folds better | Max DSR (N=324) | DSR ≥ 0.95 | "
    "Adopt |"
)
print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for a in rows:
    n = a["cands"]
    print(
        f"| `{a['variant']}` | {a['noop']}/{n} | {a['mean_dsharpe']:+.3f} | "
        f"{a['sh_better']}/{n} | {a['exp_better']}/{n} | {a['both']}/{n} | "
        f"{a['c15_better']}/{n} | {a['dd_ok']}/{n} | {a['plan14']}/{n} "
        f"{','.join(a.get('plan14_on', []))} | {a['ci_pos']}/{n} | "
        f"{a['folds3']}/{n} | {a['dsr_max']:.3f} | {a['dsr95']}/{n} | "
        f"{a['adopt']}/{n} |"
    )
