# Project APEX — Gate 3B Metals Discovery Plan (APEX-G3B-MET)

**Agent:** Gate 3B Metals Specialist (`APEX-G3B-MET`)  
**Scope:** `XAUUSD` (Gold) and `XAGUSD` (Silver)  
**Folder:** `research/gate3b/metals/`  
**Status:** Pre-registered before running any backtest  

---

## 1. Objectives & Governing Constraints

Discover, per metal (`XAUUSD`, `XAGUSD`), per broker profile (`exness-standard`, `exness-standard-cent`), and per horizon (`swing`: D1/H4; `intraday`: H1/M15), the strategy family and exit rule that delivers the strongest defensible net risk-adjusted return — with **NO TRADE** explicitly accepted wherever no statistically credible edge survives costs and constraints.

### Fixed Owner Risk Limits (Never Loosened)
- Initial equity: **$500.00 USD**
- Risk per trade: **1.0%** ($5.00 at $500 equity)
- Lot sizing: round **down** to `0.01` lot step; **skip** if rounded size < `0.01` min lot
- Minimum reward-to-risk: **1:2.5** whenever a take-profit target is used
- Max concurrent positions: **4**; max aggregate open risk: **2.0%** ($10.00 at $500 equity)
- Daily drawdown halt: **2.5%** equity-based (reset 22:00 UTC)
- Additional reporting (Gate 3 lesson): **rolling 5-day and 20-day drawdowns** alongside full max drawdown and daily DD halt count

### Broker Profiles Compared Side by Side
- **Exness Standard (`exness-standard.json`):** `XAUUSD` contract = 100 oz (min 0.01 lot = 1 oz); `XAGUSD` contract = 5,000 oz (min 0.01 lot = 50 oz). Expected heavy min-lot blocking on swing timeframes; intraday M15/H1 may permit smaller ATR stops — quantified empirically.
- **Exness Standard Cent (`exness-standard-cent.json`):** `XAUUSD` contract = 1 oz (min 0.01 lot = 0.01 oz); `XAGUSD` contract = 50 oz (min 0.01 lot = 0.5 oz). Realistic profile for $500 capital.
- **Research Overrides:** `volume_step_fallback=0.01` (explicitly audited, matching Gate 3).

---

## 2. Data, Spreads, Financing & Splits

- **Data Root:** `research/gate3/ (data not in repo; APEX_DATA_ROOT) data` (HistData bid OHLC, bar open time UTC; D1 session open 17:00 America/New_York).
  - `XAUUSD`: 2009-03-15 to 2026-11-13 (D1: 4,568; H4: 28,254; H1: 105,094; M15: 416,915 bars).
  - `XAGUSD`: 2009-05-03 to 2026-11-13 (D1: 4,534; H4: 28,039; H1: 104,214; M15: 413,223 bars).
  - Known quality notes: daily ~1h commodity CFD session break; HistData volume is NaN; minor internal gaps and spike bars flagged in `QUALITY.md` (not removed).
- **Spreads:**
  - `XAUUSD`: merge tick-derived `spread_median` sidecars (2015-01-01 to 2020-10-30, median $0.35) conservatively via `max(spread_median, 0.25)` on D1/H1/M15; default $0.25 elsewhere and on H4.
  - `XAGUSD`: no tick sidecar; default Exness baseline $0.035.
  - Slippage: 15% of spread per side (harness default).
  - Cost stress multipliers: **1.0x, 1.5x, 2.0x**.
- **Swaps:** Symmetric retail financing drag via `SwapRateConfig(mode="rate_diff", base_rate_annual=0.0, quote_rate_annual=0.0, broker_markup_annual=0.015)` with Wednesday triple swap at 22:00 UTC (matching Gate 3 Specialist A).

### Strictly Causal Walk-Forward Splits (Development <= 2024-12-31)
| Timeframe | Horizon | Dev Window | IS Bars | OOS Bars | Step Bars | Warmup Bars | Approx. OOS Folds | Holdout (Locked) |
|---|---|---|---|---|---|---|---|---|
| D1 | Swing | 2009-05 -> 2024-12-31 | 756 (~3y) | 252 (~1y) | 252 | 260 | ~12 | 2025-01-01 -> end |
| H4 | Swing | 2009-05 -> 2024-12-31 | 3024 (~2y) | 1512 (~1y) | 1512 | 400 | ~13 | 2025-01-01 -> end |
| H1 | Intraday | 2015-01 -> 2024-12-31 | 6048 (~1y) | 3024 (~6m) | 3024 | 300 | ~17 | 2025-01-01 -> end |
| M15 | Intraday | 2020-01 -> 2024-12-31 | 24192 (~1y) | 12096 (~6m) | 12096 | 400 | ~8 | 2025-01-01 -> end |

**Holdout Contamination Labeling:**
- Gate 3 families (`T01`, `T02`, `T09`, `R09`): holdout labeled **PARTIALLY CONTAMINATED** (2025+ was viewed once in Gate 3).
- Reopened families (`SB01`, `VS01`, `MA01`, `MT01`) and `GSR_FILTER` variants: holdout labeled **CLEAN**.
- Holdout evaluated **ONCE** per nominated config (max 2 per `instrument × profile × horizon`).

---

## 3. Pre-Declared Strategy Library & Parameter Grids

Every configuration below is logged in `trials_ledger.jsonl` and counted in the Deflated Sharpe Ratio (DSR).

### A. Gate 3 Candidate Families (Holdout: PARTIALLY CONTAMINATED)
1. **`T01` — Single-Lookback TSMOM**
   - Lookbacks: D1 `[20, 60, 120, 252]`; H4 `[30, 120, 240]`; H1 `[24, 72, 168]`; M15 `[32, 96, 288]`.
   - Exits: `atr_trail` (k=2.0), `fixed_25r` (k=1.5, 2.5R).
2. **`T02` — Multi-Horizon Trend Ensemble**
   - Triplets: D1 `[(20,60,252), (10,40,120)]`; H4 `[(30,120,360), (15,60,180)]`; H1 `[(24,72,240), (12,48,168)]`; M15 `[(32,96,384), (16,64,256)]`.
   - Exits: `atr_trail` (k=2.0), `fixed_25r` (k=1.5, 2.5R).
3. **`T09` — Donchian Breakout & Ensemble**
   - Configs:
     - D1: `[(20,10), (55,20), "ens_20_55_100"]`
     - H4: `[(20,10), (55,20), "ens_20_55_100"]`
     - H1: `[(24,12), (72,24), "ens_24_72_144"]`
     - M15: `[(32,16), (96,32), "ens_32_96_192"]`
   - Exits: `channel` (opposite exit channel), `atr_trail` (k=2.0), `fixed_25r` (k=1.5, 2.5R).
4. **`R09` — Z-Score / Bollinger Mean Reversion**
   - Grid: `lookback` in `[20, 40]`, `z_entry` in `[2.0, 2.5]`.
   - Exits: `fixed_25r` (k=1.5, 2.5R), `time_stop` (mean-revert exit z=0 or max_hold=15 bars, stop=1.5×ATR).

### B. Reopened Hypotheses [REOPENED] (Holdout: CLEAN)
5. **`SB01` — Session Breakout [REOPENED]** (Intraday H1 & M15 only)
   - `london_open`: Asian range (00:00–07:00 UTC) breakout during 07:00–15:00 UTC.
   - `ny_open`: London range (07:00–12:00 UTC) breakout during 12:00–19:00 UTC.
   - Exits: `fixed_25r` (k=1.0, 2.5R + EOD flat at 21:00 UTC), `atr_trail` (k=1.5 + EOD flat at 21:00 UTC).
6. **`VS01` — Volatility Squeeze / NR7 / ATR-Expansion Breakout [REOPENED]**
   - `bb_squeeze`: Bollinger bandwidth below rolling 25th percentile (window=100) + N-bar high/low breakout + bar range > 1.0×ATR14.
   - `nr7_atr`: 7-bar narrowest range (or low ATR ratio) in last 2 bars + breakout + ATR expansion (`ATR5 > ATR20`).
   - `breakout_len` in `[10, 20]`.
   - Exits: `fixed_25r` (k=1.5, 2.5R), `atr_trail` (k=2.0), `time_stop` (max_hold=15 bars, stop=1.5×ATR).
7. **`MA01` — Moving-Average Crossover [REOPENED]**
   - Fast/Slow EMA pairs: D1 `[(10,50), (20,100), (50,200)]`; H4 `[(12,48), (24,96)]`; H1 `[(12,48), (24,120)]`; M15 `[(16,64), (32,128)]`.
   - Exits: `atr_trail` (k=2.0), `fixed_25r` (k=1.5, 2.5R).
8. **`MT01` — Momentum (ROC) with Trend Filter [REOPENED]**
   - Signal: `ROC(fast) > 0` and `close > EMA(trend)` -> long; symmetric for short.
   - Pairs `(fast, trend)`: D1 `[(10,100), (20,200)]`; H4 `[(12,120), (24,240)]`; H1 `[(12,120), (24,240)]`; M15 `[(16,160), (32,320)]`.
   - Exits: `fixed_25r` (k=1.5, 2.5R), `atr_trail` (k=2.0), `time_stop` (max_hold=20 bars, stop=1.5×ATR).

### C. Gold–Silver Cross-Metal Filter Study [REOPENED / FILTER]
Tested strictly as a **single-leg causal filter** (never a two-leg pair) using aligned `XAUUSD` and `XAGUSD` bar closes at time `t`:
- **`gsr_confirm`**: `GSR = XAUUSD / XAGUSD`. For `XAUUSD`, allow longs only when `GSR > EMA(GSR, 20)` (gold outperforming) and shorts when `GSR < EMA(GSR, 20)`; for `XAGUSD`, allow longs when `GSR < EMA(GSR, 20)` (silver leading) and shorts when `GSR > EMA(GSR, 20)`.
- **`metal_agree`**: Allow long on target metal only when BOTH `XAUUSD > EMA(XAU, 50)` and `XAGUSD > EMA(XAG, 50)`; short only when both below.
- Applied to the top base strategies (`T09`, `T01`, `MT01`, `VS01`) on D1, H4, H1 (Cent profile + Standard where feasible) and compared head-to-head against unfiltered baselines.

---

## 4. Benchmarks, Diagnostics & Verdict Criteria

- **Benchmarks:** `T03` (historical mean), `T01` (default TSMOM), `BuyAndHold` (unstopped via engine + raw underlying return), `Flat` (0% return, 0 Sharpe, 0 DD).
- **Regime Breakdown (strictly causal):** 2×2 classification at each bar close:
  - Trend vs Range: causal Kaufman Efficiency Ratio (`ER20 >= 0.30` -> `trend`, else `range`).
  - High vs Low Vol: causal `ATR14 / close` vs rolling 100-bar median (`>= median` -> `high_vol`, else `low_vol`).
- **Diagnostics:** OOS Sharpe, CAGR, Profit Factor, Max DD, Rolling 5-day & 20-day Max DD, Daily DD halt count, Trade count, Skip breakdown (`BELOW_MIN_LOT`, `DAILY_DD_HALT`, etc.), Cost stress (1.0x/1.5x/2.0x), Parameter neighbor sensitivity, DSR using full trial count, and One-Shot Holdout.
- **Verdict Rules (per instrument × profile × horizon):**
  - **`ADMIT-CANDIDATE`**: Dev OOS Sharpe >= 0.40 at 1.0x costs, positive at 1.5x costs, >= 30 OOS trades, beats Flat and T03, DSR >= 0.50, acceptable rolling 20d DD (< 15%), and positive holdout net return.
  - **`WATCHLIST`**: Dev OOS Sharpe >= 0.15 with >= 20 OOS trades, OR Sharpe >= 0.40 but fails DSR >= 0.50, fails 1.5x costs, or has weak/negative holdout.
  - **`NO TRADE`**: Negative or near-zero OOS Sharpe (< 0.15), < 15 executable OOS trades (including min-lot-blocked Standard profiles), or severe cost/holdout breakdown.
