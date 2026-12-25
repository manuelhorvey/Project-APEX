# WP-10 Execution Simulation Report — Shadow Candidates (Lifecycle Stage 6: `EXECUTION SIMULATED`)

| Field | Value |
| --- | --- |
| Lifecycle stage | Stage 6 — `EXECUTION SIMULATED` (WP-10) |
| Status | **Exploratory — NOT validated for live/demo capital** |
| Date | 2026-12-25 (UTC) |
| Simulator | `apex.simulation.RealisticExecutionSimulator` (deterministic `seed=42`) |
| Baseline reference | `apexbt.BacktestEngine` (bar-level fills, Wave 1 audited cost model) |
| Data window | `2021-07 → 2026-12` (after true intraday availability + strategy warmup) |
| Primary data | Exness MT5 historical export (`/workspace/apex-research/exness-data`) |

> **Governance & statistical honesty notice:**
> - All 9 shadow candidates remain **exploratory** (see independent audit findings: across ~42,000 research trials, no single candidate cleared the multiple-testing hurdle).
> - **No new holdout claims are made here.** The `2025-01 → 2026-12` window has already been viewed in Gate 3B/3C and the Exness cross-check; it is reported strictly as a **consistency check** of execution friction, not fresh out-of-sample evidence.
> - Real/demo broker order execution remains **hard-disabled** by `apex.execution.ExecutionInterlock`.

---

## 1. Methodology

Every trade produced by `apexbt.BacktestEngine` on Exness MT5 history (using the live shadow registry's fixed strategy builders, broker profiles, risk sizing, and drawdown breakers) was replayed through `apex.simulation.RealisticExecutionSimulator` under two deterministic scenarios:

1. **WP-10 Base (`seed=42`):**
   - **Spread:** Exness recorded per-bar `spread` column when finite and `> 0`, falling back to the broker profile's `typical_spread`.
   - **Price basis:** `PriceBasis.BID` (exact parity with Wave 1 `apexbt.costs` fix: longs enter at ask + slippage and exit at bid - slippage; shorts enter at bid - slippage and exit at ask + slippage).
   - **Slippage:** `SpreadSlippageModel(spread_fraction=0.25, volatility_fraction=0.01, jitter_fraction=0.10, weekend_gap_multiplier=2.0)`.
   - **Latency:** `LogNormalLatencyModel(base_latency_ms=50.0, sigma=0.35)` with latency-induced adverse price drift bounded by bar range.
   - **Partial fills:** Enabled (`max_fill_lots_per_bar`: 50 cent lots / 0.50 standard lots for FX & gold; 20 cent lots for BTC).
   - **Broker rejections:** `min_lot`, `lot_step`, `max_lot`, `stops_level`, and `market_closed` (weekend closure enforced for non-7-day symbols; 7-day `BTCUSD` trades weekends).
   - **Swaps / financing:** `SwapCalculator` with 7-day rule (no Wednesday triple-swap double-charging on `BTCUSD`).
2. **WP-10 Stressed (`seed=42`):**
   - `spread_stress_mult=1.5`, `base_latency_ms=150.0`, `volatility_fraction=0.02`, `jitter_fraction=0.20`, stochastic `reject_rate=0.01` (1% random broker rejections).

All daily equity curves from WP-10 are aligned to the exact daily calendar of `apexbt` (`reindex + ffill`) before computing annualized Sharpe (`sqrt(252)` for FX/gold, `sqrt(365)` for BTC), total return %, and max drawdown %, ensuring an apples-to-apples comparison.

**Data coverage note:** Exness H4/H1 bars are daily-spaced prior to mid-July 2021, so H4/H1 evaluations begin at the first true intraday bar plus warmup. Exness USDJPY M15 starts `2022-12-20` (100,000-bar terminal cap), so both USDJPY M15 candidates are evaluated on `2022-12-29 → 2026-12-24` (Exness-only; HistData M15 was not present under `research/gate3/data/parquet`).

---

## 2. Results: `apexbt` Bar-Level vs WP-10 Realistic Execution

### 2.1 Development Window (`2021-07 → 2024-12`, or `2022-12 → 2024-12` for USDJPY M15)

| Candidate | Symbol / TF | Eval Start | Trades | Base Rej | Partial Fills | Mean Entry Slip (bps) | apexbt Sharpe | WP-10 Base Sharpe | WP-10 Stress Sharpe | apexbt Ret % | WP-10 Base Ret % | WP-10 Stress Ret % | apexbt Max DD % | WP-10 Base Max DD % |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `P1_NZDJPY_SQZ_H4_STD` | NZDJPY H4 | 2021-10-14 | 124 | 0 | 0 | 0.72 | 0.628 | 0.500 | 0.288 | 12.61 | 10.83 | 5.84 | -6.38 | -6.63 |
| `P1_XAUUSD_T09_H4_CENT` | XAUUSD H4 | 2021-10-14 | 347 | 4 | 0 | 0.80 | 0.400 | 0.395 | 0.333 | 18.31 | 17.49 | 14.29 | -13.40 | -13.85 |
| `P2_BTCUSD_ROC_H4_CENT` | BTCUSD H4 | 2021-11-02 | 315 | 0 | 0 | 1.94 | 1.001 | 0.732 | 0.643 | 39.51 | 34.62 | 29.80 | -10.22 | -10.40 |
| `P3_BTCUSD_VOLEXP_H4_CENT` | BTCUSD H4 | 2021-09-21 | 96 | 0 | 0 | 2.60 | 1.393 | 0.954 | 0.929 | 61.28 | 60.55 | 58.70 | -12.98 | -12.38 |
| `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY M15 | 2022-12-29 | 716 | 0 | 4 | 0.17 | 1.701 | 1.703 | 1.508 | 190.06 | 176.35 | 159.37 | -19.69 | -21.75 |
| `P3_USDJPY_ORBASIA_M15_STD` | USDJPY M15 | 2022-12-29 | 613 | 0 | 0 | 0.18 | 0.218 | 0.116 | 0.006 | 4.96 | 1.69 | -1.34 | -12.71 | -15.67 |
| `T09_BTC_D1_CENT` | BTCUSD D1 | 2021-07-01 | 76 | 0 | 0 | 5.11 | 0.599 | 0.430 | 0.400 | 6.38 | 4.51 | 4.18 | -3.92 | -2.93 |
| `T09_BTC_H4_CENT` | BTCUSD H4 | 2021-09-13 | 265 | 0 | 0 | 2.06 | 1.465 | 0.871 | 0.850 | 36.76 | 35.20 | 34.19 | -5.32 | -4.68 |
| `T09_BTC_H1_CENT` | BTCUSD H1 | 2021-08-03 | 311 | 0 | 0 | 2.77 | 0.801 | 0.593 | 0.547 | 23.34 | 21.26 | 19.52 | -12.08 | -12.00 |

### 2.2 Previously-Viewed Holdout Consistency Check (`2025-01 → 2026-12`, NOT new evidence)

| Candidate | apexbt Sharpe | WP-10 Base Sharpe | WP-10 Stress Sharpe | apexbt Ret % | WP-10 Base Ret % | WP-10 Stress Ret % | apexbt Max DD % | WP-10 Base Max DD % | Full-Window PnL Delta Base (USD) | Full-Window PnL Delta Stress (USD) | Simulated Swap (USD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `P1_NZDJPY_SQZ_H4_STD` | 0.599 | 0.525 | 0.435 | 8.54 | 7.35 | 6.22 | -5.25 | -5.96 | -22.96 | -52.37 | -14.40 |
| `P1_XAUUSD_T09_H4_CENT` | 0.494 | 0.481 | 0.374 | 13.63 | 12.50 | 9.54 | -14.60 | -13.87 | -30.84 | -66.80 | -31.59 |
| `P2_BTCUSD_ROC_H4_CENT` | 0.772 | 0.594 | 0.493 | 15.94 | 14.29 | 12.00 | -14.49 | -14.05 | -38.54 | -84.62 | -65.20 |
| `P3_BTCUSD_VOLEXP_H4_CENT` | 0.523 | 0.421 | 0.383 | 10.17 | 9.53 | 8.65 | -16.72 | -17.44 | -14.73 | -31.88 | -75.46 |
| `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | 0.769 | 0.659 | 0.501 | 55.42 | 43.06 | 30.80 | -13.22 | -16.13 | -265.09 | -563.60 | 0.00 |
| `P3_USDJPY_ORBASIA_M15_STD` | 0.737 | 0.631 | 0.382 | 21.56 | 17.29 | 10.00 | -11.27 | -13.76 | -42.41 | -96.97 | 0.00 |
| `T09_BTC_D1_CENT` | 0.444 | 0.237 | 0.190 | 2.87 | 1.07 | 0.85 | -3.94 | -2.93 | -2.45 | -5.29 | -6.69 |
| `T09_BTC_H4_CENT` | 0.433 | 0.398 | 0.350 | 4.45 | 4.32 | 3.79 | -4.13 | -3.40 | -7.26 | -16.16 | -15.17 |
| `T09_BTC_H1_CENT` | 0.427 | 0.291 | 0.250 | 6.51 | 5.35 | 4.47 | -10.20 | -7.75 | -15.72 | -31.70 | -17.90 |

Simulated round-trip latency across all candidates averaged **51.2–52.8 ms** (p95 **81.8–85.8 ms**) in WP-10 Base and **153.6–158.6 ms** (p95 **245.5–257.4 ms**) in WP-10 Stressed.

---

## 3. Honest Assessment & Execution Findings

1. **Consistent, realistic cost drag (no "free lunch"):** Every candidate loses net PnL under WP-10 realistic execution vs bar-level `apexbt` fills (from -2.45 USD on low-frequency `T09_BTC_D1` to -265.09 USD on high-frequency `USDJPY_ORBLON_M15`). None of the core shadow candidates (`T09_BTC_H4`, `P1_XAUUSD_T09_H4`, `P1_NZDJPY_SQZ_H4`, `P2_BTCUSD_ROC_H4`, `P3_BTCUSD_VOLEXP_H4`) flips from positive to negative in either window under Base or Stressed execution.
2. **Weakest candidate confirmed (`P3_USDJPY_ORBASIA_M15_STD`):** Already flagged in the Exness cross-check, `USDJPY_ORBASIA` degrades to **Sharpe 0.116 (+1.69%)** in WP-10 Base dev and **Sharpe 0.006 (-1.34%)** under 1.5x stressed execution. It does not survive realistic execution friction in development.
3. **High-frequency friction on `USDJPY_ORBLON_M15`:** Despite small per-trade entry slippage (0.17 bps), 716 trades accumulate -265 USD (-564 USD stressed) of execution drag and 4 partial fills on larger compounded Cent positions. Drawdown widens from -19.7% to -21.8% (-25.1% stressed).
4. **Gold session-boundary rejections (`XAUUSD H4`):** 4 of 347 trades were rejected with `market_closed:weekend` because Exness's XAUUSD H4 feed emits bars at Friday 22:00 UTC / Sunday 20:00 UTC boundary timestamps. This is a real operational edge case that the live execution adapter must map to broker-specific session schedules before any WP-11 demo paper trading.
5. **Overnight financing (`BTCUSD`):** 7-day swap modeling (without Wednesday triple-swap double-charging) still represents a material drag on longer-holding BTC challengers (-65 USD on `BTC_ROC`, -75 USD on `BTC_VOLEXP`), reinforcing why holding-period swap monitoring belongs in live telemetry.

## 4. Lifecycle Verdict

- **Stage 6 (`EXECUTION SIMULATED`) evidence:** Produced and reproducible via `apex.simulation.RealisticExecutionSimulator`.
- **Promotion status:** **HOLD.** Forward shadow evidence (30/60/90 days) and explicit owner authorization remain mandatory before Stage 7 (WP-11 demo paper trading).
