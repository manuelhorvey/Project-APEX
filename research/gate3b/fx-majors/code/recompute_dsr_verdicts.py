"""Recompute exact Bailey & Lopez de Prado (2014) DSR using annualized Sharpe and full 4,568-trial variance.

Does NOT re-run any backtests or touch holdout data again — reads the saved one-shot results/<SYM>.json
and trials_ledger.jsonl strictly as a post-processing fix for the sharpe_per_bar key mismatch.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apexbt.validation import deflated_sharpe_ratio
from data_loader import BARS_PER_YEAR, MAJORS
from runner_holdout import _sanitize_json, _verdict_for_cell

OUT_DIR = Path(__file__).resolve().parents[0]


def main() -> None:
    lines = (OUT_DIR / "trials_ledger.jsonl").read_text(encoding="utf-8").splitlines()
    recs = [json.loads(l) for l in lines if l.strip()]
    total_n_trials = len(recs)

    # Annualized Sharpe across all dev_screen & wf_is trials
    sr_ann_all = np.array(
        [
            float(r.get("sharpe", 0.0))
            for r in recs
            if r.get("stage") in ("dev_screen", "wf_is")
            and np.isfinite(float(r.get("sharpe", 0.0)))
        ],
        dtype=np.float64,
    )
    sr_var_ann = float(np.var(sr_ann_all, ddof=1))

    summary_rows: list[dict[str, Any]] = []
    for sym in MAJORS:
        p = OUT_DIR / "results" / f"{sym}.json"
        sym_out = json.loads(p.read_text(encoding="utf-8"))
        sym_out["study_total_trials"] = total_n_trials
        sym_out["study_sr_var_annualized"] = round(sr_var_ann, 6)

        for horizon in ("swing", "intraday"):
            for pid in ("exness-standard-cent", "exness-standard"):
                cell = sym_out["horizons"][horizon][pid]
                for item in cell["nominated"]:
                    tf = item["timeframe"]
                    bpy = BARS_PER_YEAR[tf]
                    sr_ann = float(item["oos_1x"]["sharpe"])
                    st = item["oos_1x_stats"]
                    n_obs = max(10, int(st.get("n_obs", 10)))
                    skew = float(st.get("skewness", 0.0))
                    kurt = float(st.get("excess_kurtosis", 0.0))
                    dsr_res = deflated_sharpe_ratio(
                        observed_sr=sr_ann,
                        n_trials=total_n_trials,
                        n_obs=n_obs,
                        skew=skew,
                        excess_kurtosis=kurt,
                        sr_var=sr_var_ann,
                        annualized=True,
                        bars_per_year=bpy,
                    )
                    item["dsr_full_study"] = {
                        "dsr": round(float(dsr_res.dsr), 6),
                        "expected_max_sr_ann": round(float(dsr_res.expected_max_sr), 4),
                        "observed_sr_ann": round(sr_ann, 4),
                        "n_trials": total_n_trials,
                        "n_obs": n_obs,
                        "sr_var_ann": round(sr_var_ann, 6),
                    }
                    verdict, reason = _verdict_for_cell(
                        item,
                        item["wf_selection_oos"],
                        item["holdout_oneshot"],
                        item["benchmarks_oos"],
                        float(dsr_res.dsr),
                    )
                    item["verdict"] = verdict
                    item["verdict_reason"] = reason

                rank_order = {"ADMIT-CANDIDATE": 2, "WATCHLIST": 1, "NO TRADE": 0}
                best_item = max(
                    cell["nominated"],
                    key=lambda x: (
                        rank_order[x["verdict"]],
                        float(x["oos_1x"]["sharpe"]),
                    ),
                )
                cell["cell_verdict"] = best_item["verdict"]
                cell["best_candidate"] = best_item["spec_id"]
                cell["best_timeframe"] = best_item["timeframe"]
                cell["verdict_reason"] = best_item["verdict_reason"]

                summary_rows.append(
                    {
                        "symbol": sym,
                        "horizon": horizon,
                        "profile": pid,
                        "verdict": best_item["verdict"],
                        "spec_id": best_item["spec_id"],
                        "family": best_item["family"],
                        "reopened": best_item["reopened"],
                        "timeframe": best_item["timeframe"],
                        "wf_oos_sharpe": best_item["wf_selection_oos"]["oos_sharpe"],
                        "oos_1x_sharpe": best_item["oos_1x"]["sharpe"],
                        "oos_15x_sharpe": best_item["cost_stress"]["1.5x"]["sharpe"],
                        "oos_20x_sharpe": best_item["cost_stress"]["2.0x"]["sharpe"],
                        "oos_return": best_item["oos_1x"]["total_return"],
                        "oos_max_dd": best_item["oos_1x"]["max_drawdown"],
                        "oos_5d_dd": best_item["oos_1x"]["max_rolling_5d_dd"],
                        "oos_20d_dd": best_item["oos_1x"]["max_rolling_20d_dd"],
                        "oos_trades": best_item["oos_1x"]["trade_count"],
                        "dsr": best_item["dsr_full_study"]["dsr"],
                        "expected_max_sr": best_item["dsr_full_study"][
                            "expected_max_sr_ann"
                        ],
                        "ho_status": best_item["holdout_oneshot"]["holdout_status"],
                        "ho_sharpe": best_item["holdout_oneshot"]["sharpe"],
                        "ho_return": best_item["holdout_oneshot"]["total_return"],
                        "ho_max_dd": best_item["holdout_oneshot"]["max_drawdown"],
                        "ho_5d_dd": best_item["holdout_oneshot"]["max_rolling_5d_dd"],
                        "ho_20d_dd": best_item["holdout_oneshot"]["max_rolling_20d_dd"],
                        "ho_trades": best_item["holdout_oneshot"]["trade_count"],
                        "skips_oos": best_item["oos_1x"].get("skips", {}),
                        "reason": best_item["verdict_reason"],
                    }
                )

        p.write_text(json.dumps(_sanitize_json(sym_out), indent=2), encoding="utf-8")

    summary_doc = {
        "total_trials": total_n_trials,
        "sr_var_ann": round(sr_var_ann, 6),
        "expected_max_sr_ann_global": summary_rows[0]["expected_max_sr"],
        "rows": summary_rows,
    }
    (OUT_DIR / "results" / "summary.json").write_text(
        json.dumps(_sanitize_json(summary_doc), indent=2), encoding="utf-8"
    )

    print(
        f"Total trials: {total_n_trials} | sr_var_ann={sr_var_ann:.4f} | E[max SR]={summary_rows[0]['expected_max_sr']:.3f}"
    )
    print(
        f"{'SYM':6s} {'HOR':8s} {'PROF':4s} {'VERDICT':15s} {'TF':3s} {'SPEC':26s} {'OOS1x':>7s} {'1.5x':>7s} {'DSR':>7s} {'HO_SR':>7s} {'HO_RET':>7s} {'HO_DD':>6s} {'HO_ST':6s}"
    )
    for r in summary_rows:
        pr = "CENT" if "cent" in r["profile"] else "STD"
        hst = "CLEAN" if r["ho_status"] == "clean" else "CONTAM"
        print(
            f"{r['symbol']:6s} {r['horizon']:8s} {pr:4s} {r['verdict']:15s} {r['timeframe']:3s} {r['spec_id']:26s} "
            f"{r['oos_1x_sharpe']:+7.3f} {r['oos_15x_sharpe']:+7.3f} {r['dsr']:7.4f} "
            f"{r['ho_sharpe']:+7.3f} {r['ho_return'] * 100:+6.1f}% {r['ho_max_dd'] * 100:5.1f}% {hst:6s}"
        )


if __name__ == "__main__":
    main()
