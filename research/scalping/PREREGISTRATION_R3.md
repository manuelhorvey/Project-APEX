# Pre-Registered Scalping Edge Search — Round 3 (HTF Regime, Liquidity Filters, M5 & Cross-Symbol Pooling)

- **Status:** Pre-registered before any Round 3 evaluation run
- **Date (UTC):** 2026-12-31
- **Branch:** `research/scalping-edge-r3-prereg`
- **Reference Accounts:** Exness **Pro** (current demo `436921728`) and Exness **Zero** at balance **$504.31** (1% risk = `$5.0431`, min lot `0.01`, mandatory minimum net R:R `1:2.5`).
- **Governance:** Every trial is counted honestly. Mandatory pass criteria (`DSR >= 0.95` at cumulative trials, `PBO < 0.50`, `>= 50%` feasibility at `$504.31`, etc.) are **unchanged** and never lowered. `NO TRADE` remains a valid outcome. Zero invented data.

---

## 1. Round-2 Standard-Account Anomaly Sanity Check

In Round 2 (`research/scalping/results_r2/RESULTS_R2.md`), the account-level summary for Exness `standard` showed a maximum net expectancy of `+1.8973R`, Sharpe `+2.33`, and study DSR `0.3926` (`0.0598` cumulative). Direct inspection of `walkforward_r2_results.json` confirms:

- **Source pair:** `SCALP_TOD_MEAN_REVERSION_M15` on `AUDUSD` under `standard`.
- **OOS trade count:** **`10` trades total** across 3 years (`0` in fold 1, `0` in fold 2, `7` in fold 3, `3` in fold 4).
- **Root cause:** Standard's wider spread (`12 pts` typical vs `7 pts` on Pro) caused the hygiene (`spread / ATR <= 0.25`) and cost (`cost_to_reward <= 0.35`) gates to reject almost all normal-volatility setups, leaving only 10 extreme-ATR setups that happened to hit 3.5R–4.5R targets.
- **Verdict on anomaly:** **Low-sample artifact (`n = 10 < 30`)**, not a code bug and not a real edge. On Pro (where 62 OOS trades pass), the same strategy yields `+0.3035R`, Sharpe `+0.70`, study DSR `0.0428`, cumulative DSR `0.0006`.

---

## 2. Target Round-2 Leaders

Round 3 focuses strictly on the top Round-2 candidates:
- `SCALP_VWAP_REVERSION_M15` on `EURUSD` (Zero: `+0.1863R`, 370 trades, study DSR `0.2209`, PBO `0.00`, 100% feasible) and `XAUUSD` (Pro: `+0.1203R`, 980 trades, study DSR `0.1632`, PBO `0.09`)
- `SCALP_TOD_MEAN_REVERSION_M15` on `AUDUSD` (Pro: `+0.3035R`, 62 trades) and `BTCUSD` (Raw/Zero: `+0.16–0.18R`, 140 trades)
- Round-1 `EMA_PULLBACK_M15` and `BREAKOUT_RETEST_M15` on `XAUUSD` (Zero Sharpe `+1.19/+1.23`) and `BTCUSD` (Raw Spread Sharpe `+1.13`)

---

## 3. Pre-Registered Round-3 Hypotheses (4 Disciplined Hypotheses)

### H1 — Higher-Timeframe (H4) Causal Regime & Directional Bias Filter
Uses APEX's strictly causal `CausalTrendVolRegimeClassifier` (`src/apex/regimes/classifier.py`) computed on closed **H4** bars (`h4_close_ts <= m15_bar_ts`, zero look-ahead) plus H4 `EMA(20) / EMA(50)` directional bias:
- **Mean-reversion leaders** (`R3_HTF_VWAP_REV_M15` on `EURUSD`, `XAUUSD`; `R3_HTF_TOD_MR_M15` on `AUDUSD`, `BTCUSD`): permitted **only** when H4 regime is `RANGING_LOW_VOL` or `RANGING_HIGH_VOL` (vetoed in `TRENDING_*` and `STRESS`).
- **Trend/breakout leaders** (`R3_HTF_EMA_PB_M15`, `R3_HTF_BRK_RET_M15` on `XAUUSD`, `BTCUSD`): permitted **only** when H4 regime is `TRENDING_LOW_VOL` or `TRENDING_HIGH_VOL` **and** trade direction aligns with H4 `EMA(20) vs EMA(50)`.
- *Pairs:* 8.

### H2 — Peak-Liquidity Session + Tight Spread/Volatility Regime Gate (Combined with H1)
Adds a strict microstructure quality gate on top of H1:
- **Peak session:** `08:00–16:00 UTC` (London/NY core) for `EURUSD` and `XAUUSD`; `00:00–06:00` & `16:00–20:00 UTC` for `AUDUSD` mean-reversion; `07:00–20:00 UTC` for `BTCUSD`.
- **Tight spread/ATR gate:** `spread / ATR(14) <= 0.12` (vs `0.25` baseline).
- **Volatility floor:** `ATR(14) >= 0.85 * rolling_median_100(ATR(14))` (avoids dead-chop compression).
- *Pairs:* 8 (`R3_LIQ_VWAP_REV_M15`, `R3_LIQ_TOD_MR_M15`, `R3_LIQ_EMA_PB_M15`, `R3_LIQ_BRK_RET_M15`).

### H3 — Finer Entry Granularity (Causal M5 from Genuine Local Gate 3 M1 Parquet)
Genuine local M1 parquets exist for `EURUSD`, `XAUUSD`, and `AUDUSD` (`gate3/data/parquet/histdata/{SYM}/{SYM}_M1.parquet`). `BTCUSD` has no local M1/M5 data and is excluded (no fabricated data). M5 bars are resampled strictly right-closed/left-labeled from M1 and paired with aligned spreads.
- *Pairs:* 3 (`R3_HTF_VWAP_REV_M5` on `EURUSD`, `XAUUSD`; `R3_HTF_TOD_MR_M5` on `AUDUSD`).

### H4 — Cross-Symbol Pooled Portfolio Hypothesis (Statistical Power Test)
Pools chronological OOS trades across symbols under one frozen strategy family (1% risk per trade, non-overlapping per symbol) to test whether cross-symbol diversification raises sample size and portfolio Sharpe enough to clear `DSR >= 0.95`:
1. `R3_POOL_VWAP_REV_M15`: `SCALP_VWAP_REVERSION_M15` pooled across all 6 symbols (`EURUSD`, `XAUUSD`, `AUDUSD`, `GBPUSD`, `USDJPY`, `BTCUSD`).
2. `R3_POOL_MR_LEADERS_M15`: H1-filtered mean-reversion leaders (`EURUSD`, `XAUUSD`, `AUDUSD`, `BTCUSD`).
3. `R3_POOL_TREND_LEADERS_M15`: H1-filtered trend/breakout leaders (`XAUUSD`, `BTCUSD`).
- *Portfolios:* 3.

---

## 4. Compact Exit Grid & Honest Trial Ledger

- **Exit grid (4 configs, all `>= 2.5` charter R:R):** `stop_atr_multiple in {1.2, 1.5} × target_rr_multiple in {2.8, 3.6}`.
- **Round-3 new alpha trials (`N_study_r3`):** `(8 + 8 + 3 + 3) = 22` pairs/portfolios × `4` configs = **`88`** new trials.
- **Prior cumulative APEX trials (through Round 2):** **`42,975`**.
- **Round-3 cumulative APEX trials (`N_cumulative_r3`):** `42,975 + 88 =` **`43,063`**.

---

## 5. Walk-Forward Protocol, Costs & Mandatory Pass Criteria

- **Walk-forward:** Identical 4 anchored expanding-window OOS folds (2024–2026) with 24h embargo, next-bar open fills, worst-case SL-before-TP tie-break, rollover blackout `21:55–22:15 UTC`, max hold 24h.
- **Accounts evaluated:** Exness `pro` and `zero` using the exact official cost schedule from `PREREGISTRATION_R2.md`.
- **Mandatory pass criteria (all required simultaneously):**
  - `OOS trades >= 30`
  - `OOS net expectancy (R) > 0.0` and `OOS net expectancy ($) > 0.0` at `$504.31` (1% = `$5.0431`)
  - `OOS Profit Factor > 1.0`
  - `DSR(N_cumulative = 43,063) >= 0.95` (with `DSR(N_study = 88)` also reported)
  - `CSCV PBO < 0.50` (`S = 8` blocks, 70 splits)
  - `$504.31 min-lot feasibility >= 50.0%` (`0.01` lot risk `<= $5.0431`)

Only pairs clearing **all seven** criteria may be added to `research/scalping/evidence_registry.json`.
