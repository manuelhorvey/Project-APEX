# Project APEX — Gate 3B Instrument Discovery Report: FX Crosses

**Task ID:** `APEX-G3B-FXX`  
**Folder:** `research/gate3b/fx-crosses/`  
**Date:** 2026-12-25 (UTC)  
**Scope:** 8 Exness-offered FX crosses (`EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY`) × 2 broker profiles (`exness-standard`, `exness-standard-cent`) × Swing (`D1, H4`) & Intraday (`H1`; `M15` deprioritized after universal H1 spread collapse — see Section 6).  
**Total Trials Logged:** **1,360** (`trials_ledger.jsonl`; annualized Sharpe variance `0.4198`).  
**Causality & FX Conversion Verification:** All 11 strategy variants passed `apexbt.verify_no_lookahead()`; **0 `MISSING_FX_RATE` skips** across all 1,360 runs via causal conversion-pair loading (`GBPUSD, USDJPY, USDCAD, USDCHF`; see `HARNESS_ISSUES.md`).

---

## 1. Executive Summary & Top 3 Findings

1. **Intraday FX Crosses Are Unviable Under Cross Spreads (16/16 Collapse at 2.0x–2.5x):** Without tick-spread sidecars, crosses carry 1.2–2.5 pip base spreads (Gate 2 E-table) plus 15% slippage per side. On `H1`, **all 16 instrument × profile cells turn deeply negative at 2.0x (`-0.48` to `-2.00` Sharpe) and 2.5x (`-0.60` to `-2.57` Sharpe)**, and every nominated H1 config lost money in the 2025–2026 holdout (`-0.03` to `-2.41`). Reopened London/NY session breakouts (`SESSION_BO`) did not overcome cross spread drag. Consequently, intraday FX crosses receive **NO TRADE** across the board (and `M15`, where stops are ~4× tighter and turnover ~4× higher, was deprioritized).
2. **Only Two Swing Cells Reach `ADMIT-CANDIDATE` (Both Pending Audit; Both Fail Full-Ledger DSR):**
   - **`GBPJPY` — Exness Standard Cent, Swing (`H4 CARRY_n20_channel_exit`, Gate 3 family, `partially_contaminated` holdout):** OOS Sharpe **`+0.50`** (`+68.2%` return, 255 trades, MaxDD `16.5%`, r5d `6.4%`, r20d `6.7%`, 0 skips), resilient through **2.5x spread stress (`+0.39`)**, positive in all 4 causal regimes, and marginally positive in holdout (`+0.10` at 1.0x, `+0.01` at 2.0x, `-0.03` at 2.5x).
   - **`NZDJPY` — Exness Standard, Swing (`H4 SQZ_p60_fixed_2p5r`, `REOPENED`, `clean` holdout):** OOS Sharpe **`+0.47`** (`+30.9%`, 243 trades, MaxDD `11.6%`, r5d `2.6%`, r20d `3.8%`, 57 min-lot skips), survives 2.0x (`+0.20`) and 2.5x (`+0.08`), and delivered **`+0.72` Sharpe on the clean 2025–2026 holdout** (`+7.0%`, MaxDD `5.1%`, positive even at 2.5x: `+0.15`).
   - **Critical Statistical Caveat:** Across `N = 1,360` trials (annualized SR variance `0.42`), Bailey & López de Prado's **Deflated Sharpe Ratio (DSR) is `0.000` for every single cell** (expected null max Sharpe exceeds `1.9`). Neither candidate is statistically significant after full multiple-testing adjustment; both require independent audit and paper/shadow validation before any capital allocation.
3. **JPY Crosses Dominate Swing; `AUDCAD` and `GBPCHF` Are Clear `NO TRADE`:** Every meaningful Swing edge (`GBPJPY, NZDJPY, EURJPY, AUDJPY`) occurs on JPY crosses where multi-week directional trends and carry differentials overcome 1.8–2.5 pip spreads. Non-JPY crosses `AUDCAD` and `GBPCHF` fail on both profiles and both horizons. `EURJPY` Cent D1 (`T01_lb120_fixed_2p5r`) is the most consistent `WATCHLIST` candidate (OOS `+0.32`, 2.5x `+0.28`, Holdout `+0.22` at 1.0x and `+0.20` at 2.5x).

---

## 2. Per-Instrument Suitability Matrix (All 8 Crosses × 2 Profiles × 2 Horizons)

*Legend: `REOPENED` = reopened Gate 2 hypothesis (`clean` holdout); Gate 3 families have `partially_contaminated` holdout. Costs stressed at `1.0x / 1.5x / 2.0x / 2.5x` E-table spreads. Rolling 5-day (`r5d`) and 20-day (`r20d`) drawdowns reported alongside MaxDD. Full-ledger `DSR = 0.000` for all rows at `N = 1,360`.*

| Instrument | Profile | Horizon | Best TF & Strategy | Origin / HO Status | OOS SR (1.0x) | OOS Ret | MaxDD (r5d / r20d) | OOS Trades | Stress SR (1.5x / 2.0x / 2.5x) | Holdout SR (1.0x / 2.0x / 2.5x) | Verdict |
|---|---|---|---|---|---:|---:|---|---:|---|---|---|
| **EURGBP** | Cent | Swing | `D1 R09_w40_fixed_2p5r` | Gate 3 (part. contam.) | `+0.29` | `+11.5%` | `9.5%` (1.9% / 2.6%) | 47 | `+0.29 / +0.28 / +0.27` | `-0.06 / -0.08 / -0.10` | **WATCHLIST** |
| **EURGBP** | Cent | Intraday | `H1 ROC_20_100_fixed_2p5r` | REOPENED (clean) | `-0.33` | — | — | 264 | `-0.59 / -0.67 / -0.89` | Not nominated | **NO TRADE** |
| **EURGBP** | Std | Swing | `H4 BB_w20_channel_exit` | Gate 3 (part. contam.) | `+0.02` | — | — | 397 | `-0.20 / -0.39 / -0.51` | `-1.46 / — / —` | **NO TRADE** |
| **EURGBP** | Std | Intraday | `H1 ROC_20_100_fixed_2p5r` | REOPENED (clean) | `-0.47` | — | — | 256 | `-0.65 / -0.81 / -0.90` | Not nominated | **NO TRADE** |
| **GBPJPY** | Cent | Swing | `H4 CARRY_n20_channel_exit` | Gate 3 (part. contam.) | **`+0.50`** | **`+68.2%`** | `16.5%` (6.4% / 6.7%) | 255 | **`+0.45 / +0.42 / +0.39`** | `+0.10 / +0.01 / -0.03` | **ADMIT-CANDIDATE*** |
| **GBPJPY** | Cent | Intraday | `H1 T01_lb120_atr_trail` | Gate 3 (part. contam.) | `+0.18` | — | — | 2159 | `-0.22 / -0.67 / -1.13` | `-2.41 / — / —` | **WATCHLIST** (fail 2x) |
| **GBPJPY** | Std | Swing | `H4 MA_20_60_fixed_2p5r` | REOPENED (clean) | `+0.32` | — | — | 32 | `-0.18 / -0.62 / -0.57` | `+0.55 / — / —` | **WATCHLIST** (fail 2x) |
| **GBPJPY** | Std | Intraday | `H1 T02_blend_atr_trail` | Gate 3 (part. contam.) | `+0.04` | — | — | 1382 | `-0.40 / -0.85 / -1.15` | `-2.36 / — / —` | **NO TRADE** |
| **EURJPY** | Cent | Swing | `D1 T01_lb120_fixed_2p5r` | Gate 3 (part. contam.) | `+0.32` | `+20.6%` | `10.3%` (2.3% / 3.5%) | 148 | **`+0.32 / +0.31 / +0.28`** | **`+0.22 / +0.21 / +0.20`** | **WATCHLIST** |
| **EURJPY** | Cent | Intraday | `H1 MA_20_60_fixed_2p5r` | REOPENED (clean) | `+0.06` | — | — | 812 | `-0.29 / -0.67 / -1.11` | `-0.05 / — / —` | **NO TRADE** |
| **EURJPY** | Std | Swing | `H4 SQZ_p60_atr_trail` | REOPENED (clean) | `+0.21` | — | — | 288 | `+0.15 / +0.09 / +0.07` | `-0.93 / — / —` | **WATCHLIST** |
| **EURJPY** | Std | Intraday | `H1 MA_20_60_fixed_2p5r` | REOPENED (clean) | `+0.17` | — | — | 762 | `-0.31 / -0.78 / -0.99` | `-0.03 / — / —` | **WATCHLIST** (fail 2x) |
| **AUDJPY** | Cent | Swing | `D1 T09_n20_fixed_2p5r` | Gate 3 (part. contam.) | `+0.49` | `+20.4%` | `8.1%` (2.2% / 3.4%) | 60 | `+0.48 / +0.47 / +0.46` | `-1.11 / -1.14 / -1.15` | **WATCHLIST** (HO fail) |
| **AUDJPY** | Cent | Intraday | `H1 T09_n40_channel` | Gate 3 (part. contam.) | `+0.14` | — | — | 728 | `-0.25 / -0.51 / -0.87` | `-0.75 / — / —` | **NO TRADE** |
| **AUDJPY** | Std | Swing | `H4 MA_10_30_atr_trail` | REOPENED (clean) | `+0.38` | `+44.1%` | `15.5%` (4.2% / 5.2%) | 466 | `+0.37 / +0.28 / +0.27` | `-0.50 / -0.59 / -0.65` | **WATCHLIST** (HO fail) |
| **AUDJPY** | Std | Intraday | `H1 T09_n40_channel` | Gate 3 (part. contam.) | `+0.11` | — | — | 728 | `-0.21 / -0.48 / -0.60` | `-0.73 / — / —` | **NO TRADE** |
| **AUDCAD** | Cent | Swing | `D1 R09_w40_time_stop` | Gate 3 (part. contam.) | `+0.04` | `+1.1%` | `6.0%` (1.5% / 2.6%) | 107 | `+0.01 / -0.02 / -0.05` | `-0.58 / -0.65 / -0.69` | **NO TRADE** |
| **AUDCAD** | Cent | Intraday | `H1 R09_w40_fixed_2p5r` | Gate 3 (part. contam.) | `-0.82` | — | — | 678 | `-1.31 / -1.79 / -2.42` | Not nominated | **NO TRADE** |
| **AUDCAD** | Std | Swing | `H4 MA_10_30_fixed_2p5r` | REOPENED (clean) | `-0.06` | — | — | 572 | `-0.27 / -0.46 / -0.53` | Not nominated | **NO TRADE** |
| **AUDCAD** | Std | Intraday | `H1 T02_blend_atr_trail` | Gate 3 (part. contam.) | `-0.63` | — | — | 265 | `-1.10 / -1.55 / -1.90` | Not nominated | **NO TRADE** |
| **GBPCHF** | Cent | Swing | `H4 T09_n20_fixed_2p5r` | Gate 3 (part. contam.) | `+0.09` | `+5.6%` | `24.2%` (3.4% / 6.4%) | 385 | `-0.01 / -0.09 / -0.17` | `-1.21 / -1.38 / -1.67` | **NO TRADE** |
| **GBPCHF** | Cent | Intraday | `H1 T09_n55_channel` | Gate 3 (part. contam.) | `-0.84` | — | — | 534 | `-1.12 / -1.43 / -1.82` | Not nominated | **NO TRADE** |
| **GBPCHF** | Std | Swing | `H4 T09_n20_fixed_2p5r` | Gate 3 (part. contam.) | `+0.14` | — | — | 77 | `-0.02 / -0.17 / -0.03` | `-0.91 / — / —` | **NO TRADE** |
| **GBPCHF** | Std | Intraday | `H1 T09_n20_channel` | Gate 3 (part. contam.) | `-0.33` | — | — | 257 | `-0.68 / -0.96 / -1.18` | Not nominated | **NO TRADE** |
| **CHFJPY** | Cent | Swing | `D1 T01_lb252_atr_trail` | Gate 3 (part. contam.) | `+0.23` | `+19.5%` | `27.3%` (2.8% / 6.7%) | 109 | `+0.22 / +0.11 / +0.10` | `-0.35 / -0.48 / -0.50` | **WATCHLIST** |
| **CHFJPY** | Cent | Intraday | `H1 ROC_20_100_fixed_2p5r` | REOPENED (clean) | `-0.47` | — | — | 328 | `-0.72 / -1.25 / -1.45` | Not nominated | **NO TRADE** |
| **CHFJPY** | Std | Swing | `H4 T09_n20_fixed_2p5r` | Gate 3 (part. contam.) | `+0.16` | — | — | 290 | `+0.11 / +0.06 / +0.01` | `-0.04 / — / —` | **WATCHLIST** |
| **CHFJPY** | Std | Intraday | `H1 ROC_20_100_fixed_2p5r` | REOPENED (clean) | `-0.38` | — | — | 303 | `-0.85 / -1.29 / -1.42` | Not nominated | **NO TRADE** |
| **NZDJPY** | Cent | Swing | `D1 T09_n20_fixed_2p5r` | Gate 3 (part. contam.) | `+0.39` | `+17.8%` | `7.8%` (2.9% / 2.9%) | 71 | `+0.38 / +0.37 / +0.37` | `-0.56 / -0.57 / -0.59` | **WATCHLIST** (HO fail) |
| **NZDJPY** | Cent | Intraday | `H1 SESS_london_open_2p5r` | REOPENED (clean) | `-0.61` | — | — | 1216 | `-1.35 / -2.00 / -2.57` | Not nominated | **NO TRADE** |
| **NZDJPY** | Std | Swing | `H4 SQZ_p60_fixed_2p5r` | **REOPENED (clean)** | **`+0.47`** | **`+30.9%`** | `11.6%` (2.6% / 3.8%) | 243 | **`+0.26 / +0.20 / +0.08`** | **`+0.72 / +0.22 / +0.15`** | **ADMIT-CANDIDATE*** |
| **NZDJPY** | Std | Intraday | `H1 T09_n40_channel` | Gate 3 (part. contam.) | `-0.31` | — | — | 674 | `-0.56 / -0.81 / -0.79` | Not nominated | **NO TRADE** |

**Note:** Both `ADMIT-CANDIDATE` entries are conditional pending independent audit because full-ledger `DSR = 0.000` at `N = 1,360`.

---

## 3. Per-Instrument Diagnostics, Regime Notes & Disable Conditions

### 1. `GBPJPY` — **ADMIT-CANDIDATE (Cent H4 Swing, Conditional)** / **NO TRADE (Intraday)**
- **Best Config:** `H4 CARRY_n20_channel_exit` on Exness Standard Cent (lagged 1-month `CARRY_3M_DIFF` direction tilt on 20-bar Donchian breakout with 10-bar channel exit).
- **Performance:** OOS (2013–2024) SR `+0.50`, `+68.2%` (`+4.2%` CAGR), MaxDD `16.5%`, r5d `6.4%`, r20d `6.7%`, 255 trades, WR `31.8%`, PF `1.29`, **0 skips**. Beats T03 (`-0.60`), T01 (`-0.43`), B&H (`0.00`). Family WF IS-selected OOS matches (`+0.50`).
- **Cost & Holdout:** OOS holds at `2.0x (+0.42)` and `2.5x (+0.39)`. Holdout (2025–2026, `partially_contaminated`): `+0.10` at 1.0x (`+0.9%`, MaxDD `9.2%`, 45 trades), `+0.01` at 2.0x, `-0.03` at 2.5x.
- **Regime Profile:** Positive in all 4 quadrants — strongest in `trend_high_vol` (`SR +0.97`, 28% of bars) and `trend_low_vol` (`+0.34`, 20%); weaker in `range_high_vol` (`+0.15`, 19%).
- **Disable Conditions:** Disable if rolling 20-day DD exceeds `8.0%`, if UK–Japan 3M rate differential compresses inside `±0.25%`, or if live Exness GBPJPY spread averages `> 5.0 pips` (`> 2.0x` E-table).

### 2. `NZDJPY` — **ADMIT-CANDIDATE (Standard H4 Swing, Conditional)** / **NO TRADE (Intraday)**
- **Best Config:** `H4 SQZ_p60_fixed_2p5r` (**REOPENED**, `clean` holdout) on Exness Standard (causal 60-bar ATR/close <= 25th percentile squeeze + 10-bar breakout, `1.5×ATR` stop + `2.5R` target).
- **Performance:** OOS SR `+0.47`, `+30.9%` (`+2.1%` CAGR), MaxDD `11.6%`, r5d `2.6%`, r20d `3.8%`, 243 trades, WR `35.0%`, PF `1.26`. Beats T03 (`+0.19`), T01 (`-0.08`), B&H (`0.00`). Both `VOL_SQUEEZE` configs positive OOS (`atr_trail: +0.23`, `fixed_2p5r: +0.47`).
- **Sizing Note:** 57 signals skipped on Standard (`MIN_LOT_EXCEEDS_BUDGET`) during high-volatility spikes — acting as an implicit volatility cap.
- **Cost & Clean Holdout:** OOS survives `2.0x (+0.20)` and `2.5x (+0.08)`. **Clean Holdout (2025–2026):** SR **`+0.72`** (`+7.0%`, MaxDD `5.1%`, r5d `1.8%`, r20d `2.4%`, 44 trades) and remains positive through **`2.5x (+0.15)`**.
- **Regime Profile:** Thrives in `trend_low_vol` (`SR +1.01`, 19%) and `trend_high_vol` (`+0.69`, 23%); flat in `range_high_vol` (`+0.02`, 22%).
- **Disable Conditions:** Disable if rolling 20-day DD exceeds `6.0%`, if live NZDJPY spread exceeds `4.5 pips` (`> 2.0x`), or if Standard min-lot skips exceed 40% of signals.

### 3. `EURJPY` — **WATCHLIST (Cent D1 Swing)** / **NO TRADE (Intraday)**
- **Best Config:** `D1 T01_lb120_fixed_2p5r` on Exness Cent — OOS SR `+0.32` (`+20.6%`, MaxDD `10.3%`, r20d `3.5%`, 148 trades, PF `1.19`), ultra-stable to 2.5x spreads (`+0.28`), AND **positive on Holdout across all 4 cost stress levels (`+0.22` at 1.0x → `+0.20` at 2.5x, 20 trades)**.
- **Why Watchlist:** OOS Sharpe (`0.32`) sits just below the `0.35` admission bar, and `atr_trail` neighbors were negative (`-0.53 / -0.18`), showing dependence on the `2.5R` fixed target.
- **Disable Conditions:** Disable if rolling 20-day DD exceeds `6.0%` or 12-month live Sharpe falls below `0.0`.

### 4. `AUDJPY` — **WATCHLIST (Holdout Collapse)** / **NO TRADE (Intraday)**
- **Data Note:** Documented 2012 data gap (~238 D1 bars) falls strictly inside the initial IS fold (`2009–2013`) and does not affect 2013–2024 OOS or 2025–2026 Holdout.
- **Findings:** Strong OOS on Cent D1 (`T09_n20_fixed_2p5r`, SR `+0.49`, 2.5x `+0.46`) and Standard H4 (`MA_10_30_atr_trail`, REOPENED, SR `+0.38`, 2.5x `+0.27`, all 4 MA neighbors positive). **However, both collapsed in 2025–2026 Holdout (`-1.11` and `-0.50`)**, disqualifying admission.

### 5. `EURGBP` — **WATCHLIST (Cent D1 Mean-Reversion)** / **NO TRADE (Standard & Intraday)**
- **Findings:** On Cent D1, `R09_w40_fixed_2p5r` delivered OOS SR `+0.29` (47 trades, MaxDD `9.5%`, r20d `2.6%`, 2.5x `+0.27`), with all 4 `R09` neighbors positive (`+0.11` to `+0.29`). Holdout was slightly negative (`-0.06`, only 6 trades) and Standard D1 skipped nearly all trades due to min-lot risk limits.

### 6. `CHFJPY` — **WATCHLIST (Weak Edge, High DD)** / **NO TRADE (Intraday)**
- **Findings:** Cent D1 `T01_lb252_atr_trail` achieved OOS SR `+0.23` (109 trades) but suffered `27.3%` MaxDD (`6.7%` r20d DD), barely beat T03 (`+0.20`), degraded at 2.0x–2.5x (`+0.11 / +0.10`), and lost in Holdout (`-0.35`).

### 7. `AUDCAD` — **NO TRADE (All Profiles & Horizons)**
- **Findings:** Best cell (Cent D1 `R09_w40_time_stop`) achieved OOS SR `+0.04` (`+1.1%` over 12 years), turned negative at 2.0x spreads (`-0.02`), and lost `-0.58` in Holdout. All H1 intraday configs lost heavily (`-0.63` to `-0.82`).

### 8. `GBPCHF` — **NO TRADE (All Profiles & Horizons)**
- **Findings:** Best cell (Cent H4 `T09_n20_fixed_2p5r`) achieved OOS SR `+0.09` with `24.2%` MaxDD, turned negative at 1.5x spreads (`-0.01`), had negative parameter neighbors (`-0.20` to `-0.34`), and collapsed in Holdout (`-1.21`).

---

## 4. Visual Evidence

![OOS Sharpe Heatmap](charts/fxx_oos_sharpe_heatmap.png)
![Cost Stress Decay 1.0x to 2.5x](charts/fxx_cost_stress_decay.png)
![OOS vs Locked Holdout 2025-2026](charts/fxx_oos_vs_holdout.png)

---

## 5. Rolling 5-Day & 20-Day Drawdown Findings
- Across all positive Swing candidates, **rolling 20-day DD (`2.6%`–`6.7%`) consistently exceeded the 2.5% daily DD halt** (e.g., `GBPJPY` Cent H4: `6.4%` r5d / `6.7%` r20d with `0` daily halts; `CHFJPY` Cent D1: `6.7%` r20d and `27.3%` MaxDD). This confirms Gate 3's finding that APEX requires a **weekly/rolling 20-day drawdown circuit breaker (e.g., 5–6%)** in addition to the 2.5% daily halt.

---

## 6. Scope Note on `M15` & Governance Compliance
- Per Director priority guidance (shared 8-core box, prioritize `D1/H4/H1` before `M15`), all 8 crosses were evaluated across `D1, H4, H1` (1,360 trials). Because **16/16 H1 intraday cells collapsed under 2.0x–2.5x cross spread stress (`-0.48` to `-2.57` Sharpe)** and every nominated H1 config lost money in holdout, running `M15` (where ATR stops shrink ~4× while spreads stay 1.2–2.5 pips) would only inflate trial count `N` and spread drag without plausible edge.
