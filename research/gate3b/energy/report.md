# Project APEX — Gate 3B Instrument-Specific Discovery Report: ENERGY (APEX-G3B-NRG)

**Agent:** APEX-G3B-NRG (Energy Specialist)  
**Folder:** `research/gate3b/energy/`  
**Date:** 2026-12-25  
**Harness:** Fixed Gate 3 Harness (`research/gate3/harness/`)  
**Total Trials Logged (`trials_energy.jsonl`):** **14,306** (3 instruments × 2 profiles × 4 timeframes × 11 strategy families; `sr_var = 4.918e-4`)  
**No-Look-Ahead Self-Test:** All 12 causal checks PASSED before any discovery run.

---

## 1. Executive Summary & Per-Instrument Suitability Table

Across **14,306** walk-forward trials covering **WTI**, **BRENT**, and **NATGAS** on **Exness Standard Cent** and **Exness Standard** ($500 equity, 1% = $5 risk/trade, 2% aggregate cap, 2.5% daily DD halt, 1.5% p.a. symmetric financing drag, $0.04 crude spread / $0.005 natgas spread):

- **Zero `ADMIT-CANDIDATE` strategies** survive full multiple-testing (DSR) + cost stress + one-shot 2025–2026 holdout.
- **One `WATCHLIST` candidate:** **BRENT — Exness Standard Cent — Swing (D1)** using **`REOPENED_ENERGY_SEASONALITY`** (`driving_seasonal`, long Feb–Jun / short Sep–Nov, signal exit): Dev WF OOS **SR +0.326** (+18.6%, -9.1% MaxDD, 52 trades, 0 skipped), cost-invariant up to 2.0× spread (+0.248), and **clean Holdout SR +0.229** (+2.9%, 4 trades), capped at `WATCHLIST` by `DSR = 0.000` (`N = 14,306`) and thin holdout trade count.
- **One notable near-miss (`NO TRADE`):** **WTI — Exness Standard Cent — Swing (D1)** using **`T09_DONCHIAN`** (`(10,20,40,60)`, `fixed_2p5r` exit) achieved the strongest Dev OOS in Energy (**WF SR +0.486**, **fixed modal SR +0.641**, 1.5×/2.0× cost-invariant at +0.631/+0.634, 75% grid positive, 0% MC loss probability), but went **flat-to-negative in the 2025–2026 Yahoo `CL=F` holdout** (**1.0× SR -0.032**, **1.5× SR -0.525**, 11 trades) with `DSR = 0.0065`.
- **Intraday (H1 & M15) = `NO TRADE` everywhere.** Retail crude spreads ($0.04 + 15% per-side slippage ≈ $0.052 round-trip) represent ~15% of H1 ATR and ~30% of M15 ATR, turning every high-turnover family sharply negative.
- **NATGAS = `NO TRADE` on both profiles.** Not offered on Exness Standard Cent, and 100% blocked (0 trades across all 9 families) by `MIN_LOT_EXCEEDS_BUDGET` on Exness Standard D1 at $500 equity.

### Per-Instrument × Profile × Horizon Suitability Table

| Instrument | Profile | Horizon | Verdict | Best Candidate (TF) | WF OOS SR | WF OOS Ret / MaxDD | Roll 5d / 20d DD | Trades (Skip) | Cost 1.0/1.5/2.0× SR (Modal) | DSR (`N=14,306`) | Holdout SR (1.0× / 1.5×) [Label] |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **BRENT** | Exness Cent | **Swing** | **WATCHLIST** | `REOPENED_ENERGY_SEASONALITY` (D1, `driving_seasonal`) | **+0.326** | +18.6% / -9.1% | -5.1% / -7.9% | 52 (0) | +0.250 / +0.253 / +0.248 | 0.000 | **+0.229 / +0.227** [clean, 4 tr] |
| **BRENT** | Exness Cent | Intraday | **NO TRADE** | `REOPENED_MA_CROSS` (H1, 50/200) | +0.039 | -9.2% / -34.5% | -11.2% / -13.6% | 587 (22) | -0.050 / -0.099 / -0.160 | 0.000 | +0.210 / +0.185 [clean, 73 tr] |
| **BRENT** | Exness Std | Swing | **NO TRADE** | *Blocked by min lot* (D1: 0 tr; H4: 7–14 tr) | 0.000 | 0.0% / 0.0% | — | 0 (1,173+) | — | — | — |
| **BRENT** | Exness Std | Intraday | **NO TRADE** | `T09_DONCHIAN` (H1, ch=24) | +0.200 | +10.7% / -18.6% | -3.7% / -6.5% | 278 (971) | -0.379 / -0.440 / -0.862 | 0.000 | -0.544 / -0.302 [part. contam., 63 tr] |
| **WTI** | Exness Cent | **Swing** | **NO TRADE** *(near-miss)* | `T09_DONCHIAN` (D1, 10/20/40/60, `fixed_2p5r`) | **+0.486** | +15.7% / -8.8% | -2.1% / -3.3% | 37 (0) | **+0.641 / +0.631 / +0.634** | 0.0065 | **-0.032 / -0.525** [part. contam., CL=F, 11 tr] |
| **WTI** | Exness Cent | Intraday | **NO TRADE** | `T01_TSMOM` (H1, lb=480, `atr_trail`) | +0.066 | -4.7% / -39.7% | -9.3% / -10.5% | 564 (6) | -0.467 / -1.039 / -1.615 | 0.000 | +0.542 / +0.222 [part. contam., CL=F, 412 tr] |
| **WTI** | Exness Std | Swing | **NO TRADE** | *Blocked by min lot* (D1: 0 tr; H4: 1–15 tr) | 0.000 | 0.0% / 0.0% | — | 0 (1,053+) | — | — | — |
| **WTI** | Exness Std | Intraday | **NO TRADE** | `T01_TSMOM` (H1, lb=240, `signal`) | +0.386 | +29.9% / -21.1% | -13.3% / -17.2% | 139 (372) | -0.003 / -0.086 / -0.487 | 0.000 | -0.542 / -1.054 [part. contam., CL=F, 20 tr] |
| **NATGAS** | Exness Cent | Swing / Intraday | **NO TRADE** | *NOT OFFERED* on Exness Standard Cent | — | — | — | — | — | — | — |
| **NATGAS** | Exness Std | Swing | **NO TRADE** | *Blocked by min lot* (0 trades across all 9 families) | 0.000 | 0.0% / 0.0% | — | 0 (682) | — | — | — |
| **NATGAS** | Exness Std | Intraday | **NO TRADE** | *No intraday data* (Yahoo `NG=F` is D1 only) | — | — | — | — | — | — | — |

---

## 2. Verification of Gate 3 Standalone `T02` Cent D1 Claim

Gate 3 Specialist A reported standalone `T02` Cent D1 OOS Sharpe of **+0.510 on WTI** and **+0.254 on BRENT**. We explicitly verified standalone `T02 (21, 63, 252)` (`rebal=21`, `signal` exit) on the **fixed harness** per instrument:

| Instrument | Gate 3 Reported SR | Fixed Harness Dev SR (`1.0× ATR` stop) | Fixed Harness Dev SR (`1.5× ATR` stop) | Fixed Harness WF Adaptive `T02` OOS SR | Fixed Harness Holdout SR (`1.0× ATR`) |
|---|---:|---:|---:|---:|---:|
| **WTI** (Cent D1) | +0.510 | **-0.044** | -0.036 | **-0.051** (184 tr) | +0.177 (Yahoo `CL=F`, part. contam.) |
| **BRENT** (Cent D1) | +0.254 | **+0.100** | +0.085 | **-0.026** (150 tr) | +0.246 (HistData, part. contam.) |

**Conclusion:** Standalone `T02` multi-horizon trend on WTI/BRENT does **not** reproduce +0.51 / +0.25 on the fixed harness over the full canonical development period. On WTI Cent D1, **Donchian breakout (`T09`)** with a fixed 2.5R target (+0.486 WF / +0.641 modal) decisively outperformed `T02` (-0.051) in development, though it stalled in 2025–2026 holdout.

---

## 3. WTI Data Gap Policy & Holdout Caveat

Canonical HistData WTI has an unpatched **2.5-year gap from `2023-12-01` through `2026-06-28`**:
1. **Development:** Truncated cleanly at `2023-11-30` (zero stitched or synthetic bars).
2. **Primary Holdout (D1, H4, H1):** Evaluated on **Yahoo `CL=F` continuous front-month futures** (`parquet/yahoo/WTI/WTI_D1.parquet` and `parquet/yahoo_intraday/WTI/WTI_FUT_{H4,H1}.parquet`), causally warmed up on `2024-08-04..2024-12-31` and evaluated strictly on `2025-01-01..2026-12-24`. Explicitly flagged as `source_switch` (futures roll jumps possible; not HistData CFD bid).
3. **Secondary / Canonical Tail Holdout (D1, H4, H1; sole holdout for M15):** HistData post-gap tail `2026-06-29..2026-11-13` (~4.5 months; flagged `limited_holdout_coverage`). On this tail, WTI Cent D1 `T09_DONCHIAN` had only 1 trade (`SR = -1.101`, `-1.4%`).

---

## 4. Detailed Findings by Hypothesis Family

### 4.1 REOPENED Hypotheses Tested
1. **`REOPENED_ENERGY_SEASONALITY` (Driving Season on Crude; Winter/Injection on NATGAS):**
   - **BRENT Cent D1 (`WATCHLIST`):** Long Feb–Jun / Short Sep–Nov (`driving_seasonal`, `signal` exit) was the **only** Energy configuration to deliver positive WF OOS (**+0.326**), positive modal OOS (**+0.250**), complete cost immunity (**2.0× spread SR +0.248**), and positive clean holdout (**+0.229**). However, it only triggers ~4 trades/year (52 dev trades, 4 holdout trades), has `DSR = 0.000` across 14,306 trials, and its 95% bootstrap CI `[-0.259, +0.736]` spans zero.
   - **WTI Cent D1:** Same family was only mildly positive (**WF SR +0.088**, +3.4%, 85 trades).
   - **NATGAS Standard D1:** Untradeable at $500 equity (0 trades, 100% `MIN_LOT_EXCEEDS_BUDGET`).
2. **`REOPENED_EIA_INVENTORY` (Wednesday EIA Petroleum Status Report):**
   - **Clear Fail across every timeframe and crude benchmark:** BRENT D1 `-0.210` (535 tr), BRENT H1 `-1.159` (398 tr), BRENT M15 `-0.264` (158 tr), WTI D1 `-0.014` (503 tr), WTI H1 `-0.437` (340 tr), WTI M15 `-0.017` (102 tr). Both momentum-follow and fade variants lose to spreads and post-release whipsaw.
3. **`REOPENED_SESSION_BO` (Asian-to-London, London Open, NY Open Breakouts):**
   - **Catastrophic Fail on H1 & M15:** BRENT Cent H1 `-1.144` (1,732 tr), BRENT Cent M15 `-1.671` (756 tr), WTI Cent H1 `-0.539` (1,520 tr), WTI Cent M15 `-1.225` (515 tr). High turnover + retail spreads guarantee rapid capital erosion.
4. **`REOPENED_VOL_SQUEEZE` (NR7 / ATR Compression Breakout):**
   - Showed a brief H4 OOS flicker on WTI Cent (**WF SR +0.252**, +22.9%, 343 tr), but its modal selected config (`nr7` + `fixed_2p5r`) was unstable (0% of fixed grid positive, median SR `-0.216`) and took 0 trades in Yahoo `CL=F` holdout. Negative on BRENT and all H1/M15 cells.
5. **`REOPENED_MA_CROSS` & `REOPENED_ROC_TREND`:**
   - Weak/negative across D1, H4, H1 (best was WTI Cent D1 `ROC_TREND` at `+0.186`, beaten by `T09_DONCHIAN`).

### 4.2 Causal Regime Breakdown & Disable Conditions (Top 2 Swing Candidates)
- **BRENT Cent D1 — `REOPENED_ENERGY_SEASONALITY`:**
  - Works primarily in **low-volatility and trending seasonal windows**; vulnerable to **geopolitical supply shocks / high-vol range whipsaws** (e.g., sudden OPEC+ cuts or Middle East spikes during the Sep–Nov short window).
  - **Disable conditions (if ever promoted from WATCHLIST):** Disable short leg when causal 20-bar ATR exceeds 2× 126-bar median ATR or when Brent trades above its 50-day SMA by > 1.5 ATR; enforce a **rolling 20-day drawdown halt of -8%**.
- **WTI Cent D1 — `T09_DONCHIAN` (Near-miss, `NO TRADE`):**
  - Positive across 75% of parameter grid in 2012–2023 trending/crisis oil regimes (2014–15 crash, 2020 crash/rebound, 2022 surge), but **bleeds in range-bound 2025–2026 crude markets** (holdout SR `-0.032` at 1.0×, `-0.525` at 1.5×).

### 4.3 Broker Feasibility & Capital Constraints
- **Exness Standard Cent** executes **98–100%** of signals on WTI and BRENT across all timeframes (0.01 lot = 0.1 bbl = $0.10/$1), but **does not offer NATGAS**.
- **Exness Standard** executes **0%** of D1 signals on WTI, BRENT, and NATGAS and **<2%** of H4 crude signals (`MIN_LOT_EXCEEDS_BUDGET`). On H1/M15 Standard executes 38–66% of crude signals, involuntarily skipping high-volatility bars — which occasionally creates an illusory IS/WF Sharpe boost (e.g., WTI Std H1 `T01` +0.386) that collapses out-of-sample in holdout (`-0.542`).
- **Minimum capital to unlock D1 swing on Exness Standard at 1% risk (1.5× median ATR stop):** ~$2,850 for WTI/BRENT and ~$2,600 for NATGAS.

---

## 5. Figures & Artifacts

- `PLAN.md` — Pre-declared experiment plan and parameter grids.
- `strategies.py`, `common.py`, `run_discovery.py`, `run_evaluation.py`, `make_plots.py` — Reproducible discovery, diagnostics, holdout, and plotting code.
- `trials_energy.jsonl` — Complete merged trial ledger (**14,306 trials**).
- `results/WTI.json`, `results/BRENT.json`, `results/NATGAS.json`, `results/summary.json`, `results/equity_curves.json` — Full per-instrument diagnostics, cost/param sensitivity, regime breakdowns, benchmarks, and one-shot holdouts.
- `fig1_energy_oos_heatmap.png` — Strategy family × instrument × profile × timeframe OOS Sharpe heatmap.
- `fig2_energy_equity_curves.png` — Stitched OOS & 2025–2026 Holdout equity curves for top nominated Energy strategies.
- `fig3_energy_feasibility_and_costs.png` — Cent vs Standard execution feasibility & 1.0×/1.5×/2.0× cost stress sensitivity.
