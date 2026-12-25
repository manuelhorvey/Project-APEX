# Project APEX — Gate 3B Metals Discovery Report (`APEX-G3B-MET`)

**Instruments:** `XAUUSD` (Gold) and `XAGUSD` (Silver)  
**Broker Profiles:** `exness-standard-cent` vs `exness-standard` (side by side)  
**Horizons:** Swing (`D1`, `H4`) and Intraday (`H1`, `M15`)  
**Development Window:** 2009–2024 (`D1/H4`), 2015–2024 (`H1`), 2020–2024 (`M15`), strictly causal rolling walk-forward  
**Locked Holdout:** `2025-01-01` → `2026-11-13` (evaluated **ONCE** per nominated config, max 2 per instrument × profile × horizon)  
**Total Development Trials Logged:** **928** (464 per metal, recorded in `trials_ledger.jsonl`)  
**Causality Audit:** Passed (10/10 strategies bit-identical under future-bar perturbation; 0 look-ahead)

---

## 1. Executive Suitability Table (Per Metal × Profile × Horizon)

| Instrument | Profile | Horizon | Verdict | Best Strategy & Timeframe | Holdout Label | Dev OOS SR (1x / 1.5x / 2x) | Dev OOS Ret / MaxDD / 20d DD | Dev Trades (Skips) | DSR (Emp / Null Var) | Holdout SR / Ret / Trades (2025–2026) |
|---|---|---|---|---|---|---|---|---|---|---|
| **XAUUSD** | **Exness Std Cent** | **Swing** | **WATCHLIST** *(strongest candidate)* | `T01_lb30_atr_trail__GSR_metal_agree` (**H4**) [REOPENED/FILTER] | **CLEAN** | **+0.57 / +0.52 / +0.45** | +125.2% / 18.7% / 8.5% | 706 (2 DD halts) | 0.000 / 0.140 | **+1.34 / +31.7% / 101** |
| **XAUUSD** | **Exness Std Cent** | **Swing** *(runner-up)* | **WATCHLIST** | `T09_20_10_atr_trail` (**H4**) | PARTIALLY CONTAMINATED | **+0.47 / +0.41 / +0.31** | +100.6% / 21.9% / 8.1% | 865 (7 DD halts) | 0.000 / 0.073 | **+0.69 / +15.0% / 128** |
| **XAUUSD** | **Exness Std Cent** | **Intraday** | **WATCHLIST** *(weak)* | `T09_ens_24_72_144_channel__GSR_gsr_confirm` (**H1**) [REOPENED/FILTER] | **CLEAN** | +0.29 / +0.23 / +0.10 | +29.4% / 35.6% / 6.0% | 347 (2 DD halts) | 0.000 / 0.009 | +0.62 / +13.5% / 72 |
| **XAUUSD** | **Exness Standard** | **Swing** | **NO TRADE** | `T01_lb30_fixed_25r` (H4) | PARTIALLY CONTAMINATED | +0.29 / +0.18 / +0.05 | +5.6% / 5.7% / 2.7% | 20 (**2,687 min-lot blocked**) | 0.000 / 0.012 | **0.00 / 0.0% / 0** (353 blocked) |
| **XAUUSD** | **Exness Standard** | **Intraday** | **NO TRADE** | `T09_72_24_channel` (H1) | PARTIALLY CONTAMINATED | +0.77 / +0.84 / +0.83 | +66.8% / 22.0% / 7.3% | 145 (**775 min-lot blocked**) | 0.000 / 0.163 | **0.00 / 0.0% / 0** (171 blocked) |
| **XAGUSD** | **Exness Std Cent** | **Swing** | **NO TRADE** | `R09_lb40_z2.5_fixed_25r` (D1) | PARTIALLY CONTAMINATED | +0.22 / +0.10 / +0.05 | +8.9% / 7.9% / 5.3% | 75 (0 skips) | 0.003 / 0.007 | **-0.09 / -0.5% / 10** |
| **XAGUSD** | **Exness Std Cent** | **Intraday** | **NO TRADE** | `T09_ens_24_72_144_channel__GSR_gsr_confirm` (H1) | **CLEAN** | -0.47 / -0.99 / -1.70 | -53.5% / 63.3% / 10.8% | 718 (1 DD halt) | 0.000 / 0.000 | +0.29 / +6.5% / 135 |
| **XAGUSD** | **Exness Standard** | **Swing** | **NO TRADE** | None (100% min-lot blocked) | — | 0.00 / 0.00 / 0.00 | 0.0% / 0.0% / 0.0% | 0 (**2,354+ blocked**) | — | — |
| **XAGUSD** | **Exness Standard** | **Intraday** | **NO TRADE** | `MT01_r12_t120_atr_trail` (H1) | **CLEAN** | -0.58 / 0.00 / 0.00 | -6.5% / 8.1% / 2.8% | 16 (**2,910 min-lot blocked**) | 0.000 / 0.000 | **0.00 / 0.0% / 0** (588 blocked) |

> **Why `XAUUSD H4 Cent` is `WATCHLIST` (not `ADMIT-CANDIDATE`) despite strong OOS + CLEAN holdout:** Under strict multiple-testing discipline across all **928** metals trials, Deflated Sharpe Ratio (DSR) is `0.000` using cross-sectional empirical SR variance (inflated by deeply negative M15 silver cost-bleed trials, `E[max SR] = 2.52`) and `0.140` under standard Bailey–Lopez de Prado null variance (`E[max SR] = 0.85`), both below the pre-declared `0.50` admission bar. However, unlike an isolated data-mined fluke, **six independent trend/breakout families** all scored `+0.40` to `+0.57` on `XAUUSD H4 Cent`, survived `2.0x` spread stress (`+0.45`), beat all benchmarks, and delivered **`+31.7%` (SR `+1.34`, 101 trades)** on the **CLEAN** 2025–2026 holdout. It is the clear top metals candidate for shadow/paper validation pending independent audit.

---

## 2. Exness Standard vs Exness Standard Cent Feasibility Quantification

Fixed owner risk budget: **$5.00/trade** (1% of $500), round down to `0.01` lot step, skip below `0.01` min lot.

| Symbol | Timeframe | Exness Standard Contract (Min 0.01 Lot) | Median ATR14 | Median 1.0× / 1.5× ATR Risk (Standard) | % Dev Bars Blocked (1.0× / 1.5× ATR, Standard) | Median 1.5× ATR Risk (Cent) | % Bars Blocked (Cent) |
|---|---|---|---:|---:|---:|---:|---:|
| `XAUUSD` | D1 | 100 oz (1.0 oz) | $19.52 | $19.52 / $29.29 | **100.0% / 100.0%** | $0.29 | **0.0%** |
| `XAUUSD` | H4 | 100 oz (1.0 oz) | $6.96 | $6.96 / $10.44 | **78.7% / 98.1%** | $0.10 | **0.0%** |
| `XAUUSD` | H1 | 100 oz (1.0 oz) | $3.45 | $3.45 / $5.17 | **23.5% / 52.3%** | $0.05 | **0.0%** |
| `XAUUSD` | M15 | 100 oz (1.0 oz) | $2.17 | $2.17 / $3.25 | **5.9% / 20.9%** | $0.03 | **0.0%** |
| `XAGUSD` | D1 | 5,000 oz (50 oz) | $0.522 | $26.09 / $39.13 | **100.0% / 100.0%** | $0.39 | **0.0%** |
| `XAGUSD` | H4 | 5,000 oz (50 oz) | $0.187 | $9.37 / $14.05 | **87.6% / 99.2%** | $0.14 | **0.0%** |
| `XAGUSD` | H1 | 5,000 oz (50 oz) | $0.085 | $4.23 / $6.34 | **38.9% / 64.3%** | $0.06 | **0.0%** |
| `XAGUSD` | M15 | 5,000 oz (50 oz) | $0.058 | $2.88 / $4.32 | **14.5% / 38.7%** | $0.04 | **0.0%** |

### Crucial Empirical Discovery on Exness Standard (2025–2026 Holdout)
During 2016–2024 development (when gold traded at $1,200–$2,400/oz), `XAUUSD H1` on Exness Standard executed 145 trades on `T09_72_24_channel` (skipping 775) with an impressive Dev OOS Sharpe of **+0.77** (+0.84 at 1.5x costs) because the $5 min-lot cap acted as an implicit low-volatility entry filter. **However, in the 2025–2026 holdout**, gold surged to $2,700–$4,000+, pushing nominal H1 ATR above $5/oz so **100% of signals were blocked (0 trades, 171/171 skipped)**. Thus Exness Standard is structurally unusable for metals on $500 capital at current price levels; **Exness Standard Cent is mandatory**.

---

## 3. Strategy Family & Benchmark Comparison (Exness Standard Cent, Dev OOS 1.0x Costs)

### Best Dev OOS Sharpe per Family (≥15 Trades)

| Family | Flag | XAU D1 | XAU H4 | XAU H1 | XAU M15 | XAG D1 | XAG H4 | XAG H1 | XAG M15 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `T01_TSMOM` | Gate 3 | +0.21 | +0.25 | -0.43 | -1.75 | +0.06 | -0.76 | -4.33 | -10.35 |
| `T02_MULTI_TREND` | Gate 3 | +0.19 | **+0.43** | -0.01 | -0.76 | -0.05 | -0.41 | -2.36 | -7.60 |
| `T09_DONCHIAN` | Gate 3 | +0.11 | **+0.47** | +0.14 | +0.04 | -0.17 | -0.16 | -0.78 | -4.04 |
| `R09_REVERSION` | Gate 3 | -0.07 | -0.60 | -1.18 | -1.03 | +0.22 | -0.94 | -3.62 | -6.90 |
| `SB01_SESSION_BO` | **REOPENED** | — | — | -0.26 | -0.91 | — | — | -3.94 | -4.55 |
| `VS01_VOL_SQUEEZE` | **REOPENED** | +0.14 | **+0.44** | +0.04 | -0.91 | -0.13 | -0.06 | -1.32 | -4.34 |
| `MA01_EMA_CROSS` | **REOPENED** | +0.08 | **+0.46** | -0.17 | -1.48 | -0.20 | -0.53 | -3.69 | -9.88 |
| `MT01_ROC_TREND` | **REOPENED** | +0.22 | **+0.40** | -0.17 | -1.24 | -0.15 | -0.60 | -3.29 | -9.01 |
| *Benchmark: T03 Hist Mean* | Bench | +0.20 | +0.12 | +0.43 | -0.57 | -0.17 | -0.36 | -0.27 | -1.30 |
| *Benchmark: T01 Default* | Bench | +0.10 | +0.24 | -0.48 | -0.76 | -0.52 | -0.31 | -2.48 | -8.80 |
| *Benchmark: Buy & Hold (Engine)* | Bench | +0.34 | +0.38 | +0.87 | +0.96 | +0.08 | +0.01 | +0.47 | +0.26 |
| *Benchmark: Raw Underlying B&H* | Bench | +0.38 (+70%) | +0.33 (+72%) | +0.76 (+135%) | +0.73 (+43%) | +0.17 (+13%) | +0.08 (-20%) | +0.43 (+100%) | +0.28 (+16%) |

### Key Family Takeaways
1. **`XAUUSD H4` Trend/Breakout Cluster:** Six distinct trend/breakout families (`T09 +0.47`, `MA01 +0.46`, `VS01 +0.44`, `T02 +0.43`, `MT01 +0.40`, plus `T01 + metal_agree +0.57`) all beat `T03 (+0.12)`, `T01 default (+0.24)`, and `Buy & Hold (+0.38)`. **ATR trailing stops (`atr_trail`, k=2.0)** consistently outperformed fixed 2.5R targets on gold H4 by letting macro gold trends run.
2. **Session Breakouts (`SB01` [REOPENED]) Failed Everywhere:** London-open and NY-open range breakouts lost `-52%` to `-90%` on `XAUUSD` (`SR -0.26` to `-2.52`) and `-96%` to `-100%` on `XAGUSD` (`SR -3.94` to `-9.19`). Confirmed rejection.
3. **Mean Reversion (`R09`) Failed:** Negative across all gold timeframes and silver H4/H1/M15; the lone `+0.22` on `XAGUSD D1` faded to `+0.10` at 1.5x costs and lost money (`-0.5%`, SR `-0.09`) in the 2025–2026 holdout.
4. **Why `XAGUSD` Fails Intraday:** Silver's baseline retail spread ($0.035) equals **41%** of its H1 ATR ($0.085) and **61%** of its M15 ATR ($0.058), creating insurmountable round-trip cost drag (`-53%` to `-99%` equity loss across families).

---

## 4. Gold–Silver Cross-Metal Filter Study (`GSR_FILTER`, Single-Leg Only)

Tested two strictly causal single-leg filters on `D1`, `H4`, and `H1` (never a two-leg pair):
- **`metal_agree`:** allow long only when BOTH `XAUUSD > EMA50` and `XAGUSD > EMA50` (and short when both below).
- **`gsr_confirm`:** allow `XAUUSD` long only when `GSR = XAU/XAG > EMA20(GSR)` (and `XAGUSD` long when `GSR < EMA20(GSR)`).

**Findings:**
- **`metal_agree` helped substantially on `XAUUSD H4`:** It lifted `T01_lb30_atr_trail` by **+0.32 Sharpe** (from `+0.25` to **`+0.57`**, reducing trades from 1,400+ whipsaws to 706 cleaner macro-aligned entries, holding **`+0.45` at 2.0x costs**, and delivering **`+31.7%`, SR `+1.34`** in the CLEAN 2025–2026 holdout). It also lifted `MT01` on H4 by `+0.11`.
- **`gsr_confirm` was mixed on gold H4** (hurt `T01` and `VS01`, because strong gold bull markets often occur when silver rallies even faster and GSR falls!), **but helped `XAUUSD H1`** (`+0.15` on `T09_ens`, lifting it from `+0.14` to `+0.29` and cutting MaxDD from `57.2%` to `35.6%`).
- On **`XAGUSD`**, both filters reduced losses (often by `+0.15` to `+3.0` Sharpe on H1 by cutting trade frequency), but could not turn silver's structural spread drag into a positive edge.

---

## 5. Regime Breakdown, Rolling Drawdowns & Disable Conditions

### Strictly Causal 2×2 Regime Breakdown (Dev OOS, Cent)
- **`XAUUSD H4` Trend/Breakout (`T09_20_10_atr_trail` & `T01 + metal_agree`):**
  - **`trend_high_vol`** (ER20 ≥ 0.30, ATR/price ≥ 100-bar median): strongly positive (SR `+9.49`).
  - **`trend_low_vol`**: strongly positive (SR `+8.59`).
  - **`range_high_vol`** and **`range_low_vol`**: strongly negative (SR `-7.51` and `-5.60`).
  - *Interpretation:* Gold H4 trend strategies make all of their profit during sustained directional macro moves and give back equity in choppy range-bound regimes; `metal_agree` helps specifically by filtering out non-confirmed choppy entries.

### Rolling Drawdowns & Daily Halt Behavior
- On `XAUUSD H4 Cent` (`T01_lb30_atr_trail__GSR_metal_agree`):
  - Dev OOS Max DD: **18.7%**, **Rolling 5-day DD: 5.5%**, **Rolling 20-day DD: 8.5%**, Daily DD halts: 16 bars (2 skipped orders).
  - Holdout Max DD: **14.1%**, **Rolling 5-day DD: 3.0%**, **Rolling 20-day DD: 5.1%**, Daily DD halts: 1 skipped order.
  - Confirms Gate 3's finding: a 2.5% daily halt alone does not stop multi-week grinds; APEX's risk authority should pair it with a **rolling 20-day drawdown throttle/halt (e.g., 10–12%)**.

### Disable Conditions (for `XAUUSD H4 Cent` Watchlist Candidate)
1. **Profile mismatch:** Disable immediately on any Standard-lot account where 1.5×ATR min-lot risk exceeds 1% equity.
2. **Rolling drawdown circuit breaker:** Pause/review if rolling 20-day equity drawdown exceeds **12%** or cumulative drawdown exceeds **20%**.
3. **Spread regime degradation:** Disable if live Exness Cent `XAUUSD` median spread exceeds **2.0× baseline ($0.50)** during active H4 execution windows.
4. **Prolonged choppy regime:** Monitor live efficiency ratio / trade expectancy; if 50-trade rolling profit factor drops below **0.85**, revert to shadow mode.

---

## 6. Deliverables & Plots

- `PLAN.md` — Pre-registered plan (written before any backtest)
- `strategies.py`, `common.py`, `run_feasibility.py`, `run_discovery.py`, `run_holdout.py`, `make_plots.py`, `test_causality_and_speed.py`
- `trials_ledger.jsonl` — All 928 development trials
- `results/feasibility.json`, `results/XAUUSD.json`, `results/XAGUSD.json`, `results/holdout_summary.json`, plus per-combo `results/dev_*.json`
- Plots in `plots/`:
  1. `plots/metals_feasibility_and_sharpe_heatmap.png`
  2. `plots/metals_gsr_filter_impact.png`
  3. `plots/metals_holdout_equity_curves.png`
