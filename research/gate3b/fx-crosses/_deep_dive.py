import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / "results"
s = json.loads((OUT / "summary.json").read_text())
print(
    f"Total trials: {s['total_trials']} | Annual SR var: {s['sharpe_annual_variance']}"
)

top = [
    ("GBPJPY", "exness-standard-cent", "H4"),
    ("NZDJPY", "exness-standard", "H4"),
    ("NZDJPY", "exness-standard-cent", "D1"),
    ("EURJPY", "exness-standard-cent", "D1"),
    ("AUDJPY", "exness-standard-cent", "D1"),
    ("AUDJPY", "exness-standard", "H4"),
    ("EURGBP", "exness-standard-cent", "D1"),
    ("CHFJPY", "exness-standard-cent", "D1"),
    ("AUDCAD", "exness-standard-cent", "D1"),
    ("GBPCHF", "exness-standard-cent", "H4"),
]
for sym, pid, tf in top:
    d = json.loads((OUT / f"{sym}.json").read_text())
    tfd = d["profiles"][pid]["timeframes"][tf]
    bfc = tfd["best_fixed_config"]
    m = bfc["oos_metrics"]
    ho = tfd["holdout"]
    print(f"\n=== {sym} | {pid} | {tf} | {bfc['id']} (reopened={bfc['reopened']}) ===")
    print(
        f"  OOS: SR={m['sharpe']} ret={m['total_return']:.1%} cagr={m['cagr']:.1%} maxDD={m['max_drawdown']:.1%} r5d={m['rolling_5d_dd']:.1%} r20d={m['rolling_20d_dd']:.1%} tr={m['trade_count']} WR={m['win_rate']:.1%} PF={m['profit_factor']:.2f}"
    )
    print(f"  Skips: {m['skip_counts']}")
    print(
        f"  Benchmarks OOS: T03={tfd['benchmarks_oos']['T03_HIST_MEAN']['sharpe']} T01={tfd['benchmarks_oos']['T01_BASE']['sharpe']} BH={tfd['benchmarks_oos']['BUY_AND_HOLD']['sharpe']}"
    )
    print(
        "  Cost stress OOS: "
        + ", ".join(
            f"{k}:{v['sharpe']}" for k, v in tfd["cost_sensitivity_oos"].items()
        )
    )
    print(
        "  Param sens: "
        + ", ".join(
            f"{x['id']}:{x['sharpe']}(tr={x['trade_count']})"
            for x in tfd["param_sensitivity_oos"]
        )
    )
    print(
        "  Regimes: "
        + ", ".join(
            f"{k}:SR={v['sharpe']}({v['share']:.0%})"
            for k, v in tfd["best_regime_breakdown"].items()
        )
    )
    wf = tfd["family_wf_oos"][bfc["family"]]["oos_metrics"]
    print(
        f"  Family WF-IS-selected OOS: SR={wf['sharpe']} ret={wf['total_return']:.1%} maxDD={wf['max_drawdown']:.1%} tr={wf['trade_count']}"
    )
    if ho.get("evaluated"):
        hm = ho["metrics_by_cost"]
        print(
            f"  Holdout ({ho['contamination_label']}): "
            + ", ".join(
                f"{k}:SR={v['sharpe']}(ret={v['total_return']:.1%},dd={v['max_drawdown']:.1%},r5d={v['rolling_5d_dd']:.1%},r20d={v['rolling_20d_dd']:.1%},tr={v['trade_count']})"
                for k, v in hm.items()
            )
        )
