"""Emit markdown tables (cell summary + all nominated configs) from saved results."""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[0]
PAIRS = ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "NZDUSD", "USDCAD"]
res = {s: json.loads((OUT / "results" / f"{s}.json").read_text()) for s in PAIRS}


def pct(x):
    return f"{x * 100:+.1f}%"


def sk(d):
    return ", ".join(f"{k}={v}" for k, v in (d or {}).items()) or "none"


lines = []
lines.append(
    "| Pair | Horizon | Profile | Cell verdict | Reported config | Dev-OOS Sharpe 1x / 1.5x / 2x | OOS return | OOS max DD | OOS roll 5d / 20d DD | OOS trades | WF-selection OOS Sharpe | DSR | Holdout Sharpe | Holdout return | Holdout max DD | Holdout trades | Holdout label |"
)
lines.append("|" + "---|" * 17)
for s in PAIRS:
    for h in ("swing", "intraday"):
        for pid, pn in (
            ("exness-standard-cent", "Cent"),
            ("exness-standard", "Standard"),
        ):
            c = res[s]["horizons"][h][pid]
            b = [
                n
                for n in c["nominated"]
                if n["spec_id"] == c["best_candidate"]
                and n["timeframe"] == c["best_timeframe"]
            ][0]
            o = b["oos_1x"]
            cs = b["cost_stress"]
            ho = b["holdout_oneshot"]
            lines.append(
                f"| {s} | {h} | {pn} | **{c['cell_verdict']}** | {b['timeframe']} {b['spec_id']}{'†' if b['reopened'] else ''} | {o['sharpe']:+.2f} / {cs['1.5x']['sharpe']:+.2f} / {cs['2.0x']['sharpe']:+.2f} | {pct(o['total_return'])} | {o['max_drawdown'] * 100:.1f}% | {o['max_rolling_5d_dd'] * 100:.1f}% / {o['max_rolling_20d_dd'] * 100:.1f}% | {o['trade_count']} | {b['wf_selection_oos']['oos_sharpe']:+.2f} | {b['dsr_full_study']['dsr']:.4f} | {ho['sharpe']:+.2f} | {pct(ho['total_return'])} | {ho['max_drawdown'] * 100:.1f}% | {ho['trade_count']} | {'clean' if ho['holdout_status'] == 'clean' else 'partially contaminated'} |"
            )
lines.append("")
lines.append(
    "† = REOPENED family (clean holdout). Others are Gate 3 families (partially contaminated holdout)."
)
lines.append("")
lines.append(
    "| Pair | Horizon | Profile | Nominated config | Verdict | Dev-OOS Sharpe 1x / 1.5x / 2x | OOS max DD | OOS roll 5d / 20d | OOS trades | OOS skips | Holdout Sharpe | Holdout return | Holdout DD | Holdout roll 5d / 20d | Holdout trades | Holdout skips | DSR |"
)
lines.append("|" + "---|" * 17)
for s in PAIRS:
    for h in ("swing", "intraday"):
        for pid, pn in (
            ("exness-standard-cent", "Cent"),
            ("exness-standard", "Standard"),
        ):
            for b in res[s]["horizons"][h][pid]["nominated"]:
                o = b["oos_1x"]
                cs = b["cost_stress"]
                ho = b["holdout_oneshot"]
                lines.append(
                    f"| {s} | {h} | {pn} | {b['timeframe']} {b['spec_id']}{'†' if b['reopened'] else ''} | {b['verdict']} | {o['sharpe']:+.2f} / {cs['1.5x']['sharpe']:+.2f} / {cs['2.0x']['sharpe']:+.2f} | {o['max_drawdown'] * 100:.1f}% | {o['max_rolling_5d_dd'] * 100:.1f}% / {o['max_rolling_20d_dd'] * 100:.1f}% | {o['trade_count']} | {sk(o['skips'])} | {ho['sharpe']:+.2f} | {pct(ho['total_return'])} | {ho['max_drawdown'] * 100:.1f}% | {ho['max_rolling_5d_dd'] * 100:.1f}% / {ho['max_rolling_20d_dd'] * 100:.1f}% | {ho['trade_count']} | {sk(ho['skips'])} | {b['dsr_full_study']['dsr']:.4f} |"
                )
(OUT / "results" / "tables.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
