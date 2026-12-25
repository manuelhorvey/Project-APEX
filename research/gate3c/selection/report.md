# Project APEX — Gate 3C: Strategy Selection & Allocation Method Comparison

**Date:** 2026-12-25 (UTC / Africa/Accra)  
**Directory:** `research/gate3c/selection/`  
**Pre-Registered Plan:** `PLAN.md` (written prior to running any selection experiment)  
**Scope:** Research only. No repository changes, no broker connections, no live orders.

---

## 1. Executive Verdict

**Core Question:** Given the audited Gate 3 / Gate 3B candidate strategies across 9 instruments (+ `NO TRADE`), does an adaptive, strictly causal strategy selection/allocation layer outperform (a) static best-per-instrument, (b) equal-weight, (c) single-asset `BTC T09`, or (d) `NO TRADE`?

**Honest Findings:**
1. **Adaptive selection does NOT beat Equal-Weight on Sharpe or CAGR.** On the primary profile (`exness-standard-cent`, 9 instruments, owner risk limits + rolling 5d 4% / 20d 6% drawdown breaker ON):
   - **Equal-Weight (`M6`, 0 switches/yr, 0 selection parameters)** achieves **Dev OOS Sharpe +0.97, CAGR +13.3%, Max DD 20.1%, Rolling 20d DD 8.3%** (and **+1.14 SR / 13.7% DD** with breaker OFF).
   - **Bayesian Model Averaging with Skeptical Prior (`M3`)** ties Equal-Weight on Sharpe (**+0.97**, CAGR +12.8%, Max DD 19.9%, 0.80 switches/inst-yr), because its skeptical prior shrinks trailing Sharpes heavily toward equal diversification while cleanly turning off weak instruments (`EURJPY` 19/24 quarters `NO TRADE`, `GBPUSD` 15/24 `NO TRADE`).
   - **Contextual Bandit — 50-Draw Smoothed Thompson Sampling (`M4`)** delivers slightly lower Sharpe (**+0.89**, CAGR +11.0%) but the **best Calmar (0.84) and lowest Max DD (13.1% Dev / 16.7% CONTAMINATED holdout)** of any multi-instrument portfolio.
   - **Performance Chasing (`M2`) fails badly:** even with shrinkage + weight caps, it suffers **30.6% Dev Max DD** and collapses to **−0.13 Sharpe / −40.3% DD** in the CONTAMINATED holdout.
   - **Single-Draw Thompson Bandit (`M4b`) is seed noise:** seed 42 hit Sharpe +1.06 (DD 28.4%), but a 10-seed check (seeds 42–51) revealed **mean SR = 0.71, std = 0.16, range [0.45, 1.06]** — confirming seed 42 was a lucky outlier.
   - **Regime-Conditioned Deterministic (`M5`, SR +0.59)** and **Hard NO-TRADE Gate (`M7`, SR +0.48)** underperform Equal-Weight substantially because hard switching sacrifices diversification and reacts late.
2. **Multi-instrument diversification DOES decisively beat `BTC T09` alone.** Equal-Weight (+0.97 SR, +13.3% CAGR), Skeptical BMA (+0.97 SR, +12.8% CAGR), and Smoothed Thompson Bandit (+0.89 SR, +11.0% CAGR, 13.1% DD) all beat `BTC_T09_H4` alone (+0.79 SR, +5.6% CAGR, −0.08 HO*) and `BTC_T09_D1` alone (+0.84 SR, +4.0% CAGR, −0.23 HO*).
3. **High Overfitting Risk in Selection-Method Choice (CSCV PBO = 72.8% on Cent):**
   - Across the 13 primary Cent breaker-ON selection configurations (`S = 12` equal 6-month blocks, `C(12,6) = 924` exact IS/OOS splits), **PBO = 0.7284** (median logit = **−0.6360**). Across all 26 Cent configs, **PBO = 0.5422**. On Standard FX (5 instruments, 13 configs), **PBO = 0.4167**.
   - **DSR:** Across `N_3c = 60` Gate 3C trials, highest DSR is **0.825** (`M3`) / **0.821** (`M6`) — below 0.95. Across all cumulative project trials (`N_total = 42,356`), **0 / 60** pass DSR (max **0.217**).
4. **Causality Verified:** Automated zero-look-ahead test (**21 checks**: 7 methods × 3 decision dates) mutated all future returns and regimes `>= t` and verified **bit-for-bit identical** weights and expected Sharpes at `t`.

---

## 2. Primary Method Comparison Table (`exness-standard-cent`, 9 Instruments, Breaker ON)

*Period: Development OOS = `2019-01-01 → 2024-12-31` (24 quarterly decisions, lookback = 504d). Holdout = `2025-01-01 → 2026-11-12` (**CONTAMINATED** — all component strategies were previously viewed in Gate 3 / 3B holdouts). Owner limits enforced on all runs: 1% max risk/trade, max 4 concurrent positions, 2% aggregate open risk, 2.5% daily halt + rolling 5d 4% / 20d 6% breaker. Ranked by Dev OOS Sharpe (excluding noisy 1-draw seed outlier).*

| Rank | Method | Hyst `ΔSR` | Dev OOS CAGR | Dev OOS Sharpe | Dev Max DD | Roll 5d DD | Roll 20d DD | Calmar | Trades | Switch Freq (/inst-yr) | Turnover (ann risk) | DSR (N=60) | DSR (N=42,356) | HO* CAGR (CONTAM.) | HO* Sharpe (CONTAM.) | HO* Max DD (CONTAM.) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **1** | **M6 Equal-Weight** | 0.00 | **+13.3%** | **+0.97** | 20.1% | 4.9% | 8.3% | 0.66 | 1,928 | **0.00** | 1.56 | 0.821 | 0.217 | +5.7% | +0.38 | 30.5% |
| **1 (tie)** | **M3 BMA Skeptical** | 0.00 | +12.8% | **+0.97** | **19.9%** | 4.8% | 9.9% | 0.64 | 1,432 | 0.80 | 1.24 | **0.825** | 0.214 | +2.3% | +0.21 | 23.7% |
| **3** | **M2 Perf-Weighted** | 0.00 | +15.9% | +0.90 | **30.6%** | 5.6% | 9.1% | 0.52 | 1,409 | 0.82 | 1.48 | 0.779 | 0.126 | **−7.7%** | **−0.13** | **40.3%** |
| **4** | **M4 Bandit Thompson-50** | 0.15 | +11.0% | +0.89 | **13.1%** | 4.5% | 7.8% | **0.84** | 1,304 | 1.00 | 1.02 | 0.751 | 0.143 | +7.2% | +0.48 | **16.7%** |
| **5** | **M1 Static Best (WF)** | 0.15 | +10.4% | +0.82 | 19.9% | 5.2% | 8.4% | 0.52 | 1,148 | 0.50 | 0.96 | 0.664 | 0.099 | +17.3% | +0.68 | 25.0% |
| **6** | **M4b Bandit-1 (10-seed mean)†** | 0.15 | +14.3%† | +0.71† | 20.2%† | 4.2% | 7.3% | 0.51 | 1,558 | 0.65 | 1.18 | 0.888† | 0.294† | +16.2%† | +0.88† | 17.6%† |
| **7** | **M5 Regime-Conditioned** | 0.15 | +6.8% | +0.59 | 20.0% | 4.5% | 8.2% | 0.34 | 1,231 | 1.05 | 1.01 | 0.381 | 0.024 | +0.1% | +0.09 | 22.5% |
| **8** | **M7 NO-TRADE Gate** | 0.15 | +4.7% | +0.48 | 22.8% | 5.0% | 8.4% | 0.21 | 871 | 0.65 | 0.73 | 0.270 | 0.013 | +13.7% | +0.72 | 20.5% |
| *Bench* | *B2 Buy-and-Hold (9-inst)* | — | +11.0% | +0.95 | 26.0% | 9.8% | 20.4% | 0.42 | 0 | 0.00 | 0.00 | 0.776 | 0.216 | +5.1% | +0.67 | 10.0% |
| *Bench* | *B1b BTC T09 D1 Alone* | — | +4.0% | +0.84 | 7.3% | 3.9% | 5.2% | 0.54 | 72 | 0.00 | 0.12 | 0.686 | 0.125 | −0.7% | −0.23 | 5.7% |
| *Bench* | *B1a BTC T09 H4 Alone* | — | +5.6% | +0.79 | 13.2% | 4.1% | 5.5% | 0.42 | 316 | 0.00 | 0.52 | 0.625 | 0.093 | −0.9% | −0.08 | 10.1% |
| *Bench* | *B3 Flat / Cash (NO TRADE)* | — | 0.0% | 0.00 | 0.0% | 0.0% | 0.0% | 0.00 | 0 | 0.00 | 0.00 | 0.022 | 0.000 | 0.0% | 0.00 | 0.0% |

*†`M4b_BANDIT_SINGLE` seed 42 was an extreme draw (Dev SR +1.06, DD 28.4%). Across 10 random seeds (42–51), its Dev OOS Sharpe averaged **0.71 ± 0.16** (min 0.45, max 1.06) and Max DD averaged **20.2%** (range 13.6%–28.4%).*

---

## 3. Secondary Profile (`exness-standard`, 5 FX Instruments, Breaker ON)

On `exness-standard` at $500, all 5 D1 FX strategies skip 99–100% of signals due to `MIN_LOT_EXCEEDS_BUDGET`, leaving only 5 executable H4/M15 FX candidates (`NZDJPY_SQZ_H4`, `USDJPY_ORBLON_M15`, `USDJPY_ORBASIA_M15`, `GBPJPY_CARRY_H4`, `GBPJPY_T01_H4`).

| Method | Dev OOS CAGR | Dev OOS Sharpe | Dev Max DD | Roll 20d DD | Switch Freq | HO* Sharpe (CONTAM.) |
|---|---:|---:|---:|---:|---:|---:|
| **M5 Regime-Conditioned** | +11.5% | **+1.02** | 13.2% | 6.4% | 0.54 | −0.11 |
| **M4 Bandit Thompson-50** | +9.3% | +0.88 | 15.4% | 6.6% | 0.46 | +0.22 |
| **M4b Bandit-1 (seed 42)** | +8.9% | +0.85 | 18.3% | 6.4% | 0.48 | +0.52 |
| **M6 Equal-Weight** | +9.2% | +0.73 | 15.7% | 6.7% | 0.00 | **+0.56** |
| **M1 Static Best (WF)** | +7.0% | +0.72 | 18.4% | 6.4% | 0.24 | +0.49 |
| **M3 BMA Skeptical** | +5.5% | +0.69 | 16.0% | 6.7% | 0.40 | **+0.56** |
| **M2 Perf-Weighted** | +7.6% | +0.69 | 22.0% | 7.0% | 0.27 | +0.27 |
| **M7 NO-TRADE Gate** | −0.4% | −0.03 | 19.2% | 6.3% | 0.38 | +0.35 |
| *B2 Buy-and-Hold (5 FX)* | +2.7% | +0.48 | 11.3% | 7.6% | 0.00 | +0.38 |

*Note: Although `M5` led Dev OOS on Standard FX (+1.02), it flipped negative (−0.11) in the CONTAMINATED holdout, while `M6 Equal-Weight` and `M3 BMA Skeptical` tied for the highest holdout Sharpe (+0.56).*

---

## 4. Hysteresis & Rolling Drawdown Breaker Ablations (Cent)

| Method | Hysteresis `ΔSR` | Breaker | Dev OOS Sharpe | Dev CAGR | Dev Max DD | Roll 20d DD | Switch Freq |
|---|---:|---|---:|---:|---:|---:|---:|
| M1 Static Best | **0.15** | ON | **+0.82** | +10.4% | 19.9% | 8.4% | **0.50** |
| M1 Static Best | 0.00 | ON | +0.75 | +9.7% | 18.6% | 8.4% | 0.82 |
| M4 Bandit-50 | **0.15** | ON | +0.89 | +11.0% | **13.1%** | 7.8% | **1.00** |
| M4 Bandit-50 | 0.00 | ON | +0.90 | +10.4% | 15.9% | 7.8% | 1.29 |
| M3 BMA Skeptical | 0.00 | ON | +0.97 | +12.8% | **19.9%** | 9.9% | 0.80 |
| M3 BMA Skeptical | 0.00 | OFF | +1.11 | +15.2% | 22.1% | 10.2% | 0.80 |
| M6 Equal-Weight | 0.00 | ON | +0.97 | +13.3% | 20.1% | 8.3% | 0.00 |
| M6 Equal-Weight | 0.00 | OFF | +1.14 | +15.5% | 13.7% | 8.4% | 0.00 |

**Key Takeaways:**
- **Hysteresis (`ΔSR = 0.15`) works as intended:** cuts switch frequency by 23–39% (`M1`: 0.82 → 0.50; `M4`: 1.29 → 1.00) while improving `M1` Sharpe (+0.75 → +0.82) and cutting `M4` Max DD (15.9% → 13.1%).
- **Rolling 5d 4% / 20d 6% Breaker:** compresses rolling 20d DD cleanly below ~10% across every method (vs 20.4% for Buy-and-Hold), at a modest cost of ~0.10–0.17 Sharpe on the strongest trend periods when the breaker temporarily halts re-entries after a sharp pullback.

---

## 5. Per-Instrument Selected Strategy Over Time (Cent, 24 Dev Quarters: 2019–2024)

Full quarterly timeline is stored in `results/selected_timeline_cent.json` and visualized in `plots/03_selected_timeline_cent.png`.

| Instrument | M3 BMA Skeptical (Quarters / 24) | M1 Static Best, ΔSR=0.15 (Quarters / 24) | M4 Bandit-50, ΔSR=0.15 (Quarters / 24) |
|---|---|---|---|
| **BTCUSD** | `VOLEXP_H4` (17), `T09_D1` (3), `ROC_H4` (3) | `VOLEXP_H4` (16), `T09_D1` (4), `T09_H4` (2) | `VOLEXP_H4` (11), `T09_D1` (6), `ROC_H4` (4) |
| **XAUUSD** | `T09_H4` (10), `T01_GSR_FIX` (9), `NO_TRADE` (3) | `T09_H4` (14), `T01_GSR_FIX` (10) | `T09_H4` (13), `T01_GSR_FIX` (9), `NO_TRADE` (1) |
| **NZDJPY** | `SQZ_H4` (12), `T09_D1` (6), `NO_TRADE` (6) | `SQZ_H4` (15), `T09_D1` (8), `NO_TRADE` (1) | `SQZ_H4` (15), `T09_D1` (9) |
| **USDJPY** | `R09_D1` (9), `NO_TRADE` (8), `ORBLON_M15` (6) | `R09_D1` (10), `ORBLON_M15` (8), `NO_TRADE` (4) | `ORBLON_M15` (14), `R09_D1` (8), `NO_TRADE` (1) |
| **GBPJPY** | `NO_TRADE` (11), `CARRY_H4` (7), `T01_H4` (6) | `T01_H4` (10), `CARRY_H4` (10), `NO_TRADE` (4) | `CARRY_H4` (10), `NO_TRADE` (8), `T01_H4` (6) |
| **EURJPY** | **`NO_TRADE` (19)**, `T01_D1` (5) | `T01_D1` (12), `NO_TRADE` (11), `T09_D1` (1) | `NO_TRADE` (11), `T01_D1` (8), `T09_D1` (5) |
| **GBPUSD** | **`NO_TRADE` (15)**, `R09_D1` (9) | `R09_D1` (15), `NO_TRADE` (9) | `R09_D1` (17), `NO_TRADE` (4), `T09_D1` (3) |
| **BRENT** | `T09_D1` (10), `SEAS_D1` (8), `NO_TRADE` (6) | `T09_D1` (16), `SEAS_D1` (8) | `T09_D1` (19), `SEAS_D1` (3), `NO_TRADE` (2) |
| **WTI** | `T09_D1` (11), `NO_TRADE` (7), `SEAS_D1` (6) | `T09_D1` (15), `SEAS_D1` (7), `NO_TRADE` (2) | `T09_D1` (13), `SEAS_D1` (7), `NO_TRADE` (4) |

---

## 6. Overfitting Audit: CSCV PBO & DSR

- **CSCV PBO (`S = 12` equal 6-month blocks, 924 exact partitions):**
  - `exness-standard-cent` (Breaker ON, `M = 13` configs): **PBO = 0.7284**, median logit = **−0.6360**, mean OOS rank = 42.1%.
  - `exness-standard-cent` (All configs, `M = 26`): **PBO = 0.5422**, median logit = **−0.2318**.
  - `exness-standard` (Breaker ON, `M = 13`): **PBO = 0.4167**, median logit = **+0.6360**.
- **Interpretation:** On Cent, selecting the "winning" selection algorithm based on historical Dev OOS Sharpe underperforms the median method out-of-sample **72.8% of the time**. The differences among `M6 Equal-Weight` (+0.97), `M3 BMA Skeptical` (+0.97), `M4 Bandit-50` (+0.89), and `M1 Static Best` (+0.82) are well within sampling noise, whereas aggressive performance chasing (`M2`) and hard regime switching (`M5`) actively degrade robustness.

---

## 7. Recommended Selection Engine Specification for Live Shadow / Paper Mode

Applying the pre-declared decision rule in `PLAN.md` Section 7 (which requires beating Equal-Weight AND `PBO < 0.50` to justify adaptive complexity): **no adaptive selection algorithm clears the bar to replace simple diversified allocation.**

### Recommended Production / Shadow Allocation Spec (Engine 02):
1. **Active Allocation Rule (Capital / Paper Authority):** **Equal-Weight across Audited Shadow-Approved Strategies Only** (`M6` baseline, zero quarterly performance-chasing, zero switching turnover):
   - Default risk per trade = **0.50%** of equity (max **1.00%** owner cap), so up to **4 concurrent positions** fit cleanly inside the **2.0% aggregate open risk** cap.
   - Eligible pool restricted strictly to audited shadow-approved candidates (starting with `BTC_T09_H4/D1`, `XAU_T09_H4`, `NZDJPY_SQZ_H4`, plus low-priority DST-fixed `USDJPY_ORBLON_M15` with breaker ON — NOT all 22 dev candidates).
   - **Priority Rule** on simultaneous signals: fixed pre-registered priority by audited shadow tier (tie-breaker: lowest current correlation / alphabetical).
   - **Independent Risk Authority (Hard `NO TRADE` Enforcement):** Owner limits (1% risk/trade, max 4 positions, 2% aggregate open risk, 2.5% daily DD halt) + `recommended_risk_config()` rolling **5d 4% / 20d 6% DD breaker**, plus live degradation alarms that automatically suspend any individual strategy into `NO TRADE` if live performance breaches its pre-registered forecast band.
2. **Parallel Shadow Challengers (Logging Only, Zero Capital Authority):**
   - Log **`M3_BMA_SKEPTICAL`** (skeptical prior `τ_0 = 0.35 / sqrt(252)`, quarterly re-estimation) and **`M4_BANDIT_THOMPSON`** (50-draw smoothed contextual bandit, hysteresis `ΔSR = 0.15`, which achieved the lowest 13.1% Dev DD / 0.84 Calmar) alongside Equal-Weight in live shadow mode. Only promote an adaptive allocator after ≥ 6 months of clean live forward evidence shows statistically credible outperformance over Equal-Weight.

---

## 8. Deliverables & Artifacts

- `PLAN.md` — Pre-registered experiment design, candidate pool, methods, risk authority, and decision rule.
- `stage1_generate_components.py` — Exact component strategy generator importing audited/fixed Gate 3B strategies via `apexbt`.
- `stage2_selection_engine.py` — Strictly causal selection engine (7 methods + 4 benchmarks), automated 21-check causality test, DSR, and CSCV PBO.
- `stage3_make_plots.py` — Chart generator.
- `trials_ledger.jsonl` — Full ledger of all 60 Gate 3C configurations (with DSR at N=60 and N=42,356).
- `results/components_cent.json`, `results/components_standard.json`, `results/market_regimes.json`
- `results/selection_results.json`, `results/selected_timeline_cent.json`, `results/pbo_cscv.json`, `results/equity_curves_cent.json`
- `plots/01_equity_curves_cent.png` — Cumulative equity curves & underwater drawdowns (Cent, Breaker ON).
- `plots/02_method_comparison_and_pbo.png` — Dev OOS Sharpe vs Max DD scatter + CSCV PBO comparison.
- `plots/03_selected_timeline_cent.png` — Per-instrument quarterly selected strategy timeline (`M3 BMA` vs `M1 Static Best`).
