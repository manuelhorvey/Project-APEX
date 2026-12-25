# Project APEX — Gate 3B Instrument Discovery Plan: ENERGY (APEX-G3B-NRG)

**Agent:** APEX-G3B-NRG (Energy Specialist)  
**Folder:** `research/gate3b/energy/`  
**Date:** 2026-12-25 (pre-declared BEFORE running any backtests)  
**Governing Protocols:**
- `research/protocols/ (research workspace, not in repo) multi-agent-orchestration-protocol.md`
- `research/protocols/ (research workspace, not in repo) adaptive-instrument-specific-system-protocol.md`
- `research/gate3b/BRIEF.md`

---

## 1. Instruments, Broker Profiles & Data Gap Handling

| Instrument | Canonical Data | Exness Standard (`$500`, 1% = `$5`) | Exness Standard Cent (`$500`, 1% = `$5`) | Feasibility Pre-Check |
|---|---|---|---|---|
| **BRENT** | HistData `M15/H1/H4/D1` (2010-11-15 → 2026-11-13, complete) | `UKOILm`, contract=1,000, min=0.01 (10 bbl, `$10/$1`) | `UKOILc`, contract=10, min=0.01 (0.1 bbl, `$0.10/$1`) | Cent: 100% feasible all TFs. Standard: D1 blocked (med ATR `$1.89` → `$18.90` risk > `$5`), H4 mostly blocked, H1/M15 feasible. |
| **WTI** | HistData `M15/H1/H4/D1` (2010-11-15 → 2026-11-13, **gap 2023-12-01..2026-06-28**) + Yahoo `CL=F` (`D1` 2000→2026-12, `H4/H1` 2024-08→2026-12) | `USOILm`, contract=1,000, min=0.01 (10 bbl, `$10/$1`) | `USOILc`, contract=10, min=0.01 (0.1 bbl, `$0.10/$1`) | Cent: 100% feasible all TFs. Standard: D1 blocked (med ATR `$1.93`), H4 mostly blocked, H1/M15 feasible. |
| **NATGAS** | Yahoo `NG=F` `D1` only (2000-08-30 → 2026-12-24; continuous front-month futures) | `XNGUSDm`, contract=10,000, min=0.01 (100 MMBtu, `$100/$1`) | **NOT OFFERED** (`offered=false`) | Cent: `NOT_OFFERED` → NO TRADE. Standard: D1 med ATR `$0.171` → `$17.08` risk (> `$5`), p10 ATR `$0.090` → `$8.98` (> `$5`); nearly all signals expected to skip via `MIN_LOT_EXCEEDS_BUDGET`. Verified empirically without loosening rules. |

### WTI Gap Policy (Explicit & Non-Stitched)
1. **Development (IS + Walk-Forward OOS):** Strictly canonical HistData `2010-11-15` → `2023-11-30` (stops cleanly before the 2.5-year gap; zero synthetic/stitched bars).
2. **Primary Holdout (D1, H4, H1):** Yahoo `CL=F` continuous futures (`parquet/yahoo/WTI/WTI_D1.parquet`, `parquet/yahoo_intraday/WTI/WTI_FUT_H4.parquet`, `parquet/yahoo_intraday/WTI/WTI_FUT_H1.parquet`), causally warmed up on `2024-08-04` → `2024-12-31` (no orders emitted) and evaluated strictly on `2025-01-01` → `2026-12-24`. Explicitly flagged as `source_switch: Yahoo CL=F futures (roll jumps possible; not HistData CFD bid)`.
3. **Secondary / Canonical Tail Holdout (D1, H4, H1, and sole holdout for M15):** Canonical HistData post-gap tail `2026-06-29` → `2026-11-13` (~4.5 months), explicitly flagged as `limited_holdout_coverage`.

### Gate 3 Baseline to Verify
Gate 3 Specialist A reported standalone `T02` Cent D1 OOS Sharpe of **+0.510** on WTI (83 trades) and **+0.254** on BRENT (95 trades). We explicitly reproduce and verify standalone T02/T01/T09 per instrument on the fixed harness.

---

## 2. Fixed Owner Risk, Cost & Walk-Forward Settings

- **Account:** `$500.00` initial equity; 1% risk/trade (`$5.00`), round down to `0.01` lot step, skip below min lot, min `1:2.5` R:R whenever take-profit target is attached, max 4 positions (single-instrument runs = max 1), 2% aggregate risk cap, 2.5% daily DD halt (plus reported rolling 5-day and 20-day equity drawdowns).
- **Costs:** Default spreads (`WTI=0.04`, `BRENT=0.04`, `NATGAS=0.005`), slippage `15%` of spread per side, symmetric `1.5%` p.a. financing drag (`SwapRateConfig(mode="rate_diff", broker_markup_annual=0.015)`), triple swap Wednesday, rollover 22:00 UTC. Cost stress tested at `1.0x / 1.5x / 2.0x`.
- **Walk-Forward Windows (Development only; Holdout locked `>= 2025-01-01`):**
  - **D1 (swing):** `2010-11-15` → `2024-12-31` (WTI → `2023-11-30`; NATGAS `2009-01-01` → `2024-12-31`), rolling `is=504, oos=252, step=252, warmup=260` (~10–12 annual OOS folds).
  - **H4 (swing):** `2010-11-15` → `2024-12-31` (WTI → `2023-11-30`), rolling `is=3024, oos=1512, step=1512, warmup=1520` (~10–12 annual OOS folds).
  - **H1 (intraday):** `2016-01-01` → `2024-12-31` (WTI → `2023-11-30`), rolling `is=6048, oos=3024, step=3024, warmup=600` (~10–12 semi-annual OOS folds).
  - **M15 (intraday):** `2019-01-01` → `2024-12-31` (WTI → `2023-11-30`), rolling `is=12096, oos=6048, step=6048, warmup=600` (~8–10 quarterly/4-month OOS folds).

---

## 3. Pre-Declared Strategy Library & Compact Parameter Grids

All trials across all families, exits, instruments, profiles, and timeframes are logged to `trials_energy.jsonl` and included in the full-agent Deflated Sharpe Ratio (DSR) count.

### A. Gate 3 Families (Holdout labeled `partially_contaminated`)
1. **`T01_TSMOM`** (Single-lookback TSMOM):
   - Swing D1: `lookback in [63, 126, 252]`, `rebal=21`, `exit in [signal, fixed_2p5r, atr_trail]` (9 configs)
   - Swing H4: `lookback in [180, 360, 720]`, `rebal=60`, `exit in [signal, atr_trail]` (6 configs)
   - Intraday H1: `lookback in [120, 240, 480]`, `rebal=24`, `exit in [signal, atr_trail]` (6 configs)
2. **`T02_MULTI_HORIZON`** (Equal-weight 3-horizon trend blend):
   - Swing D1: `horizons in [(21,63,252), (10,42,126)]`, `rebal in [5, 21]`, `exit in [signal, atr_trail, fixed_2p5r]` (12 configs)
   - Swing H4: `horizons in [(126,378,1512), (60,180,720)]`, `rebal=30`, `exit in [signal, atr_trail]` (4 configs)
   - Intraday H1: `horizons in [(24,72,240), (48,144,480)]`, `rebal=12`, `exit in [signal, atr_trail]` (4 configs)
3. **`T09_DONCHIAN`** (Donchian breakout ensemble & single-channel):
   - Swing D1: `channels in [(20,40,60,80), (10,20,40,60), (20,), (55,)]`, `exit in [channel_exit, atr_trail, fixed_2p5r]` (12 configs)
   - Swing H4: `channels in [(20,40,60,80), (20,), (55,)]`, `exit in [channel_exit, atr_trail, fixed_2p5r]` (9 configs)
   - Intraday H1: `channels in [(20,40,60,80), (24,), (72,)]`, `exit in [channel_exit, atr_trail, fixed_2p5r]` (9 configs)
   - Intraday M15: `channels in [(20,40,60,80), (32,)]`, `exit in [channel_exit, atr_trail, fixed_2p5r]` (6 configs)
4. **`R09_ZSCORE_REV`** (Z-score mean reversion):
   - D1/H4/H1/M15: `lookback in [20, 40]`, `entry_z in [1.5, 2.0]`, `exit in [fixed_2p5r, time_stop]` (8 configs per TF)
5. **`BOLLINGER_REV`** (Bollinger reversion):
   - D1/H4/H1/M15: `lookback=20`, `std_mult in [2.0, 2.5]`, `exit in [fixed_2p5r, time_stop]` (4 configs per TF)

### B. REOPENED Hypotheses (Flag `REOPENED=true`; Holdout labeled `clean`)
6. **`REOPENED_SESSION_BO`** (Opening-range / session breakout — Intraday H1 & M15 only):
   - `session in [asian_to_london, london_open, ny_open]`, `exit in [fixed_2p5r, atr_trail, time_stop]` (9 configs per TF)
7. **`REOPENED_VOL_SQUEEZE`** (NR7 / ATR-compression volatility squeeze breakout — D1, H4, H1, M15):
   - `squeeze_mode in [nr7, atr_ratio]`, `exit in [fixed_2p5r, atr_trail, time_stop]` (6 configs per TF)
8. **`REOPENED_MA_CROSS`** (EMA fast/slow crossover — D1, H4, H1):
   - `pair in [(10,30), (20,50), (50,200)]`, `exit in [signal, atr_trail, fixed_2p5r]` (9 configs per TF)
9. **`REOPENED_ROC_TREND`** (ROC momentum with SMA trend filter — D1, H4, H1):
   - `roc_lb in [10, 20]`, `trend_ma in [50, 100]`, `exit in [atr_trail, fixed_2p5r, time_stop]` (12 configs per TF; 6 on H1)
10. **`REOPENED_EIA_INVENTORY`** (EIA Wednesday Inventory-Day & Weekly Seasonality — WTI & BRENT):
    - **D1:** `mode in [wed_momentum, thu_followthrough, wed_fade]`, `exit in [time_stop, fixed_2p5r]` (6 configs)
    - **H1 / M15:** Wednesday 14:30–16:00 UTC EIA release breakout/drift vs fade (`mode in [post_eia_breakout, post_eia_fade]`, `exit in [time_stop, fixed_2p5r, atr_trail]`, 6 configs per TF)
11. **`REOPENED_NATGAS_SEASONALITY`** (Natural-Gas / Energy Calendar Seasonality — D1):
    - **NATGAS D1:** `mode in [winter_build_long, full_seasonal_long_short, seasonal_trend_gated]`, `exit in [signal, atr_trail, fixed_2p5r]` (9 configs)
    - **WTI / BRENT D1:** Driving-season (Feb–Jun long) / autumn weakness (Sep–Nov short) raw vs trend-gated (`mode in [driving_seasonal, seasonal_trend_gated]`, `exit in [signal, atr_trail]`, 4 configs)

---

## 4. Benchmarks, Diagnostics & Verdict Criteria

- **Benchmarks per instrument × profile × horizon:** `T03_HISTORICAL_MEAN`, `T01_TSMOM`, `BUY_AND_HOLD` (unstopped), `FLAT_CASH`.
- **Diagnostics on nominated candidates (max 2 per instrument × profile × horizon):**
  - Walk-forward stitched OOS metrics (Sharpe, CAGR, Total Return, MaxDD, **Rolling 5-day & 20-day DD**, Profit Factor, Win Rate, Trade Count, Skipped-trade reason breakdown).
  - Cost sensitivity (`1.0x / 1.5x / 2.0x`) and parameter neighborhood stability.
  - Causal regime breakdown: Trend vs Range (causal ADX/efficiency ratio) × High vs Low Volatility (causal ATR vs rolling median ATR).
  - Deflated Sharpe Ratio (DSR) using the **full agent trial count**, stationary bootstrap 95% Sharpe CI, Monte Carlo trade resampling, and White's RC / Hansen's SPA vs `T03`.
  - **One-shot Holdout** (`2025-01-01` → end), run ONCE per nominated config.
- **Verdict Criteria per instrument × profile × horizon:**
  - `ADMIT-CANDIDATE`: Positive OOS Sharpe beating benchmarks net of 1.5x costs, economically meaningful trade count, survives DSR / parameter stability, and holds up in holdout (no catastrophic breakdown).
  - `WATCHLIST`: Positive OOS edge with clear caveats (e.g., marginal DSR, limited WTI holdout coverage, cost fragility at 2.0x, or thin holdout sample).
  - `NO TRADE`: Negative or insignificant OOS edge, beaten by benchmarks, collapses under 1.5x costs, or structurally blocked by broker min-lot / risk limits.
