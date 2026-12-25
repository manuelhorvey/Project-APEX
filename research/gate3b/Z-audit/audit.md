# Project APEX — Gate 3B Independent Research Audit (`APEX-G3B-Z`)

**Auditor:** Agent 12 — Independent Research Auditor  
**Audit Date:** 2026-12-25 (UTC / Africa/Accra)  
**Scope Audited:** `fx-majors`, `fx-crosses`, `metals`, `energy` (20 instruments × 2 Exness profiles × 2 horizons = **80 cells**).  
**Excluded (in progress):** `btc` (to be audited separately once complete).  
**Audit Discipline:** Strictly adversarial. All independent code re-runs were executed on **development data only**; **zero** new holdout evaluations were run. No repository files were modified.

---

## 1. Executive Summary

| Metric | Value |
|---|---|
| Total Instrument × Profile × Horizon Cells Audited | **80** (28 FX Majors, 32 FX Crosses, 8 Metals, 12 Energy) |
| **CONFIRM** | **59** (73.8%) |
| **CHALLENGE** | **9** (11.3%) |
| **OVERTURN** | **12** (15.0%) — 2 `ADMIT-CANDIDATE` → `WATCHLIST`, 10 `WATCHLIST` → `NO TRADE` |
| Combined Gate 3 + Gate 3B Trials Logged | **37,018** (15,856 Gate 3 + 21,162 Gate 3B across 4 agents) |
| Harmonized OOS-Only Combined Trials | **8,724** |
| Strategies Passing Combined DSR (≥ 0.95) | **0 / 80** (highest empirical DSR = **0.0000**; highest null-variance DSR = **0.0258** at N=37,018) |
| Strategies Recommended for `OUT-OF-SAMPLE VALIDATED` / Production | **0** |
| Strategies Recommended for Live Shadow Forward Testing (Stage 6) | **2 immediate** (`NZDJPY` Std H4 Squeeze, `XAUUSD` Cent H4 T09 Donchian), **2 gated on code fixes** (`XAUUSD` Cent H4 T01 + `metal_agree` FIXED, `USDJPY` Cent M15 London ORB DST-FIXED), **1 optional low-priority** (`BRENT` Cent D1 Seasonality) |

### Top 5 Audit Issues (Ranked by Severity)

1. **Critical Code Bug — `GSRFilteredStrategy` Shadow-State Desync in Metals (`XAUUSD` Cent H4):**  
   `GSRFilteredStrategy.generate_signals()` calls `self.inner.generate_signals()`, which mutates `inner._pos_dir` and trailing-stop state *before* `GSRFilteredStrategy` drops blocked entries or blocked reversals. Blocked entries leave `inner` thinking it is in a phantom trade (suppressing subsequent valid entries), and blocked reversals leave the prior position open in the harness. Independent dev-only re-run (2012–2024, `k=2.0`) proved that fixing this bug drops `XAUUSD` H4 `T01_lb30_atr_trail__metal_agree` OOS Sharpe from **+0.479 → +0.351**, nearly **doubles trade count (681 → 1,342)**, worsens MaxDD from **18.9% → 33.5%**, and flips short-side PnL from **+112.14 → −11.05 USD**. In addition, Gold itself rallied **+48.1% (Buy-and-Hold Sharpe 0.98, MaxDD −30.3%)** during the 2025–2026 holdout.
2. **DST / Session-Timing Bug & Temporal Concentration in FX Majors (`USDJPY` M15 London ORB):**  
   `FX_SessionORB` hardcodes `07:00–08:00 UTC` regardless of UK daylight saving time. London open (`08:00 Europe/London`) equals `07:00 UTC` only during **BST (summer)** and `08:00 UTC` during **GMT (winter)**. Independent dev OOS re-run (2021-12 → 2024-12) revealed **92.4% of total profit (+668.94 USD, 401 trades)** occurred during BST while GMT winter earned only **+54.89 USD (7.6%, 330 trades, shorts −22.39 USD)**. Worse, **79.7% of 3-year PnL (+576.88 USD)** came from **2024 alone** (2023 was negative at **−9.85 USD**), 84.2% was long-side, MaxDD reached **35–39% OOS / 24–26% holdout** (breaching the 20% ceiling), and the agent itself flagged **nomination-pool look-ahead** (top-3 families pre-screened on full dev including OOS).
3. **Cross-Agent Verdict & Ledger-Accounting Inconsistency (12 Overturns):**  
   `fx-crosses` awarded **`ADMIT-CANDIDATE`** to `NZDJPY` Std H4 and `GBPJPY` Cent H4 despite **0.0000 DSR** and synthetic spreads, and awarded **`WATCHLIST`** to 9 cells with weak OOS (<0.25) and/or deeply negative holdouts (including `GBPJPY` Cent H1 at **−2.41 holdout Sharpe** across 549 trades and `AUDJPY` Cent D1 at **−1.11 holdout Sharpe**). Meanwhile, `metals` and `fx-majors` capped comparable or stronger results at `WATCHLIST`. Trial accounting also diverged wildly: `energy` logged 14,306 rows (including 12,593 per-IS-fold rows), `fx-majors` logged 4,568 rows with `sharpe_per_bar = 0.0`, while `fx-crosses` (1,360) and `metals` (928) logged OOS-only rows.
4. **Hidden Directional / Regime Concentration (`GBPJPY` Carry 100% Long-Only; `BRENT` Seasonality 2-Year Spike):**  
   Independent dev re-runs showed `GBPJPY` Cent H4 `CARRY_n20_channel_exit` took **246 LONG trades (+391.26 USD) and 0 SHORT trades** over 12 years (because UK 3M rates exceeded Japan 3M rates throughout 2013–2024), leaving it completely untested in a JPY-strengthening / negative-carry regime, and its holdout decayed to **+0.10**. `BRENT` Cent D1 `driving_seasonal` had only **26 OOS trades (4 holdout trades)**, a losing short leg (**−19.06 USD**), only **6/13 positive years**, and **122% of total net OOS profit** (+81.4 of +66.9 USD) concentrated in **2021–2022**.
5. **Unverified Spreads on Crosses & Data-Source Switch on WTI:**  
   All 8 FX crosses lack tick-spread sidecars (`spread = NaN`), relying on Gate 2's static spread table (1.2–2.5 pips). `WTI` dev used HistData CFD (`< 2023-12-01`) while 2025–2026 holdout switched to Yahoo `CL=F` continuous futures due to HistData's 2023-12→2026-06 gap. Both require re-verification on live/historical Exness MT5 data once connected.

---

## 2. Independent Development-Only Re-Run Results

All re-runs below were executed by Agent 12 using the fixed `apexbt` harness on **development data only** (0 new holdout runs).

| Instrument & Strategy | Profile / TF | Agent Dev OOS | Audit Dev Re-Run | Audit Diagnostic Finding |
|---|---|---|---|---|
| **XAUUSD** `T01_lb30_atr_trail` (UNFILTERED, `k=2.0`) | Cent / H4 | baseline | SR **+0.117**, +9.7%, DD 38.7%, 2,092 tr | LONG +138.81 / SHORT −93.85 |
| **XAUUSD** `T01_lb30_atr_trail__GSR_metal_agree` (**ORIG**) | Cent / H4 | SR +0.57, +125.2%, DD 18.7%, 706 tr | SR **+0.479**, +88.9%, DD 18.9%, 681 tr | **Shadow-state desync** suppresses ~49% of trades (LONG +332.17 / SHORT +112.14) |
| **XAUUSD** `T01_lb30_atr_trail__metal_agree` (**FIXED**) | Cent / H4 | — | SR **+0.351**, +63.2%, **DD 33.5%**, **1,342 tr** | Filter still adds value over unfiltered (+0.351 vs +0.117), but DD jumps +14.6pp and SHORT flips to **−11.05** |
| **NZDJPY** `SQZ_p60_fixed_2p5r` | Std / H4 | SR +0.47, +30.9%, DD 11.6%, 243 tr | SR **+0.468**, +30.9%, DD 11.6%, 243 tr | **Exact match.** Balanced LONG (+45.21, 124 tr) & SHORT (+104.71, 119 tr); 129 min-lot skips. FX conv verified exact. |
| **GBPJPY** `CARRY_n20_channel_exit` | Cent / H4 | SR +0.50, +68%, DD 17.2%, 255 tr | SR **+0.493**, +66.2%, DD 17.2%, 246 tr | **100% long-only**: LONG 246 (+391.26) / **SHORT 0 (0.00)**. Untested in negative carry. |
| **USDJPY** `ORBLON_7_8_time_stop` | Cent / M15 | SR +1.28, +158.3%, DD 38.8%, 724 tr | SR **+1.258**, +154.7%, DD 38.8%, 731 tr | **BST (+668.94, 92.4%) vs GMT (+54.89, 7.6%)**; **2024 = +576.88 (79.7%)**, 2023 = −9.85; LONG +609.35 / SHORT +114.48 |
| **BRENT** `REOPENED_ENERGY_SEASONALITY` (`driving_seasonal`) | Cent / D1 | SR +0.33 (WF) | SR **+0.218**, +13.6%, DD 9.2%, 26 tr | LONG +85.95 (13 tr) / **SHORT −19.06 (13 tr)**; 6/13 pos yrs; **2021+2022 = +81.4 (122% of net PnL)** |

*FX Conversion Verification:* `apexbt.broker.resolve_ccy_to_usd` verified mathematically exact for all four cross quote currencies: `JPY` (`1/USDJPY`), `GBP` (`GBPUSD`), `CAD` (`1/USDCAD`), `CHF` (`1/USDCHF`). `WarmupGatedStrategy` in `fx-crosses` correctly isolates `target_symbol` so conversion pairs are never traded.

*USDJPY M15 Spread Verification:* HistData tick-spread sidecar median is **0.45–0.46 pips** during `07:00–12:00 UTC`, but `fx-majors/code/data_loader.py` properly enforces `RETAIL_SPREAD_FLOOR["USDJPY"] = 0.012` (**1.2 pips**) — conservative and realistic for Exness Standard/Cent.

---

## 3. Harmonized Combined-Ledger DSR Table (Gate 3 + Gate 3B)

Because individual agents used incompatible trial-counting conventions and variance estimators (`metals` empirical annualized variance was **6.37** due to extreme M15/H1 losses; `fx-majors` stored `sharpe_per_bar = 0.0`; `energy` logged per-IS-fold trials), Agent 12 recomputed DSR consistently on **both** the full combined ledger (**N = 37,018**, `var(SR_ann) = 1.6774`, `E[max SR_ann] = 5.400`) and the harmonized OOS-only ledger (**N = 8,724**, `var(SR_ann) = 1.7132`, `E[max SR_ann] = 5.009`), under both empirical cross-trial variance and Bailey–López de Prado null variance (`1 / (T − 1)`).

| Candidate Strategy | Profile / TF | Dev OOS SR | Agent Reported DSR | Combined DSR (All N=37,018, Emp) | Combined DSR (OOS N=8,724, Emp) | Combined DSR (All N=37,018, Null) | Combined DSR (OOS N=8,724, Null) |
|---|---|---|---|---|---|---|---|
| `USDJPY` `ORBLON_7_8_time_stop` | Cent / M15 | +1.28 | 0.0004 | **0.0000** | **0.0000** | 0.0258 | 0.0544 |
| `USDJPY` `ORBLON_7_8_time_stop` | Std / M15 | +1.27 | 0.0004 | **0.0000** | **0.0000** | 0.0248 | 0.0525 |
| `XAUUSD` `T01_lb30_atr_trail__metal_agree` (ORIG) | Cent / H4 | +0.57 | 0.000 / 0.140 | **0.0000** | **0.0000** | 0.0169 | 0.0375 |
| `XAUUSD` `T01_lb30_atr_trail__metal_agree` (**FIXED**) | Cent / H4 | +0.35 | — | **0.0000** | **0.0000** | 0.0018 | 0.0051 |
| `GBPJPY` `CARRY_n20_channel_exit` | Cent / H4 | +0.50 | 0.000 | **0.0000** | **0.0000** | 0.0073 | 0.0178 |
| `WTI` `T09_DONCHIAN` (near-miss) | Cent / D1 | +0.49 | 0.000 | **0.0000** | **0.0000** | 0.0066 | 0.0164 |
| `NZDJPY` `SQZ_p60_fixed_2p5r` | Std / H4 | +0.47 | 0.000 | **0.0000** | **0.0000** | 0.0054 | 0.0137 |
| `XAUUSD` `T09_20_10_atr_trail` | Cent / H4 | +0.47 | 0.000 / 0.073 | **0.0000** | **0.0000** | 0.0065 | 0.0162 |
| `USDJPY` `R09_z2.5_time_stop` | Cent / D1 | +0.46 | 0.0000 | **0.0000** | **0.0000** | 0.0049 | 0.0126 |
| `GBPUSD` `R09_z2.5_fixed_2.5R` | Cent / D1 | +0.38 | 0.0000 | **0.0000** | **0.0000** | 0.0021 | 0.0059 |
| `BRENT` `REOPENED_ENERGY_SEASONALITY` | Cent / D1 | +0.33 | 0.000 | **0.0000** | **0.0000** | 0.0014 | 0.0040 |
| `XAUUSD` `T09_ens__GSR_gsr_confirm` | Cent / H1 | +0.29 | 0.000 / 0.009 | **0.0000** | **0.0000** | 0.0006 | 0.0018 |

**Conclusion:** Under *every* consistent multiple-testing specification, **zero** strategies achieve statistical significance (DSR ≥ 0.95) on historical data alone. Live shadow forward testing with pre-registered forecast bands (Stage 6) is therefore mandatory to establish genuine out-of-sample evidence.

---

## 4. Cross-Cutting Bias, Data, Cost & Governance Findings

1. **Causality / Look-Ahead:** All four agents passed bar-level future-perturbation causality tests. `metal_agree` (EMA50 on XAU and XAG) was pre-declared in `metals/PLAN.md` before running and is strictly causal. However, `fx-majors` introduced **selection-level look-ahead** in its nomination pool (pre-filtering top 3 specs per TF on full dev including OOS), which makes fixed-spec dev-OOS Sharpes optimistic relative to walk-forward selection OOS.
2. **Holdout Contamination Labels:** Consistently applied across all four agents (`CLEAN` for REOPENED families and GSR filters; `PARTIALLY CONTAMINATED` for Gate 3 families T01/T02/T09/R09/carry). Note that `fx-crosses` evaluated holdout at 4 spread multipliers (1.0×/1.5×/2.0×/2.5×); while diagnostic only, strict one-shot discipline should run holdout at 1.0× only (or pre-declare cost stress as a single locked evaluation).
3. **Rolling Multi-Day Drawdowns (Risk Governance):** Confirmed across all four agents: rolling 20-day drawdowns of **3.3–13.5%** routinely bypass the **2.5% daily DD halt**. A mandatory **rolling 5-day (e.g., 4–5%) and 20-day (e.g., 8–10%) portfolio circuit breaker** must be added to APEX's independent risk authority before any paper or live deployment.
4. **Fairness of `NO TRADE` Verdicts:** Audited all 59 confirmed `NO TRADE` cells. **None were unfair.** Every Standard-account `NO TRADE` on metals, energy, and D1 FX majors is a hard mathematical consequence of `MIN_LOT_EXCEEDS_BUDGET` at $500 equity and 1% risk/trade (which Section 14 of the Adaptive Protocol forbids relaxing). The only `NO TRADE` flagged for future revisit (`CHALLENGE`) is `WTI` Cent D1 `T09_DONCHIAN` (+0.49 dev OOS), solely because its 2025–2026 holdout had to switch from HistData CFD to Yahoo `CL=F` futures.

---

## 5. Disagreement Register & Minority Findings

| ID | Cell | Specialist Position | Auditor Position | Resolution / Action Required |
|---|---|---|---|---|
| **D-01** | `NZDJPY` Std Swing (`SQZ_p60_fixed_2p5r`, H4) | `ADMIT-CANDIDATE` | **OVERTURN → `WATCHLIST`** (`BACKTEST VALIDATED`) | Combined DSR = 0.0000, synthetic spreads, 129 min-lot skips. Strongest clean-holdout cross — advance to **Stage 6 live shadow** on Exness MT5 demo feed, not `OUT-OF-SAMPLE VALIDATED`. |
| **D-02** | `GBPJPY` Cent Swing (`CARRY_n20_channel_exit`, H4) | `ADMIT-CANDIDATE` | **OVERTURN → `WATCHLIST`** (`UNDER INVESTIGATION`) | 100% long-only (246L/0S), holdout faded to +0.10, partially contaminated, stale 2026 FRED GBP rate, DSR = 0.0000. Do not admit; hold from shadow until tested with negative-carry stress. |
| **D-03** | 9 weak/negative-holdout `fx-crosses` cells + `USDJPY` Cent Swing | `WATCHLIST` | **OVERTURN → `NO TRADE`** (`REJECTED`) | Harmonizes verdict threshold across all 4 agents: negative holdout or OOS < 0.25 with DSR = 0 is `NO TRADE`. |
| **D-04** | `XAUUSD` Cent Swing (`T01_lb30_atr_trail__GSR_metal_agree`, H4) | `WATCHLIST` (strongest candidate) | **CHALLENGE** (`UNDER INVESTIGATION`) | Fix `GSRFilteredStrategy` shadow-state desync bug and re-verify on dev data before live shadow; compare against unfiltered `T09_20_10_atr_trail` (which has no wrapper bug). |
| **D-05** | `USDJPY` Cent/Std Intraday (`ORBLON_7_8_time_stop`, M15) | `WATCHLIST` | **CHALLENGE** (`UNDER INVESTIGATION`) | Fix `Europe/London` DST bug (08:00 local vs fixed 07:00 UTC) and cap MaxDD (<20%) before any shadow test. |

**Minority Findings Worth Retaining:**
- **`USDJPY` M15 `ORB_ASIAN`** (00–06 UTC range, Cent OOS +0.48 / HO +0.58, DD 16.9%; Std OOS +0.71 / HO +0.79, DD 12.4%) is immune to London DST and had lower drawdown than `ORBLON_7_8`, though still DSR = 0.0000.
- **`XAUUSD` Cent H4 `T09_20_10_atr_trail`** (runner-up: OOS +0.47, 2× +0.31, HO +0.69, 128 trades) is completely free of the `GSRFilteredStrategy` shadow-state desync bug and is cleaner to deploy into live shadow immediately while `metal_agree` is fixed.

---

## 6. Recommended Registry Statuses & Live Shadow Forward-Testing List

Per Adaptive Protocol Section 15, **zero** strategies qualify for `OUT-OF-SAMPLE VALIDATED`, `PAPER TRADING`, or `PRODUCTION APPROVED` yet. Recommended statuses:

- **`BACKTEST VALIDATED` (Ready for Immediate Stage 6 Live Shadow with Pre-Registered Forecasts once Exness MT5 Feed Is Live):**
  1. **`NZDJPY` — Exness Standard — H4 — `SQZ_p60_fixed_2p5r` [REOPENED]:** Cleanest cross-asset candidate (reproduced OOS +0.468, balanced long/short, clean holdout +0.72). Primary live test: verify actual Exness Standard spreads and min-lot skip rate.
  2. **`XAUUSD` — Exness Standard Cent — H4 — `T09_20_10_atr_trail`:** Cleanest metals runner-up without the `GSRFilteredStrategy` shadow-state desync bug (OOS +0.47, 2× +0.31, holdout +0.69, 128 trades).
- **`UNDER INVESTIGATION` (Gated — Fix Code Bug First, Then Eligible for Stage 6 Live Shadow):**
  3. **`XAUUSD` — Exness Standard Cent — H4 — `T01_lb30_atr_trail + metal_agree` (FIXED):** Fix `GSRFilteredStrategy` shadow-state desync; confirm fixed-version cost/DD profile before starting shadow.
  4. **`USDJPY` — Exness Standard Cent — M15 — `ORB_LONDON` (DST-FIXED) & `ORB_ASIAN`:** Replace hardcoded `07:00 UTC` with `08:00 Europe/London` DST-aware open; add rolling 20-day DD circuit breaker to bring 38.8% OOS DD under 20%.
  5. **`BRENT` — Exness Standard Cent — D1 — `REOPENED_ENERGY_SEASONALITY` (Low Priority / Optional):** Only 2 trades/year (26 OOS, 4 holdout); negligible compute cost to shadow, but not a statistical proof vehicle on a 30–90 day horizon.
  6. **`WTI` — Exness Standard Cent — D1 — `T09_DONCHIAN` (Re-Verify on Exness History):** Re-run on Exness MT5 WTI CFD history to resolve the HistData/Yahoo data-source switch.
- **`UNDER INVESTIGATION` (Hold Out of Shadow for Now):** `GBPJPY` Cent H4 Carry Tilt (100% long-only, +0.10 holdout), `GBPUSD` Cent D1 R09 (WF selection +0.01, 10 holdout trades), `EURJPY` Cent D1 T01, `GBPJPY` Std H4 MA cross (collapses to −0.62 at 2× spreads), `XAUUSD` Cent H1 GSR confirm.
- **`REJECTED`:** All remaining 69 cells (confirmed `NO TRADE` + 10 overturned weak/negative-holdout `WATCHLIST` cells).


---

## Addendum — 2026-12-25 (UTC): BTCUSD audit and consolidated shadow-test list

This addendum extends the audit to `btc` (details in `audit_btc.md` / `audit_btc.json`) and records the outcome of the later development-only fix re-run (`gate3b/fixes/REPORT.md`). Earlier sections are unchanged.

### A. BTC cell verdicts

| Cell | Agent verdict | Audit | Recommended |
|---|---|---|---|
| BTCUSD Cent swing — H4 ROC_EXITS (2nd: H4 VOLEXP_EXITS) | WATCHLIST | CONFIRM | WATCHLIST (challengers to T09) |
| BTCUSD Cent intraday — H1 C1_T09_SMA | WATCHLIST (weak) | **OVERTURN** | NO TRADE |
| BTCUSD Standard swing | NO TRADE | CONFIRM | NO TRADE |
| BTCUSD Standard intraday | NO TRADE | CONFIRM | NO TRADE |

BTC counts: **3 CONFIRM, 0 CHALLENGE, 1 OVERTURN**. Across all 84 Gate 3B cells: **62 CONFIRM, 9 CHALLENGE, 13 OVERTURN**.

All headline BTC dev numbers reproduced exactly on dev-only re-runs. Future-perturbation causality passed for all families. The nomination rule was written after the dev results but before the holdout. No holdout tuning was found.

### B. Updated combined-ledger DSR (Gate 3 + Gate 3B including BTC)

| Ledger | Trials | var(SR_ann), clipped at 10 | E[max SR_ann] |
|---|---:|---:|---:|
| Previous audit, all rows | 37,018 | 1.6774 | 5.400 |
| Previous audit, OOS-only | 8,724 | 1.7132 | 5.009 |
| **Including BTC (4,936 rows), all rows** | **41,954** | **1.7548** | **5.561** |
| **Including BTC (672 OOS rows), OOS-only** | **9,396** | **1.7313** | **5.060** |
| Including BTC + 60 audit-fix trials, all rows | 42,014 | 1.7547 | 5.561 |

| Candidate | Profile / TF | Dev OOS SR | Combined DSR (All N=41,954, Emp) | Combined DSR (OOS N=9,396, Emp) | Combined DSR (All, Null) | Combined DSR (OOS, Null) |
|---|---|---|---|---|---|---|
| `ROC_EXITS` (WF) [REOPENED] | Cent / H4 | +1.21 | **0.0000** | **0.0000** | 0.0512 | 0.1062 |
| `ROC_EXITS` (fixed config) | Cent / H4 | +1.41 | **0.0000** | **0.0000** | 0.1202 | 0.2185 |
| `ROC_EXITS` holdout (stored) | Cent / H4 | +0.69 | **0.0000** | **0.0000** | 0.0004 | 0.0013 |
| `VOLEXP_EXITS` (WF) [REOPENED] | Cent / H4 | +1.40 | **0.0000** | **0.0000** | 0.1285 | 0.2238 |
| `VOLEXP_EXITS` (fixed config) | Cent / H4 | +1.82 | **0.0000** | **0.0000** | 0.4456 | 0.6044 |
| `C1_T09_SMA` (WF) | Cent / H1 | +1.11 | **0.0000** | **0.0000** | 0.0200 | 0.0515 |
| `VOL_EXP` (WF) [REOPENED] | Cent / H1 | +1.13 | **0.0000** | **0.0000** | 0.0419 | 0.0859 |
| `T09` replica | Cent / H4 | +0.58 | **0.0000** | **0.0000** | 0.0015 | 0.0046 |
| `T09` replica | Cent / D1 | +0.76 | **0.0000** | **0.0000** | 0.0051 | 0.0136 |
| `T09` replica | Cent / H1 | +0.98 | **0.0000** | **0.0000** | 0.0199 | 0.0451 |
| `USDJPY` `ORBLON_7_8_time_stop` (prior) | Cent / M15 | +1.28 | **0.0000** | **0.0000** | 0.0242 (was 0.0258) | 0.0524 (was 0.0544) |
| `XAUUSD` `T09_20_10_atr_trail` (prior) | Cent / H4 | +0.47 | **0.0000** | **0.0000** | 0.0060 (was 0.0065) | 0.0155 (was 0.0162) |
| `NZDJPY` `SQZ_p60_fixed_2p5r` (prior) | Std / H4 | +0.47 | **0.0000** | **0.0000** | 0.0050 (was 0.0054) | 0.0131 (was 0.0137) |
| `BRENT` seasonality (prior) | Cent / D1 | +0.33 | **0.0000** | **0.0000** | 0.0013 (was 0.0014) | 0.0038 (was 0.0040) |

The BTC agent's own N = 5,278 counted only the Gate 3 T09 ledger plus its own rows. The conclusion is unchanged: **zero** strategies pass DSR ≥ 0.90 / 0.95.

### C. FINAL consolidated live shadow-test list (all instruments)

Status after the fix re-run: the gold `metal_agree` fix still leaves max DD ≈ 30%, above the 20% ceiling, so it is dropped from shadow. The DST-fixed USDJPY London ORB improved (Cent dev SR 1.45) but stays ≈ 80% concentrated in 2024 and ≈ 82% in BST. BTC T09 Cent is already running in live shadow.

| Priority | Instrument / profile / TF / strategy | Status | Gating conditions |
|---|---|---|---|
| **P0 — running** | `BTCUSD` Cent D1/H4/H1 `T09` Donchian | Reference, already in live shadow | Keep. Compare challengers against it on a drawdown-adjusted basis |
| **P1 — immediate** | `NZDJPY` Standard H4 `SQZ_p60_fixed_2p5r` [REOPENED] | BACKTEST VALIDATED | Needs Exness MT5 live feed. Verify real Standard spreads and min-lot skips. Pre-register forecast bands |
| **P1 — immediate** | `XAUUSD` Cent H4 `T09_20_10_atr_trail` | BACKTEST VALIDATED | Needs Exness MT5 live feed. Pre-register forecast bands |
| **P2 — challenger** | `BTCUSD` Cent H4 `ROC_EXITS` (trail 2.5) [REOPENED] | WATCHLIST | Pre-register bands. Turn on the rolling 5d/20d breaker. Log financing per side from MT5 (Pro: long ≈ 8.3%/yr, short 0). Holdout DD 16.3%. Judge against T09 |
| **P3 — challenger, lower** | `BTCUSD` Cent H4 `VOLEXP_EXITS` (time 120) [REOPENED] | WATCHLIST | Same gates. Holdout 2025 −9.8%, DD 17.2%. Optional if capacity is limited |
| **P3 — low, gated** | `USDJPY` Cent M15 `ORB_LONDON` (DST-fixed) + 20d breaker | UNDER INVESTIGATION | Shadow only the DST-fixed version with the breaker (dev DD ≈ 20.6%). Judge winter months too. 2024/BST concentration remains |
| **P3 — low** | `USDJPY` Standard M15 `ORB_ASIAN` | UNDER INVESTIGATION | DST-immune. Short leg weak on Cent, so prefer Standard. Check min-lot skips live |
| **P4 — optional** | `BRENT` Cent D1 seasonality | UNDER INVESTIGATION | ~2 trades/yr. Not a proof vehicle on 30–90 days |
| **P4 — re-verify first** | `WTI` Cent D1 `T09` | UNDER INVESTIGATION | Re-run on Exness MT5 WTI history (data-source switch) |
| **Not shadowed** | `XAUUSD` Cent H4 `T01 + metal_agree` (fixed) | Dropped | Fixed DD ≈ 30% > 20% ceiling |
| **Not shadowed** | `BTCUSD` Cent intraday (H1 C1 / VOL_EXP) | REJECTED (overturned) | Holdout SR 0.21; loses to T03 holdout benchmark |
| **Not shadowed** | `BTCUSD` Standard (all) | NO TRADE | Min-lot skips |
| **Hold** | `GBPJPY` Cent H4 carry, `GBPUSD` Cent D1 R09, `EURJPY` Cent D1 T01, `GBPJPY` Std H4 MA cross, `XAUUSD` Cent H1 GSR confirm | UNDER INVESTIGATION | As in section 6 |

No strategy is `OUT-OF-SAMPLE VALIDATED`. Live shadow with pre-registered bands remains the decisive test. FX, gold and oil shadow feeds need the Exness MT5 demo connection; BTC already runs on the free Binance feed.
