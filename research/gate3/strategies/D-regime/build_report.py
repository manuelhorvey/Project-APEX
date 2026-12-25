"""Build comprehensive Gate 3 Specialist D report.md directly from verified results/*.json."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE / "results"


def load(base: str, tf: str, prof: str) -> dict:
    return json.loads((RES / f"{base}_{tf}_{prof}.json").read_text())


lines: list[str] = []
w = lines.append

w("# Project APEX — Gate 3 Specialist D Report (Regime Filters: Q07, Q01, Q02)")
w("")
w("**Task:** APEX-G3-D  ")
w("**Folder:** research/gate3/strategies/D-regime/  ")
w("**Date:** 2026-12-25  ")
w(
    "**Total Logged Trials (trials_ledger.jsonl):** **7,284** (in_sample: 2,592 | oos: 1,008 | sensitivity: 3,600 | holdout: 84 — exactly 2,220 trials per regime candidate across 12 base x horizon x profile cells, plus 624 benchmark runs)."
)
w("")
w("## 1. Executive Summary & Per-Candidate Verdicts")
w("")
w(
    "All three Gate 2 conditional regime-filter candidates (**Q07** simple ADX + realized-vol percentile, **Q01** 2–3 state strictly causal forward-filtered Gaussian HMM, and **Q02** 2–3 state online DP Nystrup-style Statistical Jump Model) were benchmarked as overlays on identical universes across **two base strategies** (T01_TSMOM trend on 8 multi-asset symbols; BB_REV Bollinger z-score reversion on 6 FX pairs), **three horizons** (D1 swing, H4 swing, H1 intraday), and **two broker profiles** (exness-standard $500 USD vs exness-standard-cent $500 USC). Causality was verified bit-for-bit on all 10 strategy/filter variants via apexbt.verify_no_lookahead() before running experiments, and the locked holdout (2025-01-01 to 2026-11-12/13) was evaluated strictly once per nominated modal configuration."
)
w("")
w(
    "| Candidate | Description | Complexity Role | Verdict | Headline OOS Sharpe Range (Std / Cent) | Headline Holdout Sharpe Range (Std / Cent) | Max DSR (bar > 0.95) | Best RC p vs Base | Best RC p vs Q07 (bar < 0.10) | Core Reason |"
)
w("|---|---|---|---|---|---|---|---|---|---|")
w(
    "| **Q07** | Causal Wilder ADX(14) + 20-bar RV percentile | Baseline filter | **FAIL** | Std: -2.82 to +0.17 / Cent: -2.57 to +0.24 | Std: -3.23 to -0.47 / Cent: -3.17 to +0.46 | 0.049 | 0.001* (D1 best: 0.108) | — (baseline) | Never achieves positive statistically significant OOS edge (max DSR 0.049). Offers modest D1 Cent DD compression (59.1%->34.7% on T01, 22.6%->19.2% on BB_REV), but fails on H4/H1 and inflates T01 turnover +35%..+61%. |"
)
w(
    "| **Q01** | 2–3 state Gaussian HMM (EM IS, forward-filtered OOS) | Challenger vs Q07 | **FAIL** | Std: -2.78 to -0.12 / Cent: -2.78 to +0.28 | Std: -3.40 to +1.15 / Cent: -3.52 to +0.88 | 0.067 | 0.001* (D1 best: 0.235) | 0.170 (never < 0.10) | **Fails Q07 hurdle in all 12 cells** (RC_vsQ07 = 0.170..0.972). Highest whipsaw (4.00–5.28 switches/100 bars), causing the worst T01 turnover blow-up (+19%..+68% trades) and severe H1/holdout degradation (T01 D1 Cent HO = -1.37). |"
)
w(
    "| **Q02** | 2–3 state Statistical Jump Model (DP IS, online DP OOS) | Challenger vs Q07 | **FAIL** | Std: -2.60 to +0.05 / Cent: -2.48 to +0.04 | Std: -3.11 to +1.07 / Cent: -3.01 to +0.48 | 0.011 | 0.000* (D1 best: 0.066) | 0.104 (never < 0.10) | **Fails Q07 hurdle in all 12 cells** (RC_vsQ07 = 0.104..0.868). Successfully cuts regime switches by **60–75%** (1.20–3.04/100 bars) and compresses T01 D1 Cent DD (59.1%->30.7%), but still delivers near-zero/negative net CAGR and max DSR 0.011. |"
)
w("")
w(
    "> *Note on RC_p <= 0.004 vs Base on BB_REV H1:* Those low p-values occur solely because being flat ~55–63% of the time loses *less* money (-50%..-56% CAGR, Sharpe -2.48..-2.82) than an unfiltered base losing -66%..-71% CAGR (Sharpe -2.63..-2.70). All filtered variants lose catastrophically vs FLAT (0.00) and T03 (-0.44..-0.56)."
)
w("")
w("### Top 3 Findings")
w(
    "1. **Complex regime models (Q01 HMM, Q02 Jump Model) fail to beat simple ADX + vol-percentile filtering (Q07):** Across all 12 base x horizon x profile cells, neither Q01 nor Q02 ever achieves a statistically significant improvement over Q07 (White's RC p >= 0.170 for Q01, p >= 0.104 for Q02; Hansen SPA consistent p >= 0.170 and >= 0.104), and Deflated Sharpe Ratio never exceeds 0.067 (vs the 0.95 PASS bar). Gate 2's skepticism — that equity-index HMM/jump-model literature might not transfer to FX/commodities on a $500 retail account — is confirmed."
)
w(
    "2. **Active regime-flattening inflates trend turnover and cannot rescue negative-edge H4/H1 bases:** On H4 and H1, both T01 and BB_REV are overwhelmed by spread/slippage drag (BASE OOS Sharpe -0.09 to -2.70). Because Q07 and Q01 switch regimes 3.25–5.28 times per 100 symbol-bars, closing positions on regime transitions increases T01 trade count by +19%..+68% (up to 1,414 trades/yr on H1 Cent). Q02's jump penalty cuts switches by **60–75%** (1.20–3.04/100 bars) and keeps turnover lowest of all three filters, validating Nystrup et al.'s persistence property — yet reduced whipsaw alone does not create positive risk-adjusted alpha."
)
w(
    "3. **Account sizing feasibility (Exness Standard vs Exness Standard Cent) dominates D1 outcomes:** On D1, Exness Standard ($500 USD, 0.01 min lot) skips 3,976 T01 signals and 581 BB_REV signals for MIN_LOT_EXCEEDS_BUDGET, leaving only 39–82 trades over 12 years (4.8%–26.9% exposure). Exness Standard Cent unlocks full participation (587–620 D1 trades), where regime filtering's only practical value is **drawdown compression** on D1 (T01 DD 59.1% -> 30.7%–34.7%; BB_REV DD 22.6% -> 14.9%–19.2%), still insufficient for a PASS."
)
w("")

w("## 2. Complete OOS Walk-Forward Metrics (All 12 Cells)")
w("")
w(
    "All metrics are computed on stitched strictly-causal rolling OOS folds (12 folds per cell; D1 & H4 dev 2011-01-01..2024-12-31, H1 dev 2018-01-01..2024-12-31), net of real/profile spreads and slippage under fixed owner risk limits (1% risk/trade, 2% aggregate cap, max 4 positions, 2.5% daily DD halt)."
)
w("")

for base in ["T01", "BB_REV"]:
    w(f"### 2.{1 if base == 'T01' else 2} Base Strategy: {base}")
    w("")
    w(
        "| TF | Profile | Model | CAGR | Sharpe | Sortino | Calmar | Max DD | PF | Exp ($/tr) | Win% | Trades | Turn (/yr) | Exp% | Sw/100 | Act% | Skips | MC DD p95 | Boot Sh 95% CI |"
    )
    w(
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"
    )
    for tf in ["D1", "H4", "H1"]:
        for prof, pshort in [
            ("exness-standard", "Std"),
            ("exness-standard-cent", "Cent"),
        ]:
            j = load(base, tf, prof)
            for bkey in ["BASE", "T03"]:
                m = j["benchmarks_oos"][bkey]
                w(
                    f"| {tf} | {pshort} | **{bkey}** | {m['cagr'] * 100:+.2f}% | {m['sharpe']:+.3f} | {m['sortino']:+.2f} | {m['calmar']:+.2f} | "
                    f"{m['max_drawdown'] * 100:.1f}% | {m['profit_factor']:.2f} | {m['expectancy_usd']:+.2f} | {m['win_rate'] * 100:.1f}% | "
                    f"{m['trade_count']} | {m['turnover_trades_per_year']:.1f} | {m['exposure'] * 100:.1f}% | — | 100% | {m['skipped_total']} | — | — |"
                )
            for c in ["Q07", "Q01", "Q02"]:
                cr = j["candidates"][c]
                m = cr["oos_metrics"]
                ci = cr["bootstrap_sharpe_ci"]
                w(
                    f"| {tf} | {pshort} | {c} | {m['cagr'] * 100:+.2f}% | {m['sharpe']:+.3f} | {m['sortino']:+.2f} | {m['calmar']:+.2f} | "
                    f"{m['max_drawdown'] * 100:.1f}% | {m['profit_factor']:.2f} | {m['expectancy_usd']:+.2f} | {m['win_rate'] * 100:.1f}% | "
                    f"{m['trade_count']} | {m['turnover_trades_per_year']:.1f} | {m['exposure'] * 100:.1f}% | "
                    f"{m['switches_per_100_bars']:.2f} | {m['regime_active_frac'] * 100:.0f}% | {m['skipped_total']} | "
                    f"{cr['mc_dd_p95'] * 100:.1f}% | [{ci[0]:+.2f}, {ci[1]:+.2f}] |"
                )
    w("")

w("## 3. Statistical Validation (DSR, White's Reality Check & Hansen SPA)")
w("")
w(
    "Mandatory complexity check: **Q01 and Q02 must beat Q07**, not only the unfiltered base. Stationary bootstrap uses 1,000 resamples (avg_block = 10 on D1, 24 on H4, 48 on H1). DSR uses each candidate's full WF trial count (n_trials = 84 per cell; global DSR over 7,284 trials is strictly lower)."
)
w("")
w(
    "| Base | TF | Profile | Cand | OOS Sh | dSh vs Base | dSh vs Q07 | DSR | RC p (Base) | SPA p (Base) | RC p (Q07) | SPA p (Q07) | RC p (T03) | RC p (Flat) |"
)
w("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
for base in ["T01", "BB_REV"]:
    for tf in ["D1", "H4", "H1"]:
        for prof, pshort in [
            ("exness-standard", "Std"),
            ("exness-standard-cent", "Cent"),
        ]:
            j = load(base, tf, prof)
            bsh = j["benchmarks_oos"]["BASE"]["sharpe"]
            q7sh = j["candidates"]["Q07"]["oos_metrics"]["sharpe"]
            for c in ["Q07", "Q01", "Q02"]:
                cr = j["candidates"][c]
                sh = cr["oos_metrics"]["sharpe"]
                t = cr["tests"]
                dq7 = f"{sh - q7sh:+.3f}" if c != "Q07" else "—"
                rcq = f"{t['vs_Q07']['rc_p']:.3f}" if "vs_Q07" in t else "—"
                spaq = (
                    f"{t['vs_Q07']['spa_p_consistent']:.3f}" if "vs_Q07" in t else "—"
                )
                w(
                    f"| {base} | {tf} | {pshort} | {c} | {sh:+.3f} | {sh - bsh:+.3f} | {dq7} | {cr['dsr']:.3f} | "
                    f"{t['vs_BASE']['rc_p']:.3f} | {t['vs_BASE']['spa_p_consistent']:.3f} | {rcq} | {spaq} | "
                    f"{t['vs_T03']['rc_p']:.3f} | {t['vs_FLAT']['rc_p']:.3f} |"
                )
w("")

w("## 4. Cost Sensitivity (1.0x / 1.5x / 2.0x Spread Stress) & Parameter Sensitivity")
w("")
w(
    "Evaluated on the modal IS-selected configuration (cost stress) and across all 6 pre-declared grid configurations (parameter sensitivity) over the dev OOS folds."
)
w("")
w(
    "| Base | TF | Profile | Cand | Modal Config (IS folds/12) | Sh 1.0x | Sh 1.5x | Sh 2.0x | Param Grid OOS Sh [min, max] | Grid Positive Count |"
)
w("|---|---|---|---|---|---:|---:|---:|---|---:|")
for base in ["T01", "BB_REV"]:
    for tf in ["D1", "H4", "H1"]:
        for prof, pshort in [
            ("exness-standard", "Std"),
            ("exness-standard-cent", "Cent"),
        ]:
            j = load(base, tf, prof)
            for c in ["Q07", "Q01", "Q02"]:
                cr = j["candidates"][c]
                cs = cr["cost_sensitivity"]
                ps = [x["sharpe"] for x in cr["param_sensitivity"]]
                pos_cnt = sum(1 for v in ps if v > 0.0)
                cfg_str = ", ".join(f"{k}={v}" for k, v in cr["modal_cfg"].items())
                w(
                    f"| {base} | {tf} | {pshort} | {c} | {cfg_str} ({cr['modal_fold_count']}/12) | "
                    f"{cs['1.0x']['sharpe']:+.3f} | {cs['1.5x']['sharpe']:+.3f} | {cs['2.0x']['sharpe']:+.3f} | "
                    f"[{min(ps):+.2f}, {max(ps):+.2f}] | {pos_cnt}/6 |"
                )
w("")

w("## 5. One-Shot Locked Holdout Results (2025-01-01 to 2026-11-12/13)")
w("")
w(
    "Evaluated strictly **once** per nominated modal configuration (HMM/Jump models refitted solely on <= 2024-12-31, with causal warm-up prefix and trading disabled prior to 2025-01-01 00:00 UTC)."
)
w("")
w(
    "| Base | TF | Profile | BASE HO Sh (CAGR / DD) | Q07 HO Sh (CAGR / DD / Tr) | Q01 HO Sh (CAGR / DD / Tr) | Q02 HO Sh (CAGR / DD / Tr) |"
)
w("|---|---|---|---|---|---|---|")
for base in ["T01", "BB_REV"]:
    for tf in ["D1", "H4", "H1"]:
        for prof, pshort in [
            ("exness-standard", "Std"),
            ("exness-standard-cent", "Cent"),
        ]:
            j = load(base, tf, prof)
            bh = j["benchmarks_holdout"]["BASE"]
            q7 = j["candidates"]["Q07"]["holdout_metrics"]
            q1 = j["candidates"]["Q01"]["holdout_metrics"]
            q2 = j["candidates"]["Q02"]["holdout_metrics"]
            w(
                f"| {base} | {tf} | {pshort} | {bh['sharpe']:+.2f} ({bh['cagr'] * 100:+.1f}% / {bh['max_drawdown'] * 100:.1f}%) | "
                f"{q7['sharpe']:+.2f} ({q7['cagr'] * 100:+.1f}% / {q7['max_drawdown'] * 100:.1f}% / {q7['trade_count']}) | "
                f"{q1['sharpe']:+.2f} ({q1['cagr'] * 100:+.1f}% / {q1['max_drawdown'] * 100:.1f}% / {q1['trade_count']}) | "
                f"{q2['sharpe']:+.2f} ({q2['cagr'] * 100:+.1f}% / {q2['max_drawdown'] * 100:.1f}% / {q2['trade_count']}) |"
            )
w("")
w(
    "**Holdout Consistency Assessment:** Holdout confirms the dev OOS failure across every horizon. On T01, Q01 collapses to -1.37 on D1 Cent (vs Base -0.46, Q07 +0.09, Q02 +0.13) and -1.83..-2.74 on H1. The lone bright spot — BB_REV D1 Cent (Q01 +0.88, Q02 +0.48, Q07 +0.46 vs Base +0.10) — rests on only 38–76 trades over 22 months and follows a dev OOS period with DSR <= 0.067 and RC_p >= 0.500, making it insufficient to overturn the FAIL verdicts."
)
w("")

w("## 6. Key Visualizations")
w("")
w(
    "- plots/equity_d1_swing.png — Stitched OOS equity curves for D1 Swing (T01 & BB_REV x Exness Standard & Exness Standard Cent)."
)
w(
    "- plots/equity_h4_h1_cent.png — Stitched OOS equity curves for H4 Swing and H1 Intraday on Exness Standard Cent, illustrating severe turnover/spread drag."
)
w(
    "- plots/regime_comparison_summary.png — Delta OOS Sharpe vs Base and Regime-Switch Frequency (switches per 100 symbol-bars) across all 12 cells."
)
w("")

w("## 7. Limitations, Swap Assumptions & Harness Notes")
w("")
w(
    "- **Swaps / Financing:** Live Exness swap tables are not publicly published and require an active MT5 connection; per PLAN.md, harness default SwapRateConfig (zero fixed-point swap) was used for both trend and reversion tests. Including realistic negative retail broker swaps on multi-day D1/H4 positions would **further reduce** net Sharpe, strengthening our FAIL verdicts."
)
w(
    "- **MISSING_FX_RATE on AUDCAD:** Because USDCAD was not part of the loaded 8-symbol / 6-symbol universe dict, AUDCAD signals were skipped identically across BASE, Q07, Q01, and Q02 (130–612 skips on D1). All relative comparisons remain strictly apples-to-apples on the remaining 7 Trend / 5 Reversion active instruments."
)
w(
    "- **Harness Issues Verified & Documented (HARNESS_ISSUES.md):** (1) Verified all 8 symbols across D1/H4/H1 load as datetime64[ns, UTC] (zero datetime64[us, UTC] / 1970 corruption). (2) Worked around run_walk_forward lacking pre-OOS warm-up bars via WarmupGatedStrategy + causal IS-tail warm-up prefixes, verified with verify_no_lookahead."
)
w(
    "- **Entry-Only vs Active-Flattening Design Note:** Our test enforced uniform active regime-flattening (direction=0 when regime turns blocked) across Q07, Q01, and Q02. Because regime-exit flattening increased T01 trade churn on H4/H1, if APEX ever revisits a lightweight D1 risk filter in a later gate, an **entry-gate-only** variant (suppressing new entries in unfavourable regimes without force-closing open winners) or **Q02's low-switch jump penalty** paired with a genuinely profitable base strategy would be the only defensible direction — not complex HMMs."
)

(HERE / "report.md").write_text("\n".join(lines) + "\n")
print(f"Wrote report.md ({len(lines)} lines).")
