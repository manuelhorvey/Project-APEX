"""Run the canonical trade-management evaluation and write hashed results."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.trade_management.reconciliation import canonical_eval as ce
from research.trade_management.spec import VARIANTS

PRIOR_PROJECT_TRIALS = (
    42014  # research/gate3b/Z-audit/audit_btc.json total_trials_all_incl_fixes
)
PRIOR_VAR_SR_ANN = 1.7548  # same source, var_sr_ann_all_clipped10

_C: dict[str, Any] = {}


def _init(gate3: str, exness: str, source: str) -> None:
    cands, prov = ce.load_candidates(Path(gate3), Path(exness), source)
    _C["cands"] = {c.candidate_id: c for c in cands}
    _C["prov"] = prov


def _task(
    args: tuple[str, str, float, bool],
) -> tuple[str, str, float, bool, dict[str, Any], float]:
    cid, vid, mult, full = args
    c = _C["cands"][cid]
    variant = next(v for v in VARIANTS if v["variant_id"] == vid)
    t0 = time.time()
    sim = ce.simulate(
        c, ce.build_policy(variant), cost_mult=mult, end=None if full else ce.DEV_END
    )
    return cid, vid, mult, full, sim, time.time() - t0


def folds_for(c: object) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    total = (ce.DEV_END - c.oos_start).total_seconds()
    return [
        (
            c.oos_start + pd.Timedelta(seconds=total * k / ce.N_FOLDS),
            c.oos_start + pd.Timedelta(seconds=total * (k + 1) / ce.N_FOLDS),
        )
        for k in range(ce.N_FOLDS)
    ]


def strip(m: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in m.items() if k not in ("daily_returns", "daily_index")}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gate3", default="/workspace/apex-research/gate3/data")
    ap.add_argument("--exness", default="/workspace/apex-research/exness-data/parquet")
    ap.add_argument("--source", choices=["gate3", "exness"], default="gate3")
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--candidates", default="")
    ap.add_argument("--study-b-trials", type=int, default=126)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    cands, prov = ce.load_candidates(Path(args.gate3), Path(args.exness), args.source)
    if args.candidates:
        keep = set(args.candidates.split(","))
        cands = [c for c in cands if c.candidate_id in keep]
    vids = [str(v["variant_id"]) for v in VARIANTS]
    tasks = []
    for c in cands:
        for vid in vids:
            tasks.append((c.candidate_id, vid, 1.0, False))
            tasks.append((c.candidate_id, vid, 1.5, False))
            tasks.append((c.candidate_id, vid, 2.0, False))
            tasks.append(
                (c.candidate_id, vid, 1.0, True)
            )  # full series incl. 2025+ consistency
    # heavy first
    weight = {"M15": 3, "H1": 2, "H4": 1, "D1": 0}
    tf = {c.candidate_id: c.timeframe for c in cands}
    tasks.sort(key=lambda t: -weight[tf[t[0]]])

    sims: dict[tuple[str, str, float, bool], dict[str, Any]] = {}
    ledger: list[dict[str, Any]] = []
    t_all = time.time()
    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init,
        initargs=(args.gate3, args.exness, args.source),
    ) as pool:
        for cid, vid, mult, full, sim, el in pool.map(_task, tasks):
            sims[(cid, vid, mult, full)] = sim
            ledger.append(
                {
                    "candidate_id": cid,
                    "variant_id": vid,
                    "cost_mult": mult,
                    "window": "full_incl_2025plus" if full else "development_lt_2025",
                    "elapsed_s": round(el, 2),
                    "positions": len(ce.positions_from_trades(sim["trades"])),
                    "applied_tm_proposals": sim["applied"],
                }
            )
            print(
                f"{cid} {vid} x{mult} {'full' if full else 'dev'} {el:.1f}s", flush=True
            )

    results: dict[str, Any] = {"candidates": {}}
    trial_sharpes_daily: list[float] = []
    for c in cands:
        folds = folds_for(c)
        cres: dict[str, Any] = {
            "symbol": c.symbol,
            "timeframe": c.timeframe,
            "profile_id": c.profile_id,
            "oos_start": str(c.oos_start),
            "dev_end": str(ce.DEV_END),
            "folds": [[str(a), str(b)] for a, b in folds],
            "variants": {},
        }
        daily_matrix: dict[str, pd.Series] = {}
        for vid in vids:
            vres: dict[str, Any] = {}
            for mult, key in ((1.0, "cost_1x"), (1.5, "cost_1_5x"), (2.0, "cost_2x")):
                sim = sims[(c.candidate_id, vid, mult, False)]
                m = ce.window_metrics(sim, c.oos_start, ce.DEV_END, c.ann)
                vres[key] = strip(m)
                vres[key]["applied_tm_proposals"] = sim["applied"]
                if mult == 1.0:
                    daily_matrix[vid] = pd.Series(
                        m["daily_returns"],
                        index=pd.to_datetime(m["daily_index"], utc=True),
                    )
                    vres["folds"] = [
                        strip(ce.window_metrics(sim, a, b, c.ann)) for a, b in folds
                    ]
                    r = np.asarray(m["daily_returns"], dtype=float)
                    if len(r) > 2 and np.std(r, ddof=1) > 0:
                        trial_sharpes_daily.append(
                            float(np.mean(r) / np.std(r, ddof=1))
                        )
            full = sims[(c.candidate_id, vid, 1.0, True)]
            last = pd.Timestamp(full["equity"].index[-1]) + pd.Timedelta(days=1)
            vres["holdout_2025plus_consistency"] = strip(
                ce.window_metrics(full, ce.DEV_END, last, c.ann)
            )
            cres["variants"][vid] = vres
        # paired bootstrap vs baseline
        base_daily = daily_matrix[ce.BASELINE]
        for vid in vids:
            if vid == ce.BASELINE:
                continue
            joined = pd.concat(
                [daily_matrix[vid], base_daily], axis=1, keys=["v", "b"]
            ).fillna(0.0)
            cres["variants"][vid]["paired_sharpe_diff_vs_baseline"] = (
                ce.stationary_bootstrap_diff(
                    joined["v"].to_numpy(), joined["b"].to_numpy(), c.ann
                )
            )
        mat = pd.DataFrame(daily_matrix).fillna(0.0)
        try:
            pbo = ce.cscv_pbo(mat, n_blocks=10).to_dict()
            cres["cscv_pbo"] = {
                k: v for k, v in pbo.items() if k not in ("logits", "oos_rank_pcts")
            }
        except Exception as exc:
            cres["cscv_pbo"] = {"error": repr(exc)}
        results["candidates"][c.candidate_id] = cres

    n_canon = len(ledger)
    n_primary = len(cands) * len(vids)
    counts = {
        "canonical_primary_dev_1x": n_primary,
        "canonical_cost_stress_dev": n_primary * 2,
        "canonical_full_incl_2025plus": n_primary,
        "canonical_total_simulations": n_canon,
        "study_b_primary_trials_executed_cached": args.study_b_trials,
        "study_a_real_data_trials_found": 0,
        "prior_project_trials": PRIOR_PROJECT_TRIALS,
    }
    n_tm_union = 162 + 162  # both pre-registered 162-run designs, counted in full
    counts["n_trials_tm_both_designs"] = n_tm_union
    counts["n_trials_project_plus_tm"] = PRIOR_PROJECT_TRIALS + n_tm_union

    # DSR
    var_tm = (
        float(np.var(trial_sharpes_daily, ddof=1))
        if len(trial_sharpes_daily) > 2
        else None
    )
    for cid, cres in results["candidates"].items():
        c = next(x for x in cands if x.candidate_id == cid)
        for vid, vres in cres["variants"].items():
            sim = sims[(cid, vid, 1.0, False)]
            m = ce.window_metrics(sim, c.oos_start, ce.DEV_END, c.ann)
            rets = m["daily_returns"]
            vres["dsr"] = {
                "n_obs_days": len(rets),
                "dsr_n_tm_union_324": round(ce.dsr(rets, n_tm_union, var_tm), 6),
                "dsr_n_project_plus_tm": round(
                    ce.dsr(
                        rets,
                        PRIOR_PROJECT_TRIALS + n_tm_union,
                        PRIOR_VAR_SR_ANN / c.ann,
                    ),
                    6,
                ),
                "dsr_n_18_study_a_style": round(ce.dsr(rets, 18, var_tm), 6),
                "sr_variance_daily_across_canonical_trials": var_tm,
            }
    results["trial_counts"] = counts
    results["data_provenance"] = prov
    results["source"] = args.source

    (out / "results.json").write_text(json.dumps(results, indent=1, default=str) + "\n")
    pd.DataFrame(ledger).to_csv(out / "trial_ledger.csv", index=False)
    hashes = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.iterdir())
        if p.is_file() and p.name != "output_hashes.json"
    }
    (out / "output_hashes.json").write_text(json.dumps(hashes, indent=1) + "\n")
    print("done", round(time.time() - t_all, 1), "s", counts)


if __name__ == "__main__":
    main()
