# Pre-Registered Scalping & Short-Horizon Edge Search — Round 2 (Multi-Account Exness Cost Models)

- **Status:** Pre-registered before any Round 2 evaluation run
- **Date (UTC):** 2026-12-31
- **Branch:** `research/scalping-edge-r2-prereg`
- **Reference Account:** Exness Pro Demo (account `436921728`), current balance **$504.31**, risk per trade **1.0%** (`≈ $5.0431`), minimum lot **0.01**, lot step **0.01**, mandatory minimum net reward-to-risk **1:2.5**.
- **Governance:** Every trial is counted honestly. `NO TRADE` is a valid outcome if no strategy × symbol pair clears every pass criterion under any Exness account type. Zero strategy loyalty. No synthetic or invented data.

---

## 1. Round 1 Baseline & Motivation for Round 2

Round 1 (PRs #49, #53, #57; `research/scalping/PREREGISTRATION.md`, `results/RESULTS.md`) evaluated all 5 causal detectors in `src/apex/scalping/scanner.py` (`PulseScanner`) on M15 (9 symbols) and M5 (8 symbols) across 4 anchored OOS folds (2024–2026) under Exness Pro costs:

- **Result:** `0 / 85` strategy × symbol pairs passed (`NO TRADE`).
- **Trials:** `765` study trials; `42,765` cumulative APEX trials.
- **Best DSR:** `0.0783` (study) / `0.0070` (cumulative) against the `0.95` bar (`SCALP_EMA_PULLBACK_M15` on `XAUUSD`, OOS Sharpe `+1.05`, `+0.0567R`, PBO `0.06`, 2,599 trades).
- **Other positive-expectancy Round 1 M15 near-misses:** `SCALP_MEAN_REVERSION_SCALP_M15` on `AUDUSD` (`+0.3463R`, 46 trades), `EURUSD` (`+0.3334R`, 31 trades), `BTCUSD` (`+0.1267R`, 316 trades); `SCALP_BREAKOUT_RETEST_M15` on `XAUUSD` (`+0.0752R`, Sharpe `+1.05`, 1,467 trades).
- **Key question for Round 2:** Does switching to an Exness commission-based account (**Raw Spread** or **Zero**), or deploying economically motivated session/VWAP/macro-impulse/time-of-day filters with wider R:R targets (to reduce cost drag), produce a genuine, statistically robust OOS scalping edge at the current **$504.31** balance?

---

## 2. Official Exness Account Cost Models

All four Exness account types are modeled from official Exness documentation (retrieved 2026-12-31):

- **Official Exness sources:**
  - Standard accounts: `https://www.exness.com/standard-accounts/` (spread from 0.2 pips, $0 commission, market execution)
  - Professional accounts (Pro, Raw Spread, Zero): `https://www.exness.com/pro-accounts/`
  - Raw Spread Help Center: `https://get.exness.help/hc/en-us/articles/17537767270556-Raw-Spread-account` (spread from 0.0 pips, commission up to $3.50/lot per side)
  - Zero Help Center: `https://get.exness.help/hc/en-us/articles/17537782878236-Zero-account` (0.0 pips on top-30 instruments ≥90% of day, commission from $0.05/lot per side; XAUUSD may carry non-zero spread)
  - Commission policy: `https://get.exness.help/hc/en-us/articles/360012007919-Are-trading-accounts-charged-a-commission-fee` (charged per lot per side, both directions on open)
  - Forex contract specs: `https://get.exness.help/hc/en-us/articles/17854278192284-Forex` (Raw Spread from $3.50/lot/side; Zero from $0.05/lot/side)
  - Commodities contract specs: `https://get.exness.help/hc/en-us/articles/17854173039388-Commodities` (XAUUSD: Raw Spread $3.50/lot/side = $7.00 RT; Zero $5.50/lot/side = $11.00 RT)
  - Cryptocurrencies contract specs: `https://get.exness.help/hc/en-us/articles/17854191888540-Cryptocurrencies` (BTCUSD: Raw Spread $2.00/lot/side = $4.00 RT; Zero $4.375/lot/side = $8.75 RT)

### 2.1 Per-Symbol Spread & Commission Schedule (Round-Turn)

Where bar-by-bar Exness Pro `spread_points` exist (`EURUSD`, `GBPUSD`, `USDCHF`, `USDJPY`), dynamic session/news widening is preserved across account types:
- **Pro (baseline, recorded):** exact bar-level Exness Pro `spread_points` (or Gate 3 spreads floored at Exness Pro medians for `AUDUSD`, `NZDUSD`, `USDCAD`; recorded Exness H4/H1 medians for `XAUUSD` and `BTCUSD`).
- **Standard (derived from Pro bar spreads / stated typical):** Pro bar spread scaled by `typical_std / median_pro` (preserves dynamic widening; clearly labelled as stated-typical scaling).
- **Raw Spread (stated typical + dynamic widening + official commission):** `max(typical_raw_pts, bar_spread_pro(t) - (median_pro - typical_raw_pts))` plus round-turn commission.
- **Zero (stated typical + spike pass-through + commission):** `typical_zero_pts` during normal hours plus excess spike `max(0, bar_spread_pro(t) - 2.0 * median_pro)` during rollover/news shocks, plus round-turn commission.

| Symbol | Pro Spread (Recorded Med, pts) | Pro Comm (RT) | Standard Typical Spread (pts, labelled) | Std Comm (RT) | Raw Spread Typical (pts, labelled) | Raw Comm (RT, Official) | Zero Typical Spread (pts, labelled) | Zero Comm (RT, Source) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `EURUSD` | 6.0 (0.60 pip) | $0.00 | 8.0 (0.80 pip) | $0.00 | 1.0 (0.10 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $5.00 (typical $2.50/side) |
| `GBPUSD` | 7.0 (0.70 pip) | $0.00 | 10.0 (1.00 pip) | $0.00 | 1.0 (0.10 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $6.25 (typical $3.125/side) |
| `USDCHF` | 8.0 (0.80 pip) | $0.00 | 12.0 (1.20 pip) | $0.00 | 2.0 (0.20 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $7.00 (typical $3.50/side) |
| `USDJPY` | 6.0 (0.60 pip) | $0.00 | 11.0 (1.10 pip) | $0.00 | 1.0 (0.10 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $5.00 (typical $2.50/side) |
| `AUDUSD` | 7.0 (0.70 pip) | $0.00 | 12.0 (1.20 pip) | $0.00 | 2.0 (0.20 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $7.00 (typical $3.50/side) |
| `NZDUSD` | 9.0 (0.90 pip) | $0.00 | 15.0 (1.50 pip) | $0.00 | 3.0 (0.30 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $8.00 (typical $4.00/side) |
| `USDCAD` | 8.0 (0.80 pip) | $0.00 | 12.0 (1.20 pip) | $0.00 | 2.0 (0.20 pip) | $7.00 (official $3.50/side) | 0.0 (0.00 pip) | $7.00 (typical $3.50/side) |
| `XAUUSD` | 125.0 ($0.125/oz) | $0.00 | 200.0 ($0.200/oz) | $0.00 | 50.0 ($0.050/oz) | $7.00 (official $3.50/side) | 20.0 ($0.020/oz) | $11.00 (official $5.50/side) |
| `BTCUSD` | 1260.0 ($12.60/BTC) | $0.00 | 1800.0 ($18.00/BTC) | $0.00 | 200.0 ($2.00/BTC) | $4.00 (official $2.00/side) | 20.0 ($0.20/BTC) | $8.75 (official $4.375/side) |

- **Slippage:** `2.0 points` per side (`4.0 points` round-turn) across all four account types, maintaining exact parity with Round 1 and `src/apex/scalping/costs.py`.

---

## 3. Part A — Re-Evaluation of Round-1 M15 Detectors Across All 4 Account Types

All 5 causal Round-1 detectors from `PulseScanner` (`SCALP_EMA_PULLBACK_M15`, `SCALP_MOMENTUM_SCALP_M15`, `SCALP_BREAKOUT_RETEST_M15`, `SCALP_LIQUIDITY_SWEEP_M15`, `SCALP_MEAN_REVERSION_SCALP_M15`) are re-evaluated on the full 9-symbol M15 universe (45 pairs, identical 9-config exit grid: `stop_atr in {1.0, 1.2, 1.5} x target_rr in {2.6, 2.8, 3.2}`) under `standard`, `pro`, `raw_spread`, and `zero`. M5 is excluded from Round 2 because Round 1 showed uniformly negative expectancy across all 40 M5 pairs (`-0.058R` to `-0.205R`) with severe noise and cost drag.

---

## 4. Part B — New Economically Motivated Causal Detectors (Pre-Registered)

### Data Availability Note (Zero Invented Data)
- **Historical economic calendar:** The live calendar service (PR #48, `/workspace/apex-calendar/snapshot.json`) stores forward-looking weekly snapshots from ForexFactory; no 2022–2026 historical event archive exists locally. Therefore, post-news drift is tested via a **100% causal scheduled-window volatility impulse proxy** at `12:30 UTC` and `13:30 UTC` (US DST / standard macro release times for NFP, CPI, PPI, Retail Sales, Jobless Claims, GDP).
- **Equity indices:** No M15 parquet history for `US30`/`US500`/`USTEC`/`DE30` exists in `/workspace/apex-research`. Opening-range and VWAP reversion are therefore tested on `XAUUSD`, liquid FX majors, and `BTCUSD`.

### 4.1 Six New Causal M15 Detectors

1. **`SCALP_SESSION_ORB_M15` — London / NY Session-Open Range Breakout with Volatility Filter**
   - *Economic thesis:* Institutional order flow clusters around London open (`07:00–08:00 UTC`) and NY open (`13:00–14:00 UTC`). A clean close beyond the 1-hour opening range (first 4 M15 bars of the session) during the following 3 hours (`08:00–11:00` or `14:00–17:00 UTC`), filtered to compressed opening ranges (`0.4 <= OR_width / ATR(14) <= 2.2`) with directional bar body (`|close - open| >= 0.5 * bar_range`), captures institutional breakout flow without chasing exhausted moves. At most one breakout signal per session per day.
   - *Universe (7):* `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `AUDUSD`, `USDCAD`, `XAUUSD`.

2. **`SCALP_VWAP_REVERSION_M15` — Daily-Anchored Intraday VWAP Mean-Reversion**
   - *Economic thesis:* Intraday institutional execution benchmarks anchor around session VWAP (reset daily at `00:00 UTC`, volume-weighted typical price using `tick_volume`). When price stretches `>= 2.0 * ATR(14)` from daily VWAP during liquid hours (`07:00–20:00 UTC`) while medium-term trend separation is bounded (`|EMA(20) - EMA(50)| <= 1.5 * ATR(14)`, avoiding runaway trend days), a rejection bar closing back toward VWAP captures mean-reversion toward fair value.
   - *Universe (6):* `XAUUSD`, `EURUSD`, `GBPUSD`, `AUDUSD`, `USDJPY`, `BTCUSD`.

3. **`SCALP_MACRO_IMPULSE_DRIFT_M15` — Scheduled US Macro-Window (12:30 / 13:30 UTC) Post-Impulse Drift**
   - *Economic thesis:* Major US macro surprises trigger an abnormal 15-minute directional impulse at `12:30 UTC` (US DST) or `13:30 UTC` (US standard time). When the release bar has `bar_range >= 2.0 * ATR(14)` and directional body `|close - open| >= 0.6 * bar_range`, institutional repricing can generate post-announcement drift in the impulse direction over subsequent hours.
   - *Universe (6):* `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `USDCAD`, `XAUUSD`.

4. **`SCALP_TOD_EMA_PULLBACK_M15` — London/NY Core-Hours (`07:00–17:00 UTC`) Filtered EMA Pullback**
   - *Economic thesis:* Round 1's highest-Sharpe detector (`SCALP_EMA_PULLBACK_M15` on `XAUUSD`: Sharpe `+1.05`, PBO `0.06`) traded 24h including low-liquidity Asian/late-NY chop. Restricting entry strictly to `07:00–17:00 UTC` with wider targets reduces spread/whipsaw drag.
   - *Universe (5):* `XAUUSD`, `EURUSD`, `GBPUSD`, `USDJPY`, `BTCUSD`.

5. **`SCALP_TOD_BREAKOUT_RETEST_M15` — London/NY Core-Hours (`07:00–17:00 UTC`) Filtered Breakout-Retest**
   - *Economic thesis:* Same core-liquidity time-of-day filter applied to Round 1's second-best Sharpe near-miss (`SCALP_BREAKOUT_RETEST_M15` on `XAUUSD`: Sharpe `+1.05`, `+0.075R`).
   - *Universe (5):* `XAUUSD`, `EURUSD`, `GBPUSD`, `USDJPY`, `BTCUSD`.

6. **`SCALP_TOD_MEAN_REVERSION_M15` — Non-Breakout Hours (`00:00–07:00` & `16:00–21:00 UTC`) Filtered Mean-Reversion**
   - *Economic thesis:* Mean-reversion suffers most during London/NY open trend shocks. Restricting Round 1's highest-expectancy near-miss (`SCALP_MEAN_REVERSION_SCALP_M15` on `AUDUSD` `+0.346R`, `EURUSD` `+0.333R`, `BTCUSD` `+0.127R`) to calmer range-bound hours avoids open-session steamrolling.
   - *Universe (6):* `AUDUSD`, `EURUSD`, `GBPUSD`, `USDCHF`, `BTCUSD`, `XAUUSD`.

### 4.2 Modest Wider-Target Exit Grid (Part B)
To reduce cost-to-reward drag while strictly obeying the charter minimum `1:2.5` net R:R:
- `stop_atr_multiple`: `[1.2, 1.6]` (2 values)
- `target_rr_multiple`: `[2.8, 3.5, 4.5]` (3 values)
- Configurations per `(strategy, symbol)`: `2 × 3 = 6`

---

## 5. Honest Trial Count Ledger

- **Part B new alpha trials (`N_study_r2`):** `(7 + 6 + 6 + 5 + 5 + 6) = 35` pairs × `6` configs = **`210`** new trials.
- **Part A cost-model re-evaluations:** `45` Round-1 M15 pairs × `9` configs = `405` configs (already counted in Round 1's `765`; re-scored across `standard`, `pro`, `raw_spread`, `zero`).
- **Prior cumulative APEX trials (through Round 1):** **`42,765`** (`42,000` Gate 3 + `765` Round 1).
- **Round 2 cumulative APEX trial count (`N_cumulative`):** `42,765 + 210 =` **`42,975`**.

Both `DSR(N_study_r2 = 210)` (or `N_study_r1 = 765` for Part A) and `DSR(N_cumulative = 42,975)` are reported for every pair and account type. Registry admission requires clearing `DSR >= 0.95` under `N_cumulative = 42,975`.

---

## 6. Walk-Forward Protocol & Mandatory Pass Criteria

- **Walk-forward folds:** Identical to Round 1 — 4 anchored expanding-window OOS folds covering `2024-01-01` through end of series (`2026-12-24` or `2026-11-13`) with a strict 24-hour embargo (`96` M15 bars) between each IS window and OOS fold.
- **Execution parity:** Next-bar open fill, worst-case intrabar SL-before-TP tie-break, rollover blackout `21:55–22:15 UTC`, max hold 24h (`96` M15 bars), cost gate `net_rr >= 2.5` and `cost_to_reward_ratio <= 0.35`.

### Mandatory Pass Criteria (All Required Simultaneously)

| Criterion | Threshold |
|---|---|
| OOS Trade Count | `>= 30` across 4 OOS folds |
| OOS Net Expectancy (R) | `> 0.0` after spread + commission + slippage |
| OOS Net Expectancy ($) | `> 0.0` at $504.31 sizing (1% = $5.0431) |
| OOS Profit Factor | `> 1.0` |
| Deflated Sharpe Ratio (DSR) | `>= 0.95` at `N_cumulative = 42,975` |
| Probability of Backtest Overfitting (PBO) | `< 0.50` (CSCV `S = 8` blocks, `70` splits) |
| Min-Lot Feasibility at $504.31 (0.01 lot) | `>= 50.0%` of OOS setups with `min_lot_risk_usd <= $5.0431` |

Only pairs clearing **all seven** criteria under at least one Exness account type may be written to `research/scalping/evidence_registry.json` (explicitly tagged with the qualifying account type). If zero pairs pass, `evidence_registry.json` remains empty (`0` approved pairs) and the verdict is **NO TRADE**.
