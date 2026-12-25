# Project APEX — Gate 3B Independent Audit Extension: BTCUSD (`APEX-G3B-Z-BTC`)

**Auditor:** Agent 12 — Independent Research Auditor  
**Audit date:** 2026-12-25 (UTC / Africa/Accra)  
**Scope:** `gate3b/btc/` (PLAN.md, NOMINATION_RULE.md, report.md, strategies_btc.py, run_dev.py, holdout_eval.py, results/, ledgers/). 1 instrument × 2 profiles × 2 horizons = **4 cells**.  
**Discipline:** Adversarial. Every independent re-run used **development data only** (bars before 2025-01-01 were sliced off before the engine saw them). **Zero new holdout evaluations.** Holdout figures below come only from the agent's stored `results/holdout_results.json` and stored holdout equity curves. No repository files were modified. Working files: `Z-audit/btc_work/`.

---

## 1. Executive summary

| Metric | Value |
|---|---|
| BTC cells audited | **4** |
| **CONFIRM** | **3** — Cent swing WATCHLIST; Standard swing NO TRADE; Standard intraday NO TRADE |
| **CHALLENGE** | **0** |
| **OVERTURN** | **1** — Cent intraday WATCHLIST (weak) → **NO TRADE** |
| Headline dev numbers reproduced independently | **Yes, exact** (7 walk-forward re-runs, 4 fixed-config nominee re-runs, 3 T09 modal fixed-config runs) |
| Look-ahead in ROC / vol-expansion / combos | **None found** (future-perturbation test: 0 past-signal changes across all 17 families on H4 and all 17 on H1) |
| Holdout tuning | **None found**; nomination rule written after dev results but ~58 min before the holdout run |
| Combined trials, Gate 3 + Gate 3B incl. BTC | **41,954** rows (37,018 + 4,936 BTC); harmonized OOS-only **9,396** (8,724 + 672) |
| Combined DSR of top BTC candidates (empirical variance) | **≈ 0** for every BTC candidate (max 9.6e-22) |
| Combined DSR, null variance (most generous) | best dev 0.45 (H4 VOLEXP_EXITS fixed config); best **holdout** 0.0004 (H4 ROC_EXITS). Nothing ≥ 0.90 |

**Bottom line:** The BTC report's numbers are accurate and reproducible, and its strategies are causal. Its verdicts are right for Cent swing and both Standard cells. The Cent intraday WATCHLIST is not justified. The two Cent H4 challengers (ROC_EXITS, VOLEXP_EXITS) stay on the watchlist, but neither beats the T09 reference on risk. T09 Cent (already running in live shadow) stays the BTC reference.

---

## 2. Independent development-only re-runs

Walk-forward re-runs used the agent's own `run_dev.py` machinery with the data cut at 2025-01-01, 15% financing unless noted.

| Cell | Agent dev OOS SR | Audit re-run | Trades (agent / audit) | Match |
|---|---:|---:|---|---|
| Cent H4 ROC_EXITS (WF) | 1.2117 | **1.2117** | 226 / 226 | exact |
| Cent H4 VOLEXP_EXITS (WF) | 1.3997 | **1.3997** | 64 / 64 | exact |
| Cent H1 VOL_EXP (WF) | 1.1257 | **1.1257** | 102 / 102 | exact |
| Cent H1 C1_T09_SMA (WF) | 1.1119 | **1.1119** | 304 / 304 | exact |
| Cent H4 T09 replica (WF, 15%) | 0.5841 | **0.5841** | 206 / 206 | exact |
| Cent H4 T09 replica (WF, 5%) | 0.7448 | **0.7448** | 206 / 206 | exact |
| Cent H1 T09 replica (WF, 15%) | 0.9800 | **0.9800** | 306 / 306 | exact |

Fixed-config development OOS (modal in-sample config), audit re-run:

| Config | SR 1.0x | SR 2.0x costs | SR swap 5% | SR swap 25% | Max DD | Trades |
|---|---:|---:|---:|---:|---:|---:|
| Cent H4 ROC_EXITS (trail 2.5, long_short) | **1.411** | 1.210 | 1.507 | 1.316 | 8.6% | 250 |
| Cent H4 VOLEXP_EXITS (time 120 bars, long_short) | **1.824** | 1.750 | 1.940 | 1.703 | 9.5% | 65 |
| Cent H1 C1_T09_SMA (long_only, stop 3) | **1.068** | 0.916 | 1.155 | 0.983 | 10.8% | 226 |
| Cent H1 VOL_EXP (k 1.2, stop 3) | **1.183** | 1.055 | 1.334 | 1.036 | 26.4% | 109 |
| Cent H4 T09 modal (20/40/80/160, stop 3, long_short) | 0.856 | 0.732 | 1.025 | 0.691 | 5.8% | 239 |
| Cent H1 T09 modal (48/96/192/384, stop 3, long_only) | 1.100 | 0.937 | 1.244 | 0.967 | 12.0% | 254 |
| Cent D1 T09 modal (10/20/40/80, stop 2, long_short) | 0.759 | 0.714 | 0.887 | 0.629 | 5.7% | 62 |

All four nominee fixed-config numbers match the report to 3 decimals.

---

## 3. Checks requested

### 3.1 Causality of the new families — PASS
Future-perturbation test: for each family, the first 3 grid configs were run bar by bar on dev data. All OHLC after a cut point (40% and 70% of the sample) was multiplied by random factors, and signals up to the cut were compared. **0 changes** for every family on H4 (2021–2022) and H1 (Jan–Sep 2022), including ROC_TREND, ROC_EXITS, VOL_EXP, VOLEXP_EXITS, C1_T09_SMA, C2_T09_VOLEXP, C3_VOTE, the exit overlays, WEEKEND and SESSION_BO.
- Channels use prior bars only (`[-L-1:-1]`). ROC, SMA and ATR use data up to the current close, and fills happen at the next open.
- `Base` keeps its own intended position and cannot see broker stops or skips. This is documented and is not look-ahead. It does mean a broker-stopped position is re-entered while the entry condition still holds, which matches the T09 rule set.
- No wrapper like the metals `GSRFilteredStrategy` exists here, so the shadow-state desync bug class does not apply.

### 3.2 Was the nomination rule fixed before results? — PARTLY
- `NOMINATION_RULE.md` mtime is **13:43:21 UTC**. `nominations.json` is 13:43:28. The holdout lock `holdout_results.json` is **14:42:57**, and the holdout ledger starts 14:41. So the rule was written **before the holdout**, and no holdout tuning is possible through it.
- It was **not** written before the development results. D1/H4/H1 dev results were complete by about 13:14, and the rule came about 30 minutes later. The file timestamps are the only evidence; there is no commit history for this folder.
- The rule is mechanical (top 2 eligible by stitched OOS Sharpe; modal IS config; tie → latest fold) and matches the stored nominations exactly when recomputed.
- The tie-break mattered. For H4 ROC_EXITS, time-120 was selected in folds 0–1 and trail-2.5 in folds 3–4. "Latest fold" picked trail-2.5, which is also the best fixed config in that family on dev OOS (1.41 vs 1.20 for time-120). For VOLEXP_EXITS the tie-break picked time-120, also the dev-best (1.82). A tie-break written after seeing dev results, which lands on the dev-best config both times, is a mild selection concern. It does not touch the holdout.
- M15 was incomplete when nominations were made (13:43). M15 cells finished between 13:53 and 14:35. Recomputing with all completed M15 cells leaves the nominations unchanged: the best eligible Cent M15 cell is C1_T09_SMA at 0.77.
- Holdout ledger: exactly 4 configs × 5 pre-declared variants = 20 rows, one pass. Stress variants were pre-declared in the rule.

### 3.3 Swap / financing model — CHALLENGE (conservative, but mis-specified)
Live Exness **Pro** demo specs (`mt5/exports/all_symbols_info.json`, BTCUSD, swap_mode 1 = points): `swap_long = −1132.2` points × 0.01 = **−11.32 USD per lot per night**, `swap_short = 0.0`, triple on Friday. At bid ≈ 49,730 that is about **8.3% a year on longs and 0% on shorts**.
- The BTC agent charged a **symmetric 15% a year on both sides**. For longs that is conservative against today's Pro rate. For shorts it charges a cost Exness does not currently charge. Short-side swaps paid in dev: ROC_EXITS −16.5 USD, VOLEXP_EXITS −19.7 USD, H1 VOL_EXP −37.0 USD.
- **Weekend double count in the harness:** BTC trades 7 days, so a rollover happens every day. The harness also applies the Friday triple swap. A 10-day T01 hold (2023-06-08 → 06-18) paid 14 daily units, an effective **~19–21% a year** at the nominal 15%. This is conservative, but the 5/15/25% labels understate what was actually charged.
- Standard and Cent BTC swap values are not in the public profiles (null), and the connected demo is Pro. The true Standard/Cent financing is unverified.
- Net effect: the financing model does not flatter the candidates. The nominees stay positive at the 25% setting in dev.

### 3.4 Binance BTCUSDT vs Exness BTCUSD basis — OK for D1, with limits
I pulled Exness BTCUSD D1 and H4 through the read-only MT5 bridge, dev period only (2018-12-29 → 2024-12-31).
- D1 closes, Exness vs Binance: daily-return correlation **0.996–0.9998** in every year. Median absolute close difference is **3.5–6.2 bp** in 2020–2024 and **22.6 bp** in 2019 (median signed +17 bp).
- 20-day high breakouts on D1: Binance 167, Exness 164, both 159 (only Binance 8, only Exness 5). 20-day low breakdowns: 62 vs 65, both 60.
- **Exness intraday history is thin before 2022.** H4 has 365 bars in 2019 and 366 in 2020, i.e. daily resolution, and 1,208 in 2021. From 2022 the H4 correlation is 0.997–0.999. So an Exness re-check of the H4 challengers is only possible from 2022.
- Exness spread field (points × 0.01): median about 5–18 USD in 2021–2024, 2024 median 16–18 USD, p90 up to 28 USD. The harness default of **25 USD** is conservative against the median and roughly equal to the p90. Before 2021 the field is 0 (not recorded).

### 3.5 Regime claims — CONFIRM, with one nuance
Stored regime breakdowns match the report. In the holdout every BTC trend/breakout candidate lost money on trend + high-vol days (ROC_EXITS −6.22, VOLEXP_EXITS −2.10, C1 −2.47, VOL_EXP −2.38).
Nuance: the holdout profit came from **BTC down days**. Stored holdout curves, sum of daily returns: ROC_EXITS +12.0% on BTC-down days vs +2.3% on up days; VOLEXP_EXITS +9.7% vs −1.1%. So the short side carried the holdout, while in dev the long side carried it (ROC_EXITS longs +385 vs shorts +80 USD). That is consistent with a trend follower in a −48% bear market, but it means the live test has to see both directions.

### 3.6 Trial counting and DSR — CHALLENGE (agent under-counted)
- The agent's combined N = **5,278** = 342 (Gate 3 T09 ledger only) + 4,936 BTC rows. It leaves out the other Gate 3 trials and all other Gate 3B agents.
- Audit recount, same loader and rules as `audit_phase2.py`: prior total **37,018** reproduced exactly (variance clipped at |SR| ≤ 10: 1.6774). Adding BTC's 4,936 rows gives **41,954** (variance **1.7548**, E[max SR_ann] **5.561**). Harmonized OOS-only: 8,724 + 672 = **9,396** (variance **1.7313**, E[max] **5.060**). Including the 60 audit-fix trials gives 42,014, with no material change.
- 20 BTC holdout/stress ledger rows carry no Sharpe field, so they count toward N but not toward the variance. This is immaterial.
- Because the verdict threshold fails either way, the under-count does not change any verdict.

### 3.7 Concentration (dev trades from audit re-runs; holdout from stored curves)

| Config | Dev net by exit year (USD) | Long / short PnL (USD) | Bull / bear (200d SMA) PnL | Top-5 trades / net | Holdout by year (stored equity) |
|---|---|---|---|---|---|
| H4 ROC_EXITS fixed | 2019 +7.9, 2020 +126.6, 2021 +193.6, 2022 +32.7, 2023 +103.1, 2024 +0.7 (6/6 positive) | +384.7 / +80.0 | +280.4 / +184.3 | 84% | 2025 **−0.0%**, 2026 **+14.2%** |
| H4 VOLEXP_EXITS fixed | +3.3, +161.7, +121.6, +60.3, +97.4, +83.9 (6/6) | +400.4 / +127.8 | +311.8 / +216.3 | 64% | 2025 **−9.8%**, 2026 **+19.5%** |
| H1 C1_T09_SMA fixed | 2020 +51.0, 2021 +56.9, 2022 −9.0, 2023 +75.1, 2024 +68.5 | +242.5 / — (long-only) | +157.3 / +85.2 | 112% | 2025 +1.7%, 2026 +0.6% |
| H1 VOL_EXP fixed | −17.7, +30.8, **+362.0**, −60.0, +44.6, +140.5 | +538.6 / **−38.4** | +496.7 / +3.6 | 144% | 2025 **−21.5%**, 2026 +17.9% |
| H4 T09 modal | −17.3, +32.3, +8.0, +19.8, +0.5, +23.9 | +101.1 / −33.8 | +45.7 / +21.6 | 198% | (Gate 3 holdout, not re-read by trade) |

- The H4 challengers are **not** single-year stories in development: both sides and both regimes are positive, and all six years are positive.
- Their **holdout profit is concentrated in 2026**. VOLEXP_EXITS lost 9.8% in 2025.
- H1 VOL_EXP is a bull-market long strategy: shorts lose, bears are flat, and 2021 is 72% of trade PnL. Its rejection stands.
- H4 ROC_EXITS walk-forward (fold-selected) lost 7.7% in 2022, while the fixed modal config made +4.7%.

### 3.8 Drawdown vs the T09 reference — CHALLENGE to "challenger" framing
Holdout max DD: ROC_EXITS 16.3%, VOLEXP_EXITS 17.2%, vs Gate 3 T09 H4 4.0%. Holdout Sharpe at equal 5% financing: ROC_EXITS 0.85 vs T09 H4 0.86. So at comparable financing the challenger matches T09's Sharpe with about 4× the drawdown. Position sizing differs (strength-scaled T09 vs full-strength new families), which explains part of the gap, but on a risk basis T09 remains clearly better.

### 3.9 Standard NO TRADE — CONFIRM, wording corrected
Standard skip share (skipped / (skipped + trades)) ranges **99.5–100%** on D1, **96.6–99.7%** on H4, **77.7–99.2%** on H1 and **83.8–98.7%** on M15. The report's "95–100%" is not true for every intraday cell. Every Standard cell is still far above the 50% not-implementable threshold, so NO TRADE stands.

---

## 4. Cell verdicts

| Cell | Agent verdict | Audit | Recommended verdict | Registry status | Reason |
|---|---|---|---|---|---|
| BTCUSD Cent swing (H4 ROC_EXITS, H4 VOLEXP_EXITS) | WATCHLIST | **CONFIRM** | WATCHLIST | BACKTEST VALIDATED (challenger to T09) | Reproduced exactly; causal; clean holdout positive (+14.1%, +7.8%); DSR ≈ 0; holdout DD 16–17%; holdout profit concentrated in 2026 |
| BTCUSD Cent intraday (H1 C1_T09_SMA; H1 VOL_EXP rejected) | WATCHLIST (weak) | **OVERTURN** | NO TRADE | REJECTED | Surviving nominee holdout SR 0.21 (+2.4%), below the 0.25 floor the prior audit applied; loses to the holdout T03 benchmark (+0.99); long-only and T09-derived; T09 H1 (Gate 3 holdout SR 0.38) is better |
| BTCUSD Standard swing | NO TRADE | **CONFIRM** | NO TRADE | REJECTED | 96.6–100% of signals skipped (min lot) |
| BTCUSD Standard intraday | NO TRADE | **CONFIRM** | NO TRADE | REJECTED | 77.7–99.2% of signals skipped; still above 50% |

---

## 5. Updated combined DSR (Gate 3 + Gate 3B including BTC)

N_all = 41,954, var = 1.7548. N_oos = 9,396, var = 1.7313. Daily-return DSR with the empirical cross-trial variance scaled to daily (var/365), plus the Bailey–López de Prado null variance.

| Candidate | Split | SR | All emp (N=41,954) | OOS emp (N=9,396) | All null | OOS null |
|---|---|---:|---:|---:|---:|---:|
| Cent H4 ROC_EXITS | WF dev | 1.21 | 0.0000 | 0.0000 | 0.0512 | 0.1062 |
| Cent H4 ROC_EXITS | fixed dev | 1.41 | 0.0000 | 0.0000 | 0.1202 | 0.2185 |
| Cent H4 ROC_EXITS | holdout (stored) | 0.69 | 0.0000 | 0.0000 | 0.0004 | 0.0013 |
| Cent H4 VOLEXP_EXITS | WF dev | 1.40 | 0.0000 | 0.0000 | 0.1285 | 0.2238 |
| Cent H4 VOLEXP_EXITS | fixed dev | 1.82 | 0.0000 | 0.0000 | 0.4456 | 0.6044 |
| Cent H4 VOLEXP_EXITS | holdout (stored) | 0.41 | 0.0000 | 0.0000 | 0.0001 | 0.0005 |
| Cent H1 C1_T09_SMA | WF dev | 1.11 | 0.0000 | 0.0000 | 0.0200 | 0.0515 |
| Cent H1 C1_T09_SMA | holdout (stored) | 0.21 | 0.0000 | 0.0000 | 0.0000 | 0.0002 |
| Cent H1 VOL_EXP | WF dev | 1.13 | 0.0000 | 0.0000 | 0.0419 | 0.0859 |
| Cent H4 T09 replica | WF dev | 0.58 | 0.0000 | 0.0000 | 0.0015 | 0.0046 |
| Cent D1 T09 replica | WF dev | 0.76 | 0.0000 | 0.0000 | 0.0051 | 0.0136 |
| Cent H1 T09 replica | WF dev | 0.98 | 0.0000 | 0.0000 | 0.0199 | 0.0451 |

Prior candidates recomputed at the new N (audit-style inputs): USDJPY Cent M15 London ORB null-all 0.0258 → 0.0242; XAUUSD Cent H4 T09 null-all 0.0065 → 0.0060; NZDJPY Std H4 squeeze 0.0054 → 0.0050; BRENT seasonality 0.0014 → 0.0013. All empirical values stay 0.0000.

---

## 6. Issues found (BTC)

1. **Trial under-count:** the agent used N = 5,278 instead of the full Gate 3 + Gate 3B ledger (41,954). No verdict changes.
2. **Nomination rule written after dev results** (before holdout). The tie-break "latest fold" picked the dev-best config for both H4 nominees. Mild.
3. **Financing model:** symmetric 15% vs Exness Pro long ≈ 8.3%, short 0%. The harness also double counts weekend financing through the Friday triple on a 7-day market (effective ~19–21%). Conservative, but mis-specified. Standard/Cent swaps unverified.
4. **Fixed-config dev OOS is higher than walk-forward OOS** (1.41 vs 1.21; 1.82 vs 1.40). This is disclosed in the report. The walk-forward figure is the honest headline.
5. **Holdout profit concentrated in 2026** for both H4 challengers; VOLEXP_EXITS lost 9.8% in 2025.
6. **Holdout DD 16–17%** for the H4 challengers vs 4% for T09 H4.
7. **Standard skip wording** "95–100%" is wrong for some intraday cells (minimum 77.7%). The verdict is unaffected.
8. **Cent intraday WATCHLIST** is not justified (overturned).
9. Exness H4 history is daily-resolution before 2022, which limits broker-data re-checks of H4 strategies.
10. M15 was not completed (3 families missing per profile). The completed cells do not change nominations.

---

## 7. BTC shadow-test recommendation
- **Keep running:** BTCUSD Cent T09 on D1/H4/H1 (already live in shadow). This is the reference.
- **Add as challengers (medium priority):** Cent H4 ROC_EXITS (preferred) and Cent H4 VOLEXP_EXITS, with pre-registered forecast bands, the rolling 5-day/20-day breaker, and financing logged per side from MT5. Judge them against T09 on a drawdown-adjusted basis, and require both long and short evidence.
- **Do not shadow:** Cent intraday (overturned), Standard (not implementable at $500).
