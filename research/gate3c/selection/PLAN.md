# Project APEX — Gate 3C: Strategy Selection & Allocation Method Comparison (Pre-Registered Plan)

**Workstream:** Gate 3C — Adaptive Strategy Selection & Allocation Engine Research
**Directory:** `research/gate3c/selection/`
**Protocols:** `adaptive-instrument-specific-system-protocol.md` (Sections 3–4, 18) and `multi-agent-orchestration-protocol.md`
**Scope:** Research only. No repository changes, no broker connections, no live orders.
**Pre-Registered:** 2026-12-25 (UTC / Africa/Accra) — written BEFORE running any selection experiment.

---

## 1. Research Question

Given the per-instrument candidate strategies discovered and audited in Gate 3 and Gate 3B, **does an adaptive, strictly causal strategy selection/allocation layer produce better, more robust portfolio results than:**
1. **(a)** a static best-per-instrument choice (nested walk-forward),
2. **(b)** equal-weight across all candidates,
3. **(c)** the single best reference strategy (`BTCUSD T09` alone), or
4. **(d)** `NO TRADE` (flat cash) —

using **ONLY information strictly available before each decision timestamp** and subject to the fixed owner risk limits plus the rolling multi-day drawdown breaker?

---

## 2. Candidate Pool (Imported Directly from Gate 3B & Audit Fixes)

Every candidate strategy is imported directly from its audited Gate 3B implementation (using the fixed versions in `gate3b/fixes/` for Metals GSR filter and FX Majors DST-aware session ORB). Each instrument also includes `NO TRADE` as an explicit first-class candidate.

**Primary Profile:** `exness-standard-cent` ($500 equity; all 9 instruments executable, 22 active strategies + 9 `NO TRADE`).
**Secondary Profile:** `exness-standard` ($500 equity; 5 FX instruments executable — `NZDJPY, USDJPY, GBPJPY, EURJPY, GBPUSD`, 11 active strategies + 5 `NO TRADE` — since BTC, XAU, BRENT, WTI are blocked by min-lot on Standard at $500).

| Instrument | Candidate ID | Timeframe | Source Module (Imported) | Key Parameters | Audit Status |
|---|---|---|---|---|---|
| **BTCUSD** | `BTC_T09_H4` | H4 | `gate3b/btc/run_dev.py` | T09 Donchian ensemble, 15% fin. | Reference survivor |
| **BTCUSD** | `BTC_T09_D1` | D1 | `gate3b/btc/run_dev.py` | T09 Donchian ensemble, 15% fin. | Reference survivor |
| **BTCUSD** | `BTC_ROC_EXITS_H4` | H4 | `gate3b/btc/run_dev.py` | `roc_d=20, trail_k=2.5, stop=2.0` | Watchlist challenger |
| **BTCUSD** | `BTC_VOLEXP_EXITS_H4` | H4 | `gate3b/btc/run_dev.py` | `k=1.0, time_bars=120, stop=2.0` | Watchlist challenger |
| **XAUUSD** | `XAU_T09_H4` | H4 | `gate3b/fixes/metals/strategies.py` | `T09MetalsDonchian((20,10)), atr_trail` | Audited shadow candidate |
| **XAUUSD** | `XAU_T01_H4` | H4 | `gate3b/fixes/metals/strategies.py` | `T01MetalsTSMOM(lb=30), atr_trail` | Unfiltered trend baseline |
| **XAUUSD** | `XAU_T01_GSR_FIX_H4` | H4 | `gate3b/fixes/metals/strategies.py` | `GSRFilteredStrategy(T01 lb=30, metal_agree)` | Fixed state-sync wrapper |
| **NZDJPY** | `NZDJPY_SQZ_H4` | H4 | `gate3b/fx-crosses/strategies.py` | `FxxVolSqueezeStrategy(pct_win=60, fixed_2p5r)` | Audited shadow candidate |
| **NZDJPY** | `NZDJPY_T09_D1` | D1 | `gate3b/fx-crosses/strategies.py` | `FxxT09DonchianStrategy(entry_n=20, fixed_2p5r)` | Dev trend alternative |
| **USDJPY** | `USDJPY_ORBLON_M15` | M15 | `gate3b/fixes/fx-majors/strategies.py` | `FX_SessionORB(ORB_LONDON, 7-8, time_stop)` | DST-fixed shadow candidate |
| **USDJPY** | `USDJPY_ORBASIA_M15` | M15 | `gate3b/fixes/fx-majors/strategies.py` | `FX_SessionORB(ORB_ASIAN, 0-6, time_stop)` | DST-fixed alternative |
| **USDJPY** | `USDJPY_R09_D1` | D1 | `gate3b/fixes/fx-majors/strategies.py` | `FX_R09_ZScore(w=20, z=2.5, time_stop)` | Swing alternative |
| **GBPJPY** | `GBPJPY_CARRY_H4` | H4 | `gate3b/fx-crosses/strategies.py` | `FxxCarryTiltStrategy(n=20, channel_exit)` | Watchlist (long-biased) |
| **GBPJPY** | `GBPJPY_T01_H4` | H4 | `gate3b/fx-crosses/strategies.py` | `FxxT01Strategy(lb=60, atr_trail)` | Non-carry trend alt |
| **EURJPY** | `EURJPY_T01_D1` | D1 | `gate3b/fx-crosses/strategies.py` | `FxxT01Strategy(lb=120, fixed_2p5r)` | Watchlist |
| **EURJPY** | `EURJPY_T09_D1` | D1 | `gate3b/fx-crosses/strategies.py` | `FxxT09DonchianStrategy(n=20, channel_exit)` | Trend alternative |
| **GBPUSD** | `GBPUSD_R09_D1` | D1 | `gate3b/fixes/fx-majors/strategies.py` | `FX_R09_ZScore(w=20, z=2.5, fixed_2.5R)` | Watchlist |
| **GBPUSD** | `GBPUSD_T09_D1` | D1 | `gate3b/fixes/fx-majors/strategies.py` | `FX_T09_Donchian(n=20, channel_exit)` | Trend alternative |
| **BRENT** | `BRENT_SEAS_D1` | D1 | `gate3b/energy/strategies.py` | `EnergySeasonalityStrategy(driving_seasonal)` | Watchlist |
| **BRENT** | `BRENT_T09_D1` | D1 | `gate3b/energy/strategies.py` | `T09DonchianStrategy((20,40,60,80))` | Trend alternative |
| **WTI** | `WTI_T09_D1` | D1 | `gate3b/energy/strategies.py` | `T09DonchianStrategy((20,40,60,80))` | Dev trend candidate |
| **WTI** | `WTI_SEAS_D1` | D1 | `gate3b/energy/strategies.py` | `EnergySeasonalityStrategy(driving_seasonal)` | Seasonal alternative |

---

## 3. Time Windows & Walk-Forward Discipline

- **Component History Generation:** Each component strategy runs once through `apexbt.BacktestEngine` from `2015-01-01` (`2017-08-17` for BTCUSD) through `2026-11-12` under exact Exness broker specs, spreads, commissions, swaps, and `ResearchOverrides(volume_step_fallback=0.01)`, producing exact trade-level events and daily mark-to-market return series.
- **Selection Walk-Forward Development OOS Period:** **`2019-01-01` -> `2024-12-31`** (6 full years, 24 quarterly decision dates: first UTC day of Jan, Apr, Jul, Oct). By `2019-01-01`, BTCUSD has 16.5 months of causal history and all other 8 instruments have >= 4 years.
- **Holdout Evaluation Period:** **`2025-01-01` -> `2026-11-12`** (8 quarterly decision dates). **Explicitly labelled `CONTAMINATED`** in all tables and reports because the component strategies were previously viewed in Gate 3 / Gate 3B holdouts.
- **Strict Causality Rule:** Any decision made at timestamp `t` may read ONLY component returns, trade stats, and market regime features from timestamps strictly `< t`. A dedicated automated causality test verifies that mutating all data `>= t` leaves decisions at `t` bit-for-bit identical.
- **Pre-Declared Lookback:** Trailing **504 trading days (~2 years)** (minimum 126 days; expanding if fewer than 504 days exist before `t`).

---

## 4. Selection & Allocation Methods Compared (7 Methods + 3 Benchmarks)

All methods re-estimate quarterly (minimum hold = 1 quarter). Switching regularisation uses **hysteresis margin `Delta_SR = 0.15`** (incumbent retained unless challenger beats incumbent's causal score by >= 0.15; we also run a `Delta_SR = 0.0` ablation and log every variant in the trials ledger).

1. **M1 — Static Best per Instrument (Nested Walk-Forward):** For each instrument, choose the single candidate with highest trailing 2-year OOS Sharpe (or `NO TRADE` if best <= 0), with hysteresis. Equal portfolio risk weight across active instruments, subject to owner risk limits.
2. **M2 — Trailing-Performance-Weighted (Shrinkage + Caps):** Compute shrunk trailing Sharpe `SR_shrunk = SR * (N / (N + 252))` for each candidate. Keep `max(0, SR_shrunk)`, cap per-candidate weight at `0.30` and per-instrument total weight at `0.40`, renormalize to allocate risk budget across active candidates (zero weight -> `NO TRADE`).
3. **M3 — Bayesian Model Averaging (BMA) with Skeptical Prior:** Conjugate Normal-Normal posterior on daily Sharpe `mu_k ~ N(0, tau_0^2)` with skeptical prior `tau_0 = 0.35 / sqrt(252)`, plus `NO TRADE` model at `mu = 0`. Posterior weights via tempered marginal likelihood (`T = 2.0`), allocating only to candidates with positive posterior mean `E[mu_k | D_{<t}] > 0`.
4. **M4 — Contextual Bandit (Regime-Aware Thompson Sampling):** Causal 4-state regime per instrument `r in {TREND_LOWVOL, TREND_HIGHVOL, RANGE_LOWVOL, RANGE_HIGHVOL}` (computed strictly from `close, high, low` up to `t-1`: `|SMA20 - SMA60| / ATR20` vs trailing 252d median for Trend/Range; `RV20` vs trailing 252d median for High/Low Vol). Maintain shrunk Gaussian posterior per `(candidate, regime)` backed by global prior. At each decision date `t`, draw Thompson samples (fixed seed 42; averaged over 50 draws for smooth allocation, plus pure 1-draw Thompson variant logged in ledger) to select active strategy or `NO TRADE`.
5. **M5 — Regime-Conditioned Deterministic Selection:** For each instrument, pick the candidate with highest shrunk trailing Sharpe inside the current causal regime `r(t-1)` (falling back to global trailing Sharpe if regime has < 60 days; `NO TRADE` if best <= 0), with hysteresis.
6. **M6 — Equal-Weight Across All Candidates:** Uniform weight `1/K` across all active candidates (still governed by the exact same owner risk limits and priority rule).
7. **M7 — NO TRADE Gate (Threshold-Gated Selection):** For each instrument, a candidate is eligible ONLY if its trailing 2-year OOS stats simultaneously satisfy: `Sharpe > 0.30`, `MaxDD < 20%`, and `Profit Factor > 1.10`. Pick the highest-Sharpe eligible candidate per instrument, else `NO TRADE`.
8. **Benchmarks:**
   - **B1a / B1b — BTC T09 Alone:** `BTC_T09_H4` alone and `BTC_T09_D1` alone under the exact same risk authority.
   - **B2 — Buy-and-Hold Basket:** Equal-weight buy-and-hold across the 9 instruments (daily returns).
   - **B3 — Flat / Cash (`NO TRADE`):** 0% return, 0% DD, 0 trades.

---

## 5. Portfolio Risk Authority & Priority Rule

All portfolio methods are evaluated through the same chronological **Portfolio Risk Authority** matching `apexbt.config.recommended_risk_config()`:
- **Initial Equity:** $500.00
- **Risk per Trade:** capped at **1.0%** of current equity (scaled by method allocation weight `w_i`, never exceeding 1.0%)
- **Max Concurrent Positions:** **4**
- **Max Aggregate Open Risk:** **2.0%** of current equity
- **Daily Drawdown Halt:** **2.5%** from 22:00 UTC day-start equity (halts new entries for the rest of the day)
- **Rolling Multi-Day Drawdown Breaker:** **4.0% over 5 calendar days** OR **6.0% over 20 calendar days** (halts new entries until rolling drawdown recovers below threshold; breaker-OFF sensitivity also reported for comparability)
- **Pre-Declared Priority Rule (Conflict Resolution):** When multiple candidate entry signals arrive at the same timestamp and risk slots/budget are constrained, entries are admitted in **descending order of the selection method's causal expected Sharpe at decision time `t`** (tie-breaker: alphabetical candidate ID).

---

## 6. Statistical Rigor & Overfitting Controls

- **Trials Ledger:** Every single method x hysteresis x breaker x profile configuration run is appended to `trials_ledger.jsonl`.
- **Deflated Sharpe Ratio (DSR):** Computed both at Gate 3C's own trial count `N_3c` and at the cumulative project trial count `N_total = 37,018 (Gate 3 + 3B non-BTC) + 5,278 (Gate 3B BTC) + N_3c`.
- **Probability of Backtest Overfitting (PBO via CSCV):** Combinatorially Symmetric Cross-Validation (Bailey et al. 2014) with `S = 12` equal-length 6-month blocks across the 6-year development OOS period (`C(12,6) = 924` exact IS/OOS partitions) over the full matrix of selection method configurations.
- **Metrics Reported per Method:** Dev OOS CAGR, Annualized Sharpe, Sortino, Max DD, Rolling 5d & 20d Max DD, Calmar, Total Trades, Turnover, Switch Frequency (switches / instrument-year), % Active vs `NO TRADE`, DSR, PBO, and CONTAMINATED 2025–2026 Holdout CAGR / Sharpe / Max DD.

---

## 7. Pre-Declared Recommendation Rule for the Live Selection Engine

We will recommend an adaptive method over simpler baselines ONLY if it satisfies ALL of:
1. Beats **Equal-Weight (M6)** and **Static Best (M1)** on Development OOS Sharpe and/or Calmar without increasing Max DD beyond 20%;
2. Exhibits **PBO < 0.50** (better than coin-flip overfitting risk);
3. Does not rely on excessive switching (switch frequency <= 2.0 switches / instrument-year);
4. Retains sensible behaviour on the CONTAMINATED holdout (no catastrophic regime collapse).

If no adaptive method beats Equal-Weight or Static/NO-TRADE-Gate cleanly, we will **honestly recommend the simplest robust rule** per Section 18 of the adaptive protocol.