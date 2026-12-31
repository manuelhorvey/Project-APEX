# Project APEX — Advanced Trade Management Quantitative Evaluation Plan (Phase 3)

**Status:** PRE-REGISTERED BEFORE EXECUTION  
**Date:** 2026-12-25 (UTC / Africa/Accra)  
**Scope:** Independent quantitative evaluation of 9 trade-management variants across the 8 active APEX shadow candidates plus 1 negative control (`P3_USDJPY_ORBASIA_M15_STD`), per Brief §11 and `design.md` §11.

---

## 1. Candidate Universe (9 Candidates)

| # | Candidate ID | Symbol | TF | Broker Profile | Baseline Exit Mode | Role |
|---|---|---|---|---|---|---|
| 1 | `T09_BTC_D1_CENT` | BTCUSD | D1 | `exness-standard-cent` | Donchian channels [10,20,40,80], stop 2.0 ATR, L/S | Active shadow |
| 2 | `T09_BTC_H4_CENT` | BTCUSD | H4 | `exness-standard-cent` | Donchian channels [20,40,80,160], stop 3.0 ATR, L/S | Active shadow |
| 3 | `T09_BTC_H1_CENT` | BTCUSD | H1 | `exness-standard-cent` | Donchian channels [48,96,192,384], stop 3.0 ATR, Long-only | Active shadow |
| 4 | `P1_XAUUSD_T09_H4_CENT` | XAUUSD | H4 | `exness-standard-cent` | T09 [20,10], close-based ATR trail, stop 2.0 ATR | Active shadow |
| 5 | `P1_NZDJPY_SQZ_H4_STD` | NZDJPY | H4 | `exness-standard` | Volatility squeeze p60/bo10, fixed 2.5R TP, stop 1.5 ATR | Active shadow |
| 6 | `P2_BTCUSD_ROC_H4_CENT` | BTCUSD | H4 | `exness-standard-cent` | ROC(20), close-based trail k=2.5, stop 2.0 ATR | Active shadow |
| 7 | `P3_BTCUSD_VOLEXP_H4_CENT` | BTCUSD | H4 | `exness-standard-cent` | Vol expansion k=1.0, time stop 120 bars, stop 2.0 ATR | Active shadow |
| 8 | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | USDJPY | M15 | `exness-standard-cent` | London ORB 08:00-09:00 Europe/London, flat 17:00 | Active shadow |
| 9 | `P3_USDJPY_ORBASIA_M15_STD` | USDJPY | M15 | `exness-standard` | Asian ORB 00:00-06:00 UTC, flat 17:00 | Negative control (failed WP-10) |

---

## 2. Cost Model & Execution Mechanics (WP-07 Corrected)

- **Price basis:** HistData symbols (`XAUUSD`, `NZDJPY`, `USDJPY`) use `bid` basis (`price_basis_by_symbol[sym] = "bid"`); Binance `BTCUSD` uses `mid` basis.
- **Swaps:** WP-07b seven-day swap fix active (`seven_day_swap_symbols=None`, default in corrected harness).
- **Spreads & slippage:** From Exness profile specs and bar data; cost-stress multipliers `1.0x` (base), `1.5x`, and `2.0x` applied to spread and slippage.
- **Strict causal bar timing (`design.md` §10):**
  1. Bar `t` open: apply stop/target modifications, partial closes, and time exits scheduled at bar `t-1` close.
  2. Bar `t` open: execute strategy pending orders from `t-1` close.
  3. Bar `t` intrabar: evaluate stop/target hits on current stop/target (stop-first if both touched; gap fills at open).
  4. Bar `t` close: update running MFE/MAE, compute strictly causal indicators (`ATR(14)`, `Chandelier(22)`, Q07 regime), evaluate TM policy, and schedule any approved actions for bar `t+1` open.
  5. Monotonicity invariant: stop modifications are strictly protective (never loosen stop; never worse than initial stop; tick-rounded; minimum distance >= spread + 1 tick).
  6. Baseline parity check: when TM policy is `None` (V1), output must match `apexbt.engine.BacktestEngine` identically.

---

## 3. Pre-Declared Variants & Parameter Grids (18 Configs per Candidate)

| Variant | Code | Grid Parameters | # Configs | Mechanism |
|---|---|---|---|---|
| 1. Baseline | `V1_BASE` | `{}` | 1 | Original strategy exits, TM hook off |
| 2. Break-even only | `V2_BE` | `k_be in {0.5, 1.0, 1.5}` | 3 | Cost-buffered BE (entry +/- spread + commission buffer) once MFE >= `k_be` R |
| 3. Trailing only | `V3_TRAIL` | `k_atr in {2.0, 2.5, 3.0}` | 3 | Chandelier/ATR trail from best favorable extreme (`best -/+ k_atr * ATR(14)`), monotonic |
| 4. Partial profit only | `V4_PARTIAL` | `k_part in {1.0, 1.5}` (frac=0.5) | 2 | Close 50% at `+k_part` R (if lots >= 2 * volume_min); remainder keeps original stop/target |
| 5. Dynamic TP only | `V5_DYNTP` | `m_tp in {3.0, 5.0}` | 2 | Volatility-scaled TP set at entry as `m_tp * ATR(14)` (causal prior-bar ATR) |
| 6. BE + Trailing | `V6_BE_TRAIL` | `k_be=1.0, k_atr in {2.5, 3.0}` | 2 | Cost-buffered BE at 1.0R + monotonic ATR trail |
| 7. BE + Partial | `V7_BE_PARTIAL` | `k_be=1.0, k_part in {1.0, 1.5}` | 2 | Cost-buffered BE at 1.0R + 50% partial close |
| 8. Combined | `V8_COMBINED` | `k_be=1.0, k_atr=2.5, k_part=1.5, time_stop in {short, long}` | 2 | BE + ATR trail + partial + stale-trade time stop (D1: 40/60, H4: 120/180, H1: 240/360, M15: 24/36 bars) |
| 9. Regime-aware | `V9_REGIME` | Q07 causal (`ADX(14)`, `RV_pct(20,252)`) | 1 | Trending (`ADX>=25`): trail `3.0*ATR`, no BE; Ranging (`ADX<25, RV<0.75`): BE `1.0R` + dyn TP `3.0*ATR`; Stress (`RV>=0.75`): BE `0.75R` + trail `2.0*ATR` |

**Total primary trials:** `18 configs × 9 candidates = 162 trials`. No grid expansion after inspecting results.

---

## 4. Validation Protocol

1. **Development Cutoff:** All selection and primary evaluation strictly on data `<= 2024-12-31T23:59:59Z`.
2. **Walk-Forward (IS-only selection):** 4 contiguous OOS folds covering the development OOS period per candidate (rolling/anchored IS preceding each OOS fold). For each multi-config variant (V2–V8), the single best parameter is chosen strictly on IS Sharpe, then evaluated on the OOS fold; OOS folds are stitched for unbiased walk-forward OOS metrics.
3. **Cost Stress:** Evaluate walk-forward selected variants at `1.0x`, `1.5x`, and `2.0x` spread & slippage.
4. **Monte Carlo & Bootstrap:** 1,000-iteration trade-order permutation (`monte_carlo_trade_resampling`), stationary bootstrap Sharpe CI (`bootstrap_sharpe_ci`), and paired daily-return Sharpe-difference stationary bootstrap CI vs V1 Baseline.
5. **Parameter Sensitivity:** Report all grid neighbours per variant; reject knife-edge results where adjacent points fail to beat baseline.
6. **Regime Splits:** Evaluate stitched OOS trades/returns across causal Q07 regimes (`TRENDING`, `RANGING`, `HIGH_VOL_STRESS`).
7. **Multiple-Testing Controls:**
   - Full trial ledger logging every trial.
   - Deflated Sharpe Ratio (DSR) at both `N_tm = 162` and combined project total `N_total = 42,014 + N_tm = 42,176` (per `research/gate3b/Z-audit/audit_btc.json`, empirical cross-trial variance `1.7548` and null variance).
   - CSCV PBO (`apexbt.validation.cscv_pbo`, `n_blocks=10`) across the 18-config daily return matrix per candidate.
8. **2025+ Consistency Check:** Data `>= 2025-01-01` has been viewed in prior phases and is **contaminated**; reported strictly as a consistency check, never as independent validation evidence.

---

## 5. Metrics Required (Brief §11)

Per candidate × variant:
- Net expectancy (USD/trade and R/trade), net profit (USD and %), profit factor
- Annualized Sharpe ratio, Sortino ratio
- Maximum drawdown (%), drawdown duration (days)
- Average win (USD), average loss (USD), win rate (%), average R-multiple
- MFE capture (%) = mean(`realized_R / MFE_R`) over trades with `MFE_R > 0.1`
- MAE reduction (%) vs baseline = `(baseline_avg_MAE_R - variant_avg_MAE_R) / baseline_avg_MAE_R`
- Stop-out frequency (%), premature-exit frequency (% of managed trades matched by entry where baseline achieved strictly higher net PnL)
- Average trade duration (bars & hours), total transaction costs (USD), slippage (USD), turnover (total lots), average stop/target modifications per trade
- Paired Sharpe difference vs baseline + 95% stationary bootstrap CI

---

## 6. Pre-Declared Adoption Decision Rule

A trade-management variant `V` is **ADOPTED** for candidate `C` **if and only if ALL five conditions hold** on development walk-forward OOS:

1. **OOS Sharpe improvement:** `Sharpe_OOS(V) >= Sharpe_OOS(Baseline) + 0.02`
2. **Net expectancy improvement:** `Expectancy_OOS(V) > Expectancy_OOS(Baseline)` after 1.0x costs
3. **Cost-stress survival (1.5x):** `Sharpe_1.5x(V) > Sharpe_1.5x(Baseline)` AND `Sharpe_1.5x(V) > 0`
4. **Drawdown guardrail:** `MaxDD_OOS(V) <= max(MaxDD_OOS(Baseline) * 1.10, MaxDD_OOS(Baseline) + 0.50pp)`
5. **Non-fragility:** For multi-parameter variants, at least one neighbouring grid parameter also achieves `Sharpe_OOS > Sharpe_OOS(Baseline)` (not knife-edge).

Otherwise **REJECTED** (complexity without net benefit; retain Baseline).
