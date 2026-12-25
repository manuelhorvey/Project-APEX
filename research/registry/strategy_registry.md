# Strategy Lifecycle Registry

As of 2026-12-25. Machine-readable version: [strategy_registry.json](strategy_registry.json).

Stages follow the audit brief Part XV lifecycle: 1. DISCOVERED, 2. UNDER INVESTIGATION, 3. RESEARCH VERIFIED, 4. BACKTEST VALIDATED, 5. OUT-OF-SAMPLE VALIDATED, 6. EXECUTION SIMULATED, 7. SHADOW MODE, 8. PAPER TRADING, 9. PRODUCTION CANDIDATE, 10. PRODUCTION APPROVED, 11. SUSPENDED, 12. REJECTED. A strategy must never skip stages.

> **Live shadow set: SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed).** 9 individual strategies + 1 portfolio allocator + 2 zero-authority challengers are running in Stage 7 (SHADOW MODE) despite 0 strategies passing Stage 5 (OUT-OF-SAMPLE VALIDATED: combined DSR >= 0.95). No strategy is in PAPER TRADING, PRODUCTION CANDIDATE, or PRODUCTION APPROVED.

A strategy must never skip stages. Promotion from SHADOW MODE to PAPER TRADING requires at least 90 days of prospective shadow results inside the pre-registered forecast bands, completion of stages 5-6 evidence, and explicit owner approval.

## Stage counts

| Stage | Candidates |
| --- | ---: |
| 1. DISCOVERED | 7 |
| 2. UNDER INVESTIGATION | 2 |
| 3. RESEARCH VERIFIED | 3 |
| 4. BACKTEST VALIDATED | 0 |
| 5. OUT-OF-SAMPLE VALIDATED | 0 |
| 6. EXECUTION SIMULATED | 0 |
| 7. SHADOW MODE | 9 |
| 8. PAPER TRADING | 0 |
| 9. PRODUCTION CANDIDATE | 0 |
| 10. PRODUCTION APPROVED | 0 |
| 11. SUSPENDED | 0 |
| 12. REJECTED | 66 |
| **Total** | **87** |

## Active and non-rejected candidates

| ID | Name | Stage | Label / decision | Runtime configs | Key metrics |
| --- | --- | --- | --- | --- | --- |
| T03 | TSMOM critique: predictability vs historical mean | RESEARCH VERIFIED | CLASS 3 DIAGNOSTIC / BENCHMARK (T03 historical mean, M07 carry crash stress test) | — | Used as mandatory Gate 3/3B benchmarks and stress diagnostics. |
| T07 | Data-snooping-adjusted technical rules | RESEARCH VERIFIED | CLASS 3 DIAGNOSTIC / BENCHMARK (T03 historical mean, M07 carry crash stress test) | — | Used as mandatory Gate 3/3B benchmarks and stress diagnostics. |
| T09 | Donchian ensemble trend model for Bitcoin and crypto | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (stage-skipped past Stage 5 OOS VALIDATED; DSR < 0.95) | `T09_BTC_D1_CENT`, `T09_BTC_H4_CENT`, `T09_BTC_H1_CENT`, `P1_XAUUSD_T09_H4_CENT` | BTC Cent H4 dev OOS SR 0.796 (+24.5%, DD 7.44%, 206 tr — bit-for-bit verified), HO SR 0.857; XAUUSD Cent H4 T09_20_10_atr_trail dev OOS SR 0.4722 (+100.57%, DD 21.88% — bit-for-bit verified), HO SR 0.69. Combined DSR = 0.0000 (< 0.95). |
| M07 | Momentum crashes and crash risk | RESEARCH VERIFIED | CLASS 3 DIAGNOSTIC / BENCHMARK (T03 historical mean, M07 carry crash stress test) | — | Used as mandatory Gate 3/3B benchmarks and stress diagnostics. |
| L01 | ML asset pricing (trees, NNs) | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L02 | Deep momentum networks | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L03 | Momentum Transformer | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L04 | LSTM equity prediction | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L05 | Trees/forests/DNN statistical arbitrage | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L06 | Deep reinforcement learning for trading | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| L07 | Meta-labelling | DISCOVERED | DEFERRED (ML parked at Gate 2; not implemented or tested) | — | No APEX backtest run. |
| G3B-NZDJPY-SQZ | NZDJPY H4 Volatility-Squeeze Breakout (SQZ_p60_fixed_2p5r) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (P1; stage-skipped past Stage 5 OOS VALIDATED — Z-audit overturned ADMIT-CANDIDATE to WATCHLIST; DSR = 0.0000) | `P1_NZDJPY_SQZ_H4_STD` | Dev OOS SR 0.4679, return +30.93%, DD 11.56%, 243 trades (bit-for-bit verified); Clean HO SR +0.72; 2.5x spread positive; combined DSR 0.0000 (< 0.95). |
| G3B-BTC-ROC | BTCUSD H4 ROC Momentum + Trailing Stop (ROC_EXITS) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (P2 challenger; stage-skipped past Stage 5; DSR < 0.95) | `P2_BTCUSD_ROC_H4_CENT` | WF OOS SR 1.21 (fixed-config dev OOS 1.41); Clean HO SR +0.69 (+14%, DD ~16-17% vs T09 4%); combined DSR < 0.95. |
| G3B-BTC-VOLEXP | BTCUSD H4 Volatility-Expansion Breakout (VOLEXP_EXITS) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (P3 challenger; stage-skipped past Stage 5; lost -9.8% in 2025; DSR < 0.95) | `P3_BTCUSD_VOLEXP_H4_CENT` | WF OOS SR 1.40 (fixed 1.82); Clean HO SR +0.41 (lost -9.8% in 2025, DD ~16-17%); combined DSR < 0.95. |
| G3B-USDJPY-ORBLON | USDJPY M15 London Open Range Breakout (ORBLON_7_8_time_stop, DST-fixed + 20d breaker) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (P3 low-priority; stage-skipped past Stage 5; 80% PnL in 2024, BST-concentrated, nomination-pool look-ahead flagged) | `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` | Pre-fix OOS SR 1.28 (DD 35-39%), HO +0.43; DST-fixed dev-only SR 1.45, DD ~21% with 20d breaker (holdout NOT re-run after fix). Combined DSR < 0.95. |
| G3B-USDJPY-ORBASIA | USDJPY M15 Asian Range Breakout (ORBASIA_0_6_time_stop) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (P3 low-priority; stage-skipped past Stage 5; DSR < 0.95) | `P3_USDJPY_ORBASIA_M15_STD` | Immune to London DST; enrolled in P3 shadow logging; combined DSR < 0.95. |
| G3B-BRENT-SEAS | BRENT D1 Driving-Season Seasonality (long Feb-Jun, short Sep-Nov) | UNDER INVESTIGATION | WATCHLIST (holdout had only 4 trades; pending Exness broker-data cross-check; rollout paused for audit) Exness cross-check (research/exness-crosscheck/REPORT.md): development results consistent, but the 4-trade 2025-2026 sample flips sign between data sources. Forecast computed but NOT registered (research/live/forecasts/shadow_candidates_p4_forecast.json). Not in shadow mode. | — | Dev OOS SR 0.33, 2x spread positive, Clean HO SR +0.23 (only 4 trades); combined DSR 0.0000. |
| G3B-GBPJPY-CARRY | GBPJPY H4 Carry-Tilted Channel Breakout (CARRY_n20_channel_exit) | UNDER INVESTIGATION | WATCHLIST (Z-audit overturned ADMIT-CANDIDATE to WATCHLIST; weak HO +0.10, partially contaminated) | — | Dev OOS SR 0.50 (+68%), partially contaminated HO SR +0.10; combined DSR 0.0000. |
| G3C-M6-EW | Gate 3C Equal-Weight Multi-Instrument Portfolio (M6_EQUAL_WEIGHT) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (portfolio allocator; stage-skipped past Stage 5; CSCV PBO 72.8% across selection pool; DSR 0.217 combined) | `PORTFOLIO_EQW_M6` | Dev OOS 2019-2024 SR 0.9745, CAGR +13.26%, Max DD 20.08%, 1,928 trades (bit-for-bit verified using raw components_cent.json); CONTAMINATED HO SR 0.3778, DD 30.52%. Combined DSR 0.2168. |
| G3C-M3-BMA | Gate 3C Bayesian Model Averaging with Skeptical Prior (M3_BMA_SKEPTICAL) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (zero-authority logging challenger only; CSCV PBO 72.8%, combined DSR 0.217) | `CHALLENGERS_M3_M4 (zero-authority logger)` | Dev OOS SR 0.97, CAGR +12.8%, Max DD 19.9%, 0.80 switches/inst-yr; tied M6. |
| G3C-M4-BANDIT | Gate 3C Smoothed 50-Draw Thompson Sampling Bandit (M4_BANDIT_THOMPSON) | SHADOW MODE | SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed). SHADOW MODE (zero-authority logging challenger only; CSCV PBO 72.8%) | `CHALLENGERS_M3_M4 (zero-authority logger)` | Dev OOS SR 0.89, CAGR +11.0%, lowest Max DD 13.1% (Calmar 0.84). |

## Rejected candidates

| ID | Name | Family | Decision |
| --- | --- | --- | --- |
| T01 | Time-series momentum (12-month sign, vol-scaled) | Trend-following | REJECTED (benchmark baseline only) |
| T02 | Century-long trend-following (1/3/12-month blend) | Trend-following | REJECTED (FAIL in Gate 3) |
| T04 | Volatility-estimator and trading-rule variants of TSMOM | Trend-following | REJECTED at Gate 2: Useful design guidance (prefer lower-turnover trend rules; efficient vol estimators) but not a separate strategy. Fold into the T02 trend engine as an implement |
| T05 | EWMAC (exponentially weighted moving-average crossover) trend | Trend-following | REJECTED at Gate 2: Same exposure as T02 with a different filter; treat as an alternative signal implementation inside the trend engine, restricted to slow speeds. Not an independe |
| T06 | Moving-average and trading-range break rules | Trend-following | REJECTED at Gate 2: Equity-index evidence that did not survive out-of-sample; superseded by T02/T05 as trend implementations. |
| T08 | Donchian channel breakout (Turtle-style) | Trend-following / breakout | REJECTED at Gate 2: Plausible breakout expression of trend but no verified standalone evidence; test in Gate 3 only as an alternative signal within the trend engine, benchmarked ag |
| T10 | Multi-speed trend with volatility scaling (institutional CTA style) | Trend-following | REJECTED at Gate 2: Not a distinct strategy; duplicates T02/T05. Eliminate as separate candidate, use Man findings as cost/speed context. |
| T11 | Dual moving-average crossover (single market) | Trend-following | REJECTED at Gate 2: Duplicate, no independent evidence; subsumed by multi-speed trend. |
| T12 | Trend + carry combination | Trend-following / carry | REJECTED at Gate 2: Defer to Specialist B for carry evidence; do not count as a trend survivor. |
| M01 | Cross-sectional equity momentum | Momentum | REJECTED at Gate 2: Foundational evidence for momentum, but it is an equity strategy outside the APEX universe and needs a wide cross-section. Keep as background literature only. |
| M02 | Currency cross-sectional momentum | Momentum | REJECTED at Gate 2: Eliminated as a standalone cross-sectional strategy (needs many currencies; not capturable with 2-4 small positions). CORRECTION: the specialist's statement tha |
| M03 | FX carry (dollar and carry factors) | Momentum / carry | REJECTED (FAIL in Gate 3; retail swap markup destroys carry) |
| M04 | Value and momentum everywhere | Momentum / value | REJECTED at Gate 2: Verified, high-quality cross-asset evidence, but it is a portfolio result. CONDITIONAL only as a design principle (value and momentum diversify each other) and  |
| M05 | FX value (PPP / real exchange rate reversion) | Value | REJECTED at Gate 2: Weak standalone significance, very slow horizon incompatible with the stop/risk limits, and out-of-sample doubts. At most a slow macro context variable, not a s |
| M06 | Cryptocurrency momentum and risk factors | Momentum | REJECTED at Gate 2: Real cross-sectional crypto evidence, but unusable with one coin and infeasible at min lot on $500. |
| M08 | Volatility-scaled momentum ('Momentum has its moments') | Momentum / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| M09 | Commodity futures risk premia (basis, momentum) | Momentum / carry | REJECTED (FAIL in Gate 3; CFDs do not collect physical roll yield; EIA discontinued) |
| M10 | Combining mean reversion and momentum in FX | Momentum / mean reversion | REJECTED at Gate 2: Unvalidated tutorial with look-ahead in the reversal feature. Eliminate. |
| M11 | Factor timing with valuation and momentum | Momentum / value | REJECTED at Gate 2: About timing equity factor allocations; outside APEX markets. Eliminate as a strategy candidate. |
| R01 | Distance-method pairs trading | Mean reversion / pairs | REJECTED at Gate 2: Historically real in US equities but decayed; no verified transfer to our markets; poor fit with min-lot constraints. |
| R02 | Pairs trading decay | Mean reversion / pairs (evidence check) | REJECTED at Gate 2: Verified decay evidence; not a candidate strategy in its own right. |
| R03 | Recent sector-ETF pairs replication | Mean reversion / pairs (evidence check) | REJECTED at Gate 2: Post-2010 losses after modest costs. |
| R04 | Cointegration pairs | Mean reversion / pairs | REJECTED (FAIL in Gate 3; 0.01-lot granularity causes 37-92% hedge-ratio error) |
| R05 | Copula pairs trading | Mean reversion / pairs | REJECTED at Gate 2: After costs the edge is ~5 bp/month in equities. |
| R06 | Ornstein-Uhlenbeck residual statistical arbitrage | Mean reversion / statistical arbitrage | REJECTED at Gate 2: Equity cross-sectional method, not portable to our universe or constraints. |
| R07 | Gold-silver long-run relationship / ratio reversion | Mean reversion / pairs | REJECTED at Gate 2: Unstable relationship, no costed rule evidence, and both legs infeasible under constraints. |
| R08 | Short-horizon reversal | Mean reversion | REJECTED at Gate 2: FX evidence points to short-horizon momentum rather than reversal, and cost-adjusted intraday reversal is negative. |
| R09 | Bollinger-band / z-score single-asset reversion | Mean reversion | REJECTED (FAIL in Gate 3; 1:2.5 R:R and spreads kill intraday/swing reversion) |
| R10 | RSI / oscillator mean reversion | Mean reversion | REJECTED at Gate 2: No verified evidence for contrarian RSI after costs. |
| R11 | FX intraday seasonality around fixings | Mean reversion / intraday | REJECTED at Gate 2: Robust pattern but negative after costs for takers. Useful as an execution-timing/avoidance input, not a strategy. |
| R12 | VWAP mean reversion (intraday) | Mean reversion | REJECTED at Gate 2: No verifiable evidence. |
| B01 | Opening range breakout (stocks in play) | Breakout | REJECTED at Gate 2: Evidence is equity-specific and relies on cross-sectional stock selection; not transferable to our markets. |
| B02 | Volatility-contraction breakout (squeeze) | Breakout / volatility expansion | REJECTED at Gate 2: No verified evidence. |
| B03 | ATR / volatility breakout (open +/- k*ATR) | Breakout / volatility expansion | REJECTED at Gate 2: No verified evidence; intraday cost concerns. |
| B04 | Inside-bar / NR7 narrow-range breakout | Breakout | REJECTED at Gate 2: No verified evidence. |
| B05 | Trading-range breakout (channel) | Breakout | REJECTED at Gate 2: Duplicate of T08 with evidence of OOS decay; eliminate as separate candidate. |
| S01 | Support and resistance levels in FX | Market structure / price action | REJECTED (FAIL in Gate 3 as filter on R09 and T01) |
| S02 | Order clustering explanation of S/R and breakouts | Market structure / price action | REJECTED (paired with S01; FAIL in Gate 3) |
| S03 | Algorithmic chart patterns | Market structure / price action | REJECTED at Gate 2: Shows objective pattern detection is possible, but no costed, market-relevant edge. |
| S04 | Fair value gap (FVG) retest | Market structure / SMC | REJECTED at Gate 2: Independent tests: Tangirala (2026, SSRN, S&P 500 daily 2010-2026): 'none of the 44 detectors beats random entry at any horizon'; for liquidity-sweep detectors  |
| S05 | Order blocks | Market structure / SMC | REJECTED at Gate 2: No better than placebo candles in the controlled test. |
| S06 | Liquidity sweeps (stop hunts) | Market structure / SMC | REJECTED at Gate 2: Textbook reversal direction not supported in FX; at best a weak, unresolved effect. |
| S07 | Break of structure / change of character | Market structure / SMC | REJECTED at Gate 2: Negative test; duplicates breakout logic. |
| S08 | ICT Silver Bullet / kill zones / OTE | Market structure / SMC | REJECTED at Gate 2: No verified positive evidence. |
| S09 | SMC combined 'perfect setup' | Market structure / SMC | REJECTED at Gate 2: Sample too small; components unsupported. |
| Q01 | Markov regime-switching (HMM) | Statistical model / regime | REJECTED (FAIL in Gate 3; fails Q07 hurdle in 12/12 cells) |
| Q02 | Statistical jump models for regimes | Statistical model / regime | REJECTED (FAIL in Gate 3; fails Q07 hurdle in 12/12 cells) |
| Q03 | Kalman filter for dynamic hedge ratios / trend | Statistical model | REJECTED at Gate 2: Citation mismatch and no verified performance evidence; pairs implementation is infeasible under min-lot constraints. |
| Q04 | GARCH volatility forecasting | Statistical model / volatility | REJECTED at Gate 2: Eliminated at Gate 2 |
| Q05 | HAR-RV realised volatility | Statistical model / volatility | REJECTED at Gate 2: Credible forecasting model but adds data requirements without demonstrated sizing benefit over EWMA. Later research track. |
| Q06 | Bayesian online changepoint detection | Statistical model / regime | REJECTED at Gate 2: Statistical detection method without trading evidence; at most a feature inside later ML research. |
| Q07 | Trend/volatility regime classification (ADX, vol percentile) | Statistical model / regime | REJECTED (FAIL in Gate 3; max DSR 0.049, inflates turnover +35-61%) |
| P01 | Volatility targeting | Portfolio / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| P02 | Volatility-managed portfolios | Portfolio / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| P03 | Equal risk contribution / risk parity | Portfolio / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| P04 | Hierarchical Risk Parity | Portfolio / risk | REJECTED at Gate 2: Unnecessary at this portfolio size; simpler inverse-vol/ERC budgeting covers the same need. |
| P05 | Fractional Kelly sizing | Portfolio / risk | REJECTED at Gate 2: Fractional Kelly is a reasonable caution about overbetting, but it conflicts with the fixed-risk rule and adds estimation risk. Do not use unless the owner appr |
| P06 | Drawdown control (exposure cut on drawdown) | Portfolio / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| P07 | Fixed-fractional risk per trade with ATR stops | Portfolio / risk | REJECTED at Gate 2: Eliminated at Gate 2 |
| P08 | Correlation-aware exposure limits | Portfolio / risk | REJECTED at Gate 2: Sensible risk-engine rule but evidence not verified. Conditional pending source check; implement as simple currency concentration limits rather than estimated c |
| X01 | Almgren-Chriss optimal execution | Execution / costs | REJECTED at Gate 2: Not relevant at retail minimum size. |
| X02 | Avellaneda-Stoikov market making | Execution / costs | REJECTED at Gate 2: Out of scope for a retail MT5 taker. |
| X03 | FX liquidity measurement and cost modelling | Execution / costs | REJECTED at Gate 2: Eliminated at Gate 2 |
| X04 | Empirical trading cost estimates | Execution / costs | REJECTED at Gate 2: Institutional equity costs do not represent retail CFD costs; broker documentation is the right source. |
| X05 | Anomalies net of trading costs | Execution / costs | REJECTED at Gate 2: Eliminated at Gate 2 |
| X06 | Turnover buffering / rebalance thresholds | Execution / costs | REJECTED at Gate 2: Compatible with X05 turnover reduction but low standalone evidence and limited use at min-lot granularity. |

Evidence references for every candidate are in `strategy_registry.json` (`evidence_refs`).
