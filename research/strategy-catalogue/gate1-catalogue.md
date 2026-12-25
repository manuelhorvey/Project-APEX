# Project APEX — Gate 1: Global Strategy Research Catalogue (Report A)

*Research only. Scores are PROVISIONAL and judgement-based; no APEX backtests have been run. Not a strategy decision.*  
Generated 25 Dec 2026 (GMT).

**Entries:** 77 across 9 families. **UNVERIFIED entries:** 66 (metrics or claims not checked against the primary source).

## Scoring (provisional)

Weights: evidence 20, robustness_oos 20, risk_adjusted 15, cross_market 10, cost_resilience 10, regime_adaptability 10, feasibility 10, simplicity 5.  
Grades: A = peer-reviewed with broad/long-sample support; B = peer-reviewed but narrower, older or contested; C = institutional or practitioner with limited independent verification; D = practitioner only or independent tests mixed/negative; E = no credible supporting evidence. '-'/'+' mark borderline.

## Summary by family

| Family | Entries | Best provisional score | Top entry |
|---|---|---|---|
| Trend-following | 12 | 77 | T01 Time-series momentum (12-month sign, vol-scaled) |
| Momentum / FX factors | 11 | 69 | M04 Value and momentum everywhere |
| Mean reversion / pairs | 12 | 55 | R01 Distance-method pairs trading |
| Breakout / volatility expansion | 5 | 57 | B05 Trading-range breakout (channel) |
| Market structure / price action | 9 | 53 | S02 Order clustering explanation of S/R and breakouts |
| Statistical models / regimes | 7 | 67 | Q04 GARCH volatility forecasting |
| Machine learning | 7 | 53 | L01 ML asset pricing (trees, NNs) |
| Portfolio / risk | 8 | 73 | P01 Volatility targeting |
| Execution / costs | 6 | 61 | X05 Anomalies net of trading costs |

## Ranked overview

| ID | Strategy | Family | Evidence type | Grade | UNVERIFIED | Provisional score |
|---|---|---|---|---|---|---|
| T01 | Time-series momentum (12-month sign, vol-scaled) | Trend-following | Peer-reviewed | A- | no | 77 |
| T02 | Century-long trend-following (1/3/12-month blend) | Trend-following | Institutional (AQR) / peer-reviewed JPM | A- | yes | 76 |
| P01 | Volatility targeting | Portfolio / risk | Institutional / peer-reviewed JPM | A- | no | 73 |
| M04 | Value and momentum everywhere | Momentum / FX factors | Peer-reviewed | A | yes | 69 |
| Q04 | GARCH volatility forecasting | Statistical models / regimes | Peer-reviewed | A- | yes | 67 |
| M07 | Momentum crashes and crash risk | Momentum / FX factors | Peer-reviewed | A | yes | 66 |
| M08 | Volatility-scaled momentum ('Momentum has its moments') | Momentum / FX factors | Peer-reviewed | A- | yes | 66 |
| Q05 | HAR-RV realised volatility | Statistical models / regimes | Peer-reviewed | A- | yes | 65 |
| T03 | TSMOM critique: predictability vs historical mean | Trend-following | Peer-reviewed | A (as critique) | no | 64 |
| T04 | Volatility-estimator and trading-rule variants of TSMOM | Trend-following | Peer-reviewed (book chapter) / SSRN | B | yes | 64 |
| P02 | Volatility-managed portfolios | Portfolio / risk | Peer-reviewed (both) | A- | no | 64 |
| T05 | EWMAC (exponentially weighted moving-average crossover) trend | Trend-following | Practitioner | C | yes | 62 |
| M03 | FX carry (dollar and carry factors) | Momentum / FX factors | Peer-reviewed | A- | yes | 62 |
| X05 | Anomalies net of trading costs | Execution / costs | Peer-reviewed | A- | yes | 61 |
| T08 | Donchian channel breakout (Turtle-style) | Trend-following | Practitioner (classic); SSRN working paper (crypto) | C | yes | 60 |
| T10 | Multi-speed trend with volatility scaling (institutional CTA style) | Trend-following | Institutional | C | yes | 60 |
| M01 | Cross-sectional equity momentum | Momentum / FX factors | Peer-reviewed | A- | yes | 60 |
| Q01 | Markov regime-switching (HMM) | Statistical models / regimes | Peer-reviewed | B | yes | 60 |
| T06 | Moving-average and trading-range break rules | Trend-following | Peer-reviewed | B | yes | 59 |
| T07 | Data-snooping-adjusted technical rules | Trend-following | Peer-reviewed | A (as methodology) | yes | 59 |
| P03 | Equal risk contribution / risk parity | Portfolio / risk | Peer-reviewed JPM | B | yes | 59 |
| M02 | Currency cross-sectional momentum | Momentum / FX factors | Peer-reviewed | A- | yes | 58 |
| M05 | FX value (PPP / real exchange rate reversion) | Momentum / FX factors | Peer-reviewed | B | yes | 58 |
| T11 | Dual moving-average crossover (single market) | Trend-following | Peer-reviewed (as part of rule sets) | C | yes | 57 |
| B05 | Trading-range breakout (channel) | Breakout / volatility expansion | Peer-reviewed (equity index) | B | yes | 57 |
| X03 | FX liquidity measurement and cost modelling | Execution / costs | Peer-reviewed | A- | yes | 57 |
| M09 | Commodity futures risk premia (basis, momentum) | Momentum / FX factors | Peer-reviewed | B | yes | 56 |
| T12 | Trend + carry combination | Trend-following | Institutional / unverified | C | yes | 55 |
| R01 | Distance-method pairs trading | Mean reversion / pairs | Peer-reviewed | A- | yes | 55 |
| T09 | Donchian ensemble trend model for Bitcoin and crypto | Trend-following | Practitioner / working paper (not peer-reviewed) | C+ | yes | 54 |
| M06 | Cryptocurrency momentum and risk factors | Momentum / FX factors | Peer-reviewed | A- | yes | 54 |
| Q02 | Statistical jump models for regimes | Statistical models / regimes | Working paper (arXiv) / some peer-reviewed extensions | C+ | yes | 54 |
| S02 | Order clustering explanation of S/R and breakouts | Market structure / price action | Peer-reviewed | A- | yes | 53 |
| L01 | ML asset pricing (trees, NNs) | Machine learning | Peer-reviewed | A- | yes | 53 |
| P04 | Hierarchical Risk Parity | Portfolio / risk | Peer-reviewed JPM | B | yes | 53 |
| R02 | Pairs trading decay | Mean reversion / pairs | Peer-reviewed | A- | no | 52 |
| Q06 | Bayesian online changepoint detection | Statistical models / regimes | Working paper (methods) | C | yes | 52 |
| P07 | Fixed-fractional risk per trade with ATR stops | Portfolio / risk | Practitioner | C | no | 52 |
| R11 | FX intraday seasonality around fixings | Mean reversion / pairs | Peer-reviewed | B | yes | 51 |
| S01 | Support and resistance levels in FX | Market structure / price action | Institutional (NY Fed) / peer-reviewed outlet | B | yes | 51 |
| P08 | Correlation-aware exposure limits | Portfolio / risk | Practitioner / institutional | C | yes | 51 |
| X01 | Almgren-Chriss optimal execution | Execution / costs | Peer-reviewed | B | yes | 51 |
| X04 | Empirical trading cost estimates | Execution / costs | Institutional (AQR) / SSRN | B | yes | 51 |
| L02 | Deep momentum networks | Machine learning | Working paper (arXiv) | C+ | yes | 50 |
| R04 | Cointegration pairs | Mean reversion / pairs | Peer-reviewed | B | yes | 49 |
| Q07 | Trend/volatility regime classification (ADX, vol percentile) | Statistical models / regimes | Practitioner / none | D | yes | 49 |
| P05 | Fractional Kelly sizing | Portfolio / risk | Practitioner / theory | C | yes | 49 |
| L03 | Momentum Transformer | Machine learning | Working paper (arXiv) | C+ | yes | 48 |
| X06 | Turnover buffering / rebalance thresholds | Execution / costs | Practitioner | C | yes | 48 |
| P06 | Drawdown control (exposure cut on drawdown) | Portfolio / risk | Practitioner / none | D | yes | 46 |
| M11 | Factor timing with valuation and momentum | Momentum / FX factors | Institutional | C | yes | 45 |
| R05 | Copula pairs trading | Mean reversion / pairs | Peer-reviewed | B | yes | 45 |
| R06 | Ornstein-Uhlenbeck residual statistical arbitrage | Mean reversion / pairs | Peer-reviewed | B | yes | 45 |
| S03 | Algorithmic chart patterns | Market structure / price action | Peer-reviewed | B | yes | 45 |
| R07 | Gold-silver long-run relationship / ratio reversion | Mean reversion / pairs | Peer-reviewed | B | yes | 44 |
| R08 | Short-horizon reversal | Mean reversion / pairs | Peer-reviewed (equities) | C | yes | 44 |
| X02 | Avellaneda-Stoikov market making | Execution / costs | Peer-reviewed | B | yes | 43 |
| B01 | Opening range breakout (stocks in play) | Breakout / volatility expansion | Practitioner / working paper | C | yes | 42 |
| L06 | Deep reinforcement learning for trading | Machine learning | Peer-reviewed (practitioner journal) | C+ | yes | 42 |
| L04 | LSTM equity prediction | Machine learning | Peer-reviewed | B | yes | 41 |
| B02 | Volatility-contraction breakout (squeeze) | Breakout / volatility expansion | Practitioner / none | D | yes | 40 |
| B03 | ATR / volatility breakout (open +/- k*ATR) | Breakout / volatility expansion | Practitioner / none | D | yes | 40 |
| L05 | Trees/forests/DNN statistical arbitrage | Machine learning | Peer-reviewed | B | yes | 40 |
| L07 | Meta-labelling | Machine learning | Practitioner (book) | C | yes | 40 |
| B04 | Inside-bar / NR7 narrow-range breakout | Breakout / volatility expansion | Practitioner / none | D | yes | 39 |
| Q03 | Kalman filter for dynamic hedge ratios / trend | Statistical models / regimes | Practitioner / none | D | yes | 39 |
| R09 | Bollinger-band / z-score single-asset reversion | Mean reversion / pairs | Practitioner / none | D | yes | 38 |
| M10 | Combining mean reversion and momentum in FX | Momentum / FX factors | Practitioner (tutorial) | D | yes | 35 |
| R10 | RSI / oscillator mean reversion | Mean reversion / pairs | Practitioner / none | D | yes | 35 |
| R12 | VWAP mean reversion (intraday) | Mean reversion / pairs | Practitioner | D | yes | 34 |
| R03 | Recent sector-ETF pairs replication | Mean reversion / pairs | Practitioner (third-party replication) | C | no | 33 |
| S04 | Fair value gap (FVG) retest | Market structure / price action | Practitioner tests (none peer-reviewed) | D | no | 31 |
| S06 | Liquidity sweeps (stop hunts) | Market structure / price action | Practitioner tests | D+ | no | 31 |
| S07 | Break of structure / change of character | Market structure / price action | Practitioner test | D | no | 29 |
| S05 | Order blocks | Market structure / price action | Practitioner tests | D | no | 28 |
| S09 | SMC combined 'perfect setup' | Market structure / price action | Practitioner | E | yes | 25 |
| S08 | ICT Silver Bullet / kill zones / OTE | Market structure / price action | Practitioner test / none | E | yes | 23 |

## Catalogue entries

### Trend-following

#### T01 — Time-series momentum (12-month sign, vol-scaled)

- **Source:** [Moskowitz, Ooi & Pedersen, 'Time series momentum', Journal of Financial Economics 104(2)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2089463) (2012)
- **Core hypothesis:** An instrument's own past 1-12 month return predicts its next-month return.
- **Mechanism:** Each month: long if past 12-month excess return > 0, else short; size inversely to ex-ante volatility (EWMA, 60-day centre of mass); hold one month.
- **Timeframes / holding:** Monthly rebalance; 1-12 month lookback
- **Suitability:** FX — Core asset class in sample (12 currency pairs). Commodities — Core asset class (24 commodity futures). BTC — Not in original sample; later crypto studies extend it.
- **Cost sensitivity:** Low turnover (monthly); paper reports no trading costs.
- **Evidence type:** Peer-reviewed; **grade:** A-
- **Reported metrics:** Profitable for every one of 58 futures; diversified portfolio Sharpe 'above one' (1985-2009); earlier 1966-1985 diversified Sharpe 1.1 (as summarised by secondary sources reading the paper). Contradicted by Huang, Li, Wang & Zhou (2020): asset-by-asset predictability weak; 47 of 55 assets t<1.65; pooled t=4.34 below bootstrap critical values.
- **Failure modes:** Sharp reversals ('momentum crashes'); whipsaw in ranges; post-publication decay (third-party replication: Sharpe above bills 0.75 before vs 0.41 after publication, within noise band).
- **Provisional score:** 77/100 (evidence 17, robustness_oos 13, risk_adjusted 11, cross_market 9, cost_resilience 9, regime_adaptability 6, feasibility 7, simplicity 5)
- **Notes:** Strongest documented trend family, but predictability itself is debated.

#### T02 — Century-long trend-following (1/3/12-month blend)

- **Source:** [Hurst, Ooi & Pedersen (AQR), 'A Century of Evidence on Trend-Following Investing', Journal of Portfolio Management](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2993026) (2017 (AQR update 2014))
- **Core hypothesis:** Trend-following returns persist across a century and many markets.
- **Mechanism:** Equal blend of 1-, 3- and 12-month trend signals, volatility-scaled, diversified across ~67 markets; monthly.
- **Timeframes / holding:** Monthly; 1-12 month horizons
- **Suitability:** FX — Included in sample. Commodities — Included in sample. BTC — Not in sample.
- **Cost sensitivity:** Moderate; long horizons.
- **Evidence type:** Institutional (AQR) / peer-reviewed JPM; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Positive returns in every decade since 1880; low correlation to stocks and bonds; strong in equity bear markets (summary of paper). Specific Sharpe not verified in Gate 1.
- **Failure modes:** Long flat/losing stretches; crowding; regime shifts.
- **Provisional score:** 76/100 (evidence 16, robustness_oos 14, risk_adjusted 11, cross_market 9, cost_resilience 9, regime_adaptability 6, feasibility 7, simplicity 4)
- **Notes:** Metrics flag: decade-level claims verified via summary; exact Sharpe/return figures not verified.

#### T03 — TSMOM critique: predictability vs historical mean

- **Source:** [Huang, Li, Wang & Zhou, 'Time series momentum: Is it there?', Journal of Financial Economics 135(3)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3165284) (2020)
- **Core hypothesis:** Tests whether TSMOM reflects genuine predictability.
- **Mechanism:** Asset-by-asset and pooled predictive regressions with bootstrap inference; compares TSMOM with a historical-mean rule.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — In sample. Commodities — In sample. BTC — Not in sample.
- **Cost sensitivity:** n/a (diagnostic).
- **Evidence type:** Peer-reviewed; **grade:** A (as critique)
- **Reported metrics:** Asset-by-asset little evidence in or out of sample; only 3 of 55 assets significant OOS; TSMOM performance virtually the same as a historical-mean strategy.
- **Failure modes:** n/a
- **Provisional score:** 64/100 (evidence 16, robustness_oos 12, risk_adjusted 6, cross_market 8, cost_resilience 5, regime_adaptability 4, feasibility 8, simplicity 5)
- **Notes:** Not a strategy: an evidence check that must temper T01/T02 scores.

#### T04 — Volatility-estimator and trading-rule variants of TSMOM

- **Source:** [Baltas & Kosowski, 'Demystifying Time-Series Momentum Strategies', (Wiley 'Market Momentum' chapter; SSRN)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091) (2013 (SSRN))
- **Core hypothesis:** TSMOM performance depends on volatility estimator, trend rule (sign vs continuous) and correlation treatment.
- **Mechanism:** Compares volatility estimators and sign vs. continuous (e.g. t-statistic-like) trend signals.
- **Timeframes / holding:** Monthly / daily vol estimates
- **Suitability:** FX — Futures incl. FX. Commodities — Futures incl. commodities. BTC — Not studied.
- **Cost sensitivity:** Continuous signals trade more gradually.
- **Evidence type:** Peer-reviewed (book chapter) / SSRN; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified in Gate 1.
- **Failure modes:** Estimator choice can be overfit.
- **Provisional score:** 64/100 (evidence 13, robustness_oos 11, risk_adjusted 8, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 7, simplicity 3)

#### T05 — EWMAC (exponentially weighted moving-average crossover) trend

- **Source:** [Robert Carver, 'Systematic Trading' (2015) and pysystemtrade open-source framework](https://qoppac.blogspot.com/search/label/Trend%20following) (2015)
- **Core hypothesis:** Fast-minus-slow EWMA of price, normalised by volatility, gives a continuous trend forecast.
- **Mechanism:** Multiple EWMAC speeds combined with forecast weights and diversification multiplier; vol-targeted position sizing.
- **Timeframes / holding:** Daily; speeds from ~2/8 to 64/256 days
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Slower variants low turnover; Carver stresses cost as a design constraint (practitioner).
- **Evidence type:** Practitioner; **grade:** C; **UNVERIFIED**
- **Reported metrics:** None independently verified.
- **Failure modes:** Whipsaw; parameter proliferation.
- **Provisional score:** 62/100 (evidence 10, robustness_oos 10, risk_adjusted 8, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 8, simplicity 4)

#### T06 — Moving-average and trading-range break rules

- **Source:** [Brock, Lakonishok & LeBaron, 'Simple Technical Trading Rules and the Stochastic Properties of Stock Returns', Journal of Finance 47(5)](https://dx.doi.org/10.1111/j.1540-6261.1992.tb04681.x) (1992)
- **Core hypothesis:** MA crossovers and trading-range breakouts carry information.
- **Mechanism:** Buy/sell when short MA crosses long MA, or price breaks recent high/low range.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Not original sample (Dow Jones). Commodities — Not original sample. BTC — Not original sample.
- **Cost sensitivity:** Moderate to high depending on MA length.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified in Gate 1.
- **Failure modes:** Data snooping (see T07); equity-index origin.
- **Provisional score:** 59/100 (evidence 13, robustness_oos 9, risk_adjusted 7, cross_market 5, cost_resilience 6, regime_adaptability 5, feasibility 9, simplicity 5)

#### T07 — Data-snooping-adjusted technical rules

- **Source:** [Sullivan, Timmermann & White, 'Data-Snooping, Technical Trading Rule Performance, and the Bootstrap', Journal of Finance](https://scite.ai/reports/data-snooping-technical-trading-rule-performance-v0GdR4) (1999)
- **Core hypothesis:** Best technical rule performance must be judged against the universe of rules searched.
- **Mechanism:** White's Reality Check bootstrap over ~7,800 rules.
- **Timeframes / holding:** Daily
- **Suitability:** FX — n/a Commodities — n/a BTC — n/a
- **Cost sensitivity:** n/a
- **Evidence type:** Peer-reviewed; **grade:** A (as methodology); **UNVERIFIED**
- **Reported metrics:** Not verified in Gate 1.
- **Failure modes:** n/a
- **Provisional score:** 59/100 (evidence 15, robustness_oos 12, risk_adjusted 5, cross_market 6, cost_resilience 5, regime_adaptability 4, feasibility 8, simplicity 4)
- **Notes:** Methodology reference for Gate 3 multiple-testing control.

#### T08 — Donchian channel breakout (Turtle-style)

- **Source:** [Donchian channel rules; Turtle Traders (Dennis/Eckhardt, 1983) practitioner tradition; formalised for crypto by Zarattini, Pagani & Barbon (2025)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5209907) (1983 / 2025)
- **Core hypothesis:** A close beyond the N-day high/low signals a new trend.
- **Mechanism:** Enter on break of N-day high/low; exit on opposite M-day channel; ATR-based sizing and stops in Turtle rules.
- **Timeframes / holding:** Daily; 20/55-day classic
- **Suitability:** FX — Applicable. Commodities — Applicable; Turtle origin in commodities. BTC — Tested in crypto trend paper.
- **Cost sensitivity:** Low to moderate turnover.
- **Evidence type:** Practitioner (classic); SSRN working paper (crypto); **grade:** C; **UNVERIFIED**
- **Reported metrics:** Classic Turtle results not verified. Crypto ensemble: see T09.
- **Failure modes:** False breakouts in ranges; gap risk.
- **Provisional score:** 60/100 (evidence 9, robustness_oos 9, risk_adjusted 7, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 8, simplicity 5)

#### T09 — Donchian ensemble trend model for Bitcoin and crypto

- **Source:** [Zarattini, Pagani & Barbon, 'Catching Crypto Trends: A Tactical Approach for Bitcoin and Altcoins', SSRN / Swiss Finance Institute RP 25-80](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5209907) (2025)
- **Core hypothesis:** Trend-following models from traditional markets transfer to crypto.
- **Mechanism:** Ensemble of Donchian-channel models with different lookbacks; volatility-based allocation; rotational top-20 crypto portfolio.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Not studied. Commodities — Not studied. BTC — Directly studied (Bitcoin and altcoins).
- **Cost sensitivity:** Net-of-fees results reported by authors.
- **Evidence type:** Practitioner / working paper (not peer-reviewed); **grade:** C+; **UNVERIFIED**
- **Reported metrics:** Authors' site: Sharpe ratio above 1.5; annualised alpha 10.8% relative to Bitcoin (portfolio context; long-biased).
- **Failure modes:** Crypto regime change; long-only bias vs buy-and-hold; BTC min-lot constraint on $500.
- **Provisional score:** 54/100 (evidence 10, robustness_oos 9, risk_adjusted 9, cross_market 4, cost_resilience 7, regime_adaptability 6, feasibility 5, simplicity 4)

#### T10 — Multi-speed trend with volatility scaling (institutional CTA style)

- **Source:** [Man AHL / AQR trend-following research tradition (institutional)](https://www.man.com/insights/the-impact-of-volatility-targeting) (n.d.)
- **Core hypothesis:** Diversified trend across speeds and markets harvests a persistent premium.
- **Mechanism:** Blend of trend speeds, risk parity across instruments, portfolio vol target.
- **Timeframes / holding:** Daily to monthly
- **Suitability:** FX — Included by CTAs. Commodities — Included by CTAs. BTC — Sometimes included.
- **Cost sensitivity:** Low to moderate.
- **Evidence type:** Institutional; **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified in Gate 1.
- **Failure modes:** Trend droughts (e.g. multi-year flat periods).
- **Provisional score:** 60/100 (evidence 11, robustness_oos 10, risk_adjusted 8, cross_market 9, cost_resilience 8, regime_adaptability 6, feasibility 5, simplicity 3)
- **Notes:** Breadth requirement conflicts with 4-position cap.

#### T11 — Dual moving-average crossover (single market)

- **Source:** [Classic technical rule; covered by Brock et al. (1992)](https://dx.doi.org/10.1111/j.1540-6261.1992.tb04681.x) (1992)
- **Core hypothesis:** Short MA crossing long MA marks trend change.
- **Mechanism:** Long when fast MA > slow MA, short/flat otherwise.
- **Timeframes / holding:** Any
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Depends on speed; fast versions costly.
- **Evidence type:** Peer-reviewed (as part of rule sets); **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Whipsaw; lag.
- **Provisional score:** 57/100 (evidence 10, robustness_oos 8, risk_adjusted 6, cross_market 8, cost_resilience 6, regime_adaptability 5, feasibility 9, simplicity 5)

#### T12 — Trend + carry combination

- **Source:** [Institutional managed-futures practice (AQR, Man); related to Koijen et al. carry research (not retrieved in Gate 1)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2993026) (n.d.)
- **Core hypothesis:** Carry and trend are partly complementary return sources.
- **Mechanism:** Combine trend signal with carry (rate differential / roll yield) signal.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Carry = interest differential. Commodities — Carry = futures roll yield; MT5 CFDs embed swaps. BTC — Funding differs on MT5 crypto CFDs.
- **Cost sensitivity:** Low turnover.
- **Evidence type:** Institutional / unverified; **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Carry crashes coincide with risk-off.
- **Provisional score:** 55/100 (evidence 9, robustness_oos 8, risk_adjusted 7, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 6, simplicity 3)

### Momentum / FX factors

#### M01 — Cross-sectional equity momentum

- **Source:** [Jegadeesh & Titman (1993), Journal of Finance (canonical; not directly retrieved in Gate 1 searches)](https://doi.org/10.1111/jofi.12021) (1993)
- **Core hypothesis:** Past 3-12 month winners outperform losers.
- **Mechanism:** Rank assets; long top, short bottom; hold 3-12 months.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Not equities. Commodities — Not equities. BTC — Cross-section of coins studied by Liu et al.
- **Cost sensitivity:** Moderate turnover.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified in Gate 1.
- **Failure modes:** Momentum crashes.
- **Provisional score:** 60/100 (evidence 15, robustness_oos 12, risk_adjusted 9, cross_market 5, cost_resilience 6, regime_adaptability 5, feasibility 4, simplicity 4)
- **Notes:** Needs a broad cross-section; 4-position cap limits it.

#### M02 — Currency cross-sectional momentum

- **Source:** [Menkhoff, Sarno, Schmeling & Schrimpf, 'Currency momentum strategies', Journal of Financial Economics 106(3)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1988679) (2012)
- **Core hypothesis:** Currencies with high past returns outperform those with low past returns.
- **Mechanism:** Sort currencies on formation-period returns; long winners, short losers; hold ~1 month.
- **Timeframes / holding:** 1-12 month formation; ~1 month holding
- **Suitability:** FX — Directly studied. Commodities — n/a BTC — n/a
- **Cost sensitivity:** Concentrated in smaller/less liquid currencies; costs materially reduce returns (paper discusses transaction costs).
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified numerically in Gate 1.
- **Failure modes:** Liquidity-driven; crash risk; weaker in majors.
- **Provisional score:** 58/100 (evidence 15, robustness_oos 12, risk_adjusted 9, cross_market 4, cost_resilience 5, regime_adaptability 5, feasibility 4, simplicity 4)

#### M03 — FX carry (dollar and carry factors)

- **Source:** [Lustig, Roussanov & Verdelhan, 'Common Risk Factors in Currency Markets', Review of Financial Studies 24(11)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1139447) (2011)
- **Core hypothesis:** High-interest-rate currencies earn premia over low-interest-rate currencies; carry is compensation for risk.
- **Mechanism:** Sort currencies by forward discount/interest differential; long high-yield, short low-yield.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Directly studied. Commodities — n/a BTC — n/a
- **Cost sensitivity:** Low turnover; swap/rollover on MT5 is the carry itself.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified numerically in Gate 1.
- **Failure modes:** Crash risk in risk-off episodes; negative skew.
- **Provisional score:** 62/100 (evidence 16, robustness_oos 12, risk_adjusted 8, cross_market 4, cost_resilience 8, regime_adaptability 5, feasibility 5, simplicity 4)

#### M04 — Value and momentum everywhere

- **Source:** [Asness, Moskowitz & Pedersen, 'Value and Momentum Everywhere', Journal of Finance 68(3)](https://doi.org/10.1111/jofi.12021) (2013)
- **Core hypothesis:** Value and momentum premia exist across asset classes and are negatively correlated.
- **Mechanism:** Cross-sectional value and momentum portfolios per asset class; 50/50 combination.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — FX value and momentum included. Commodities — Commodity momentum included. BTC — Not in sample.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Peer-reviewed; **grade:** A; **UNVERIFIED**
- **Reported metrics:** Not verified numerically in Gate 1.
- **Failure modes:** Cross-sectional breadth needed.
- **Provisional score:** 69/100 (evidence 17, robustness_oos 14, risk_adjusted 10, cross_market 8, cost_resilience 6, regime_adaptability 6, feasibility 4, simplicity 4)

#### M05 — FX value (PPP / real exchange rate reversion)

- **Source:** [Value component in Asness, Moskowitz & Pedersen (2013); FX value literature](https://doi.org/10.1111/jofi.12021) (2013)
- **Core hypothesis:** Currencies cheap vs PPP/real fair value appreciate over long horizons.
- **Mechanism:** Long undervalued, short overvalued currencies by real exchange rate deviation.
- **Timeframes / holding:** Multi-year reversion; monthly rebalance
- **Suitability:** FX — Directly applicable. Commodities — n/a BTC — n/a
- **Cost sensitivity:** Very low turnover.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Very slow; long deviations.
- **Provisional score:** 58/100 (evidence 13, robustness_oos 11, risk_adjusted 7, cross_market 4, cost_resilience 9, regime_adaptability 5, feasibility 5, simplicity 4)
- **Notes:** Holding periods far beyond typical MT5 trade horizons.

#### M06 — Cryptocurrency momentum and risk factors

- **Source:** [Liu, Tsyvinski & Wu, 'Common Risk Factors in Cryptocurrency', Journal of Finance 77(2)](https://doi.org/10.1111/jofi.13119) (2022)
- **Core hypothesis:** Crypto returns are explained by market, size and momentum factors.
- **Mechanism:** Cross-sectional sorts of coins on size and momentum.
- **Timeframes / holding:** Weekly
- **Suitability:** FX — n/a Commodities — n/a BTC — Cross-section of coins; single-BTC use limited.
- **Cost sensitivity:** High turnover at weekly frequency.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified numerically in Gate 1.
- **Failure modes:** Cross-section required; BTC-only universe cannot run cross-sectional sorts.
- **Provisional score:** 54/100 (evidence 15, robustness_oos 11, risk_adjusted 8, cross_market 3, cost_resilience 5, regime_adaptability 5, feasibility 3, simplicity 4)

#### M07 — Momentum crashes and crash risk

- **Source:** [Daniel & Moskowitz, 'Momentum crashes', Journal of Financial Economics 122(2)](https://www.sciencedirect.com/science/article/pii/S0304405X16301490) (2016)
- **Core hypothesis:** Momentum suffers infrequent, severe crashes in panic states after market declines.
- **Mechanism:** Diagnostic; motivates dynamic weighting.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Relevant to FX momentum. Commodities — Relevant. BTC — Relevant.
- **Cost sensitivity:** n/a
- **Evidence type:** Peer-reviewed; **grade:** A; **UNVERIFIED**
- **Reported metrics:** Not verified numerically.
- **Failure modes:** Crash timing hard to predict.
- **Provisional score:** 66/100 (evidence 16, robustness_oos 12, risk_adjusted 7, cross_market 8, cost_resilience 6, regime_adaptability 6, feasibility 7, simplicity 4)

#### M08 — Volatility-scaled momentum ('Momentum has its moments')

- **Source:** [Barroso & Santa-Clara, 'Momentum has its moments', Journal of Financial Economics 116(1)](https://doi.org/10.1016/j.jfineco.2014.11.010) (2015)
- **Core hypothesis:** Scaling momentum by its own recent realised volatility reduces crash risk.
- **Mechanism:** Scale momentum exposure to a constant volatility target.
- **Timeframes / holding:** Monthly; 6-month vol estimate
- **Suitability:** FX — Not original sample (equities). Commodities — Not original. BTC — Not original.
- **Cost sensitivity:** Scaling adds turnover.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Replication (Hofer, not peer-reviewed) reproduced 4 of 4 comparisons.
- **Failure modes:** Vol estimate lag.
- **Provisional score:** 66/100 (evidence 15, robustness_oos 12, risk_adjusted 9, cross_market 6, cost_resilience 6, regime_adaptability 7, feasibility 7, simplicity 4)

#### M09 — Commodity futures risk premia (basis, momentum)

- **Source:** [Szymanowska, de Roon, Nijman & van den Goorbergh, 'An Anatomy of Commodity Futures Risk Premia', Journal of Finance 69(1)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1343809) (2014)
- **Core hypothesis:** Commodity premia split into spot and term (basis) components.
- **Mechanism:** Sort commodity futures on basis/momentum; long-short.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — n/a Commodities — Directly studied. BTC — n/a
- **Cost sensitivity:** Low to moderate.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Requires futures curve; MT5 CFDs obscure term structure.
- **Provisional score:** 56/100 (evidence 14, robustness_oos 11, risk_adjusted 8, cross_market 4, cost_resilience 7, regime_adaptability 5, feasibility 4, simplicity 3)

#### M10 — Combining mean reversion and momentum in FX

- **Source:** [QuantConnect Strategy Library, 'Combining Mean Reversion and Momentum in Forex Market'](https://github.com/QuantConnect/Tutorials/blob/master/04%20Strategy%20Library/02%20Combining%20Mean%20Reversion%20and%20Momentum%20in%20Forex%20Market/03%20Method.html) (n.d.)
- **Core hypothesis:** FX momentum and reversion signals can be combined.
- **Mechanism:** Tutorial implementation combining signals across currency pairs.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Directly. Commodities — n/a BTC — n/a
- **Cost sensitivity:** Moderate.
- **Evidence type:** Practitioner (tutorial); **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Tutorial, not validated research.
- **Provisional score:** 35/100 (evidence 5, robustness_oos 4, risk_adjusted 4, cross_market 3, cost_resilience 5, regime_adaptability 5, feasibility 6, simplicity 3)

#### M11 — Factor timing with valuation and momentum

- **Source:** [Research Affiliates, 'Factor timing: keep it simple'](https://loved-novelty-f15595edb6.media.strapiapp.com/828_factor_timing_keep_it_simple_3d0bfa53a1.pdf) (n.d.)
- **Core hypothesis:** Factor valuation and momentum help time factor exposure.
- **Mechanism:** Tilt to factors with favourable valuation and momentum.
- **Timeframes / holding:** Monthly+
- **Suitability:** FX — Indirect. Commodities — Indirect. BTC — Indirect.
- **Cost sensitivity:** Low.
- **Evidence type:** Institutional; **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Weak timing signals.
- **Provisional score:** 45/100 (evidence 9, robustness_oos 7, risk_adjusted 5, cross_market 4, cost_resilience 7, regime_adaptability 6, feasibility 4, simplicity 3)

### Mean reversion / pairs

#### R01 — Distance-method pairs trading

- **Source:** [Gatev, Goetzmann & Rouwenhorst, 'Pairs Trading: Performance of a Relative-Value Arbitrage Rule', Review of Financial Studies 19(3)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=141615) (2006)
- **Core hypothesis:** Pairs with historically similar prices converge after diverging.
- **Mechanism:** Formation: pick pairs by minimum sum of squared deviations of normalised prices; trade when spread diverges by 2 historical std devs; exit on convergence.
- **Timeframes / holding:** Daily; 12-month formation, 6-month trading
- **Suitability:** FX — Possible on correlated pairs (e.g. AUD/NZD) - untested here. Commodities — Gold-silver analogue. BTC — Limited (single asset).
- **Cost sensitivity:** Two legs double costs.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Secondary source: ~11% a year on US stocks 1962-2002 (paperswithbacktest summary of the paper).
- **Failure modes:** Divergence without convergence; decay over time; shorting costs.
- **Provisional score:** 55/100 (evidence 15, robustness_oos 10, risk_adjusted 8, cross_market 5, cost_resilience 4, regime_adaptability 5, feasibility 4, simplicity 4)

#### R02 — Pairs trading decay

- **Source:** [Do & Faff, 'Does Simple Pairs Trading Still Work?', Financial Analysts Journal 66(4)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1656954) (2010)
- **Core hypothesis:** Pairs profitability declines over time but persists in turbulent periods.
- **Mechanism:** Replication/extension of Gatev et al.
- **Timeframes / holding:** Daily
- **Suitability:** FX — n/a Commodities — n/a BTC — n/a
- **Cost sensitivity:** High sensitivity.
- **Evidence type:** Peer-reviewed; **grade:** A-
- **Reported metrics:** Confirms continuing downward trend in profitability; strong during prolonged turbulence (abstract).
- **Failure modes:** Decay.
- **Provisional score:** 52/100 (evidence 15, robustness_oos 9, risk_adjusted 6, cross_market 5, cost_resilience 4, regime_adaptability 5, feasibility 4, simplicity 4)

#### R03 — Recent sector-ETF pairs replication

- **Source:** [Papers With Backtest, 'Statistical Arbitrage: What Pairs Trading Still Pays, on 27 Years of ETFs'](https://paperswithbacktest.com/strategies/statistical-arbitrage) (2026)
- **Core hypothesis:** Tests whether plain pairs trading still pays after costs.
- **Mechanism:** 60-day z-score of log ratio; enter |z|>2; exit |z|<0.5 or 60 days; 5 bp per leg each way.
- **Timeframes / holding:** Daily
- **Suitability:** FX — n/a Commodities — n/a BTC — n/a
- **Cost sensitivity:** Very high: costs cut Sharpe from 0.27 to 0.13.
- **Evidence type:** Practitioner (third-party replication); **grade:** C
- **Reported metrics:** 36 sector-ETF pairs 1999-2026: 0.91%/yr, Sharpe 0.13; 2000-2009 3.63%/yr; 2010-2019 -0.50%/yr; 2020-2026 -1.31%/yr.
- **Failure modes:** Decay; costs.
- **Provisional score:** 33/100 (evidence 8, robustness_oos 5, risk_adjusted 3, cross_market 3, cost_resilience 2, regime_adaptability 4, feasibility 4, simplicity 4)

#### R04 — Cointegration pairs

- **Source:** [Rad, Low & Faff, 'The profitability of pairs trading strategies: distance, cointegration and copula methods', Quantitative Finance 16(10)](https://www.tandfonline.com/doi/full/10.1080/14697688.2016.1164337) (2016)
- **Core hypothesis:** Cointegrated pairs have a stationary spread suitable for trading.
- **Mechanism:** Estimate hedge ratio; trade z-score of cointegration residual.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Possible. Commodities — Gold-silver. BTC — Limited.
- **Cost sensitivity:** Two legs.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Cointegration breakdown; hedge-ratio instability.
- **Provisional score:** 49/100 (evidence 13, robustness_oos 9, risk_adjusted 6, cross_market 5, cost_resilience 4, regime_adaptability 5, feasibility 4, simplicity 3)

#### R05 — Copula pairs trading

- **Source:** [Rad, Low & Faff (2016), as above](https://www.tandfonline.com/doi/full/10.1080/14697688.2016.1164337) (2016)
- **Core hypothesis:** Copulas capture non-linear dependence between paired assets.
- **Mechanism:** Trade on conditional probabilities from fitted copula.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Possible. Commodities — Possible. BTC — Limited.
- **Cost sensitivity:** Two legs.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Model complexity; estimation error.
- **Provisional score:** 45/100 (evidence 12, robustness_oos 8, risk_adjusted 6, cross_market 5, cost_resilience 4, regime_adaptability 5, feasibility 3, simplicity 2)

#### R06 — Ornstein-Uhlenbeck residual statistical arbitrage

- **Source:** [Avellaneda & Lee, 'Statistical arbitrage in the US equities market', Quantitative Finance 10(7)](https://www.tandfonline.com/doi/full/10.1080/14697680903124632) (2010)
- **Core hypothesis:** Residuals vs factors follow mean-reverting OU processes.
- **Mechanism:** Model residual as OU; trade s-score extremes.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Adaptation to FX untested here. Commodities — Untested here. BTC — Untested here.
- **Cost sensitivity:** High turnover.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Equity-specific factors; costs.
- **Provisional score:** 45/100 (evidence 13, robustness_oos 9, risk_adjusted 7, cross_market 3, cost_resilience 3, regime_adaptability 5, feasibility 3, simplicity 2)

#### R07 — Gold-silver long-run relationship / ratio reversion

- **Source:** [Baur & Tran, 'The long-run relationship of gold and silver and the influence of bubbles and financial crises', Empirical Economics 47(4)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2016631) (2014)
- **Core hypothesis:** Gold and silver share a long-run relationship that shifts with bubbles and crises.
- **Mechanism:** Cointegration analysis; ratio deviations as relative-value signal.
- **Timeframes / holding:** Long-run; daily data
- **Suitability:** FX — n/a Commodities — Directly studied (XAU, XAG). BTC — n/a
- **Cost sensitivity:** Two legs; both legs constrained by min lot on $500.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Relationship breaks in crises; both legs exceed 1% risk at min lot.
- **Provisional score:** 44/100 (evidence 13, robustness_oos 9, risk_adjusted 6, cross_market 3, cost_resilience 5, regime_adaptability 4, feasibility 1, simplicity 3)

#### R08 — Short-horizon reversal

- **Source:** [Short-term reversal literature (e.g. Lehmann 1990; Jegadeesh 1990) - not directly retrieved](https://www.quantconnect.com/learning/articles/investment-strategy-library) (1990)
- **Core hypothesis:** Very short-term returns reverse due to liquidity provision.
- **Mechanism:** Buy recent losers, sell recent winners over days/weeks.
- **Timeframes / holding:** Days to weeks
- **Suitability:** FX — Mixed evidence in FX. Commodities — Mixed. BTC — Mixed.
- **Cost sensitivity:** Very high turnover.
- **Evidence type:** Peer-reviewed (equities); **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Costs erase edge; trend regimes.
- **Provisional score:** 44/100 (evidence 10, robustness_oos 7, risk_adjusted 5, cross_market 5, cost_resilience 2, regime_adaptability 4, feasibility 6, simplicity 5)

#### R09 — Bollinger-band / z-score single-asset reversion

- **Source:** [Practitioner technical analysis; no primary academic source retrieved](https://www.quantconnect.com/learning/articles/investment-strategy-library) (n.d.)
- **Core hypothesis:** Price far from its moving average tends to revert.
- **Mechanism:** Enter against move beyond k std devs; exit at mean.
- **Timeframes / holding:** Intraday to daily
- **Suitability:** FX — Commonly used. Commodities — Commonly used. BTC — Commonly used.
- **Cost sensitivity:** High turnover.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Trends run over bands.
- **Provisional score:** 38/100 (evidence 4, robustness_oos 4, risk_adjusted 4, cross_market 7, cost_resilience 3, regime_adaptability 3, feasibility 8, simplicity 5)

#### R10 — RSI / oscillator mean reversion

- **Source:** [Practitioner technical analysis (Wilder RSI)](https://www.quantconnect.com/learning/articles/investment-strategy-library) (1978)
- **Core hypothesis:** Overbought/oversold oscillator extremes revert.
- **Mechanism:** Enter on RSI threshold cross; exit on neutral.
- **Timeframes / holding:** Intraday to daily
- **Suitability:** FX — Common. Commodities — Common. BTC — Common.
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Trends.
- **Provisional score:** 35/100 (evidence 3, robustness_oos 3, risk_adjusted 3, cross_market 7, cost_resilience 3, regime_adaptability 3, feasibility 8, simplicity 5)

#### R11 — FX intraday seasonality around fixings

- **Source:** [Krohn, Mueller & Whelan, 'Foreign Exchange Fixings and Returns around the Clock', Journal of Finance 79(1)](https://econpapers.repec.org/RePEc:bla:jfinan:v:79:y:2024:i:1:p:541-578) (2024)
- **Core hypothesis:** FX returns show systematic intraday patterns linked to benchmark fixings.
- **Mechanism:** Time-of-day long/short patterns around WMR fixings.
- **Timeframes / holding:** Intraday (hours)
- **Suitability:** FX — Directly studied. Commodities — n/a BTC — n/a
- **Cost sensitivity:** High: intraday turnover, spread-sensitive.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified numerically.
- **Failure modes:** Pattern may be arbitraged; broker pricing around rollover.
- **Provisional score:** 51/100 (evidence 14, robustness_oos 10, risk_adjusted 7, cross_market 3, cost_resilience 3, regime_adaptability 4, feasibility 6, simplicity 4)

#### R12 — VWAP mean reversion (intraday)

- **Source:** [Practitioner; Puravida Edge comparison mentions VWAP reversion](https://puravidaedge.com/blog/ict-concepts-systematically-tested) (2026)
- **Core hypothesis:** Intraday price reverts to VWAP on non-trend days.
- **Mechanism:** Fade deviations from VWAP; exit at VWAP.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Possible. Commodities — Possible. BTC — Possible (24/7 VWAP definition).
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner; **grade:** D; **UNVERIFIED**
- **Reported metrics:** Puravida: standard VWAP reversion win rate 65-75%; trend days produce few large losses (practitioner, unverified).
- **Failure modes:** Trend days.
- **Provisional score:** 34/100 (evidence 4, robustness_oos 3, risk_adjusted 4, cross_market 6, cost_resilience 3, regime_adaptability 3, feasibility 7, simplicity 4)

### Breakout / volatility expansion

#### B01 — Opening range breakout (stocks in play)

- **Source:** [Zarattini, Barbon & Aziz, 'A Profitable Day Trading Strategy For The U.S. Equity Market', SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284) (2024)
- **Core hypothesis:** Breakouts from the opening range on high-relative-volume stocks continue intraday.
- **Mechanism:** Trade break of first 5-minute range on stocks with abnormal opening activity; stop at opposite side; exit end of day.
- **Timeframes / holding:** Intraday (5-min)
- **Suitability:** FX — FX has no opening session in the same sense. Commodities — Session opens exist. BTC — 24/7, no open.
- **Cost sensitivity:** High intraday turnover.
- **Evidence type:** Practitioner / working paper; **grade:** C; **UNVERIFIED**
- **Reported metrics:** Abstract: significant benefit limiting day trading to stocks in play (details not verified).
- **Failure modes:** Equity-specific universe selection; not transferable directly.
- **Provisional score:** 42/100 (evidence 8, robustness_oos 7, risk_adjusted 7, cross_market 2, cost_resilience 4, regime_adaptability 5, feasibility 5, simplicity 4)

#### B02 — Volatility-contraction breakout (squeeze)

- **Source:** [Practitioner (e.g. Bollinger squeeze, Keltner)](https://www.quantconnect.com/learning/articles/investment-strategy-library) (n.d.)
- **Core hypothesis:** Low-volatility compressions precede volatility expansions and directional moves.
- **Mechanism:** Detect band contraction; enter on breakout of range.
- **Timeframes / holding:** Intraday to daily
- **Suitability:** FX — Common. Commodities — Common. BTC — Common.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** False breakouts.
- **Provisional score:** 40/100 (evidence 3, robustness_oos 3, risk_adjusted 4, cross_market 7, cost_resilience 5, regime_adaptability 6, feasibility 8, simplicity 4)

#### B03 — ATR / volatility breakout (open +/- k*ATR)

- **Source:** [Practitioner volatility breakout rules](https://www.quantconnect.com/learning/articles/investment-strategy-library) (n.d.)
- **Core hypothesis:** Move of k ATRs from open signals directional expansion.
- **Mechanism:** Enter when price moves k*ATR from session open.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Common. Commodities — Common. BTC — Common.
- **Cost sensitivity:** Moderate to high.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Whipsaw; spread.
- **Provisional score:** 40/100 (evidence 3, robustness_oos 3, risk_adjusted 4, cross_market 7, cost_resilience 5, regime_adaptability 6, feasibility 8, simplicity 4)

#### B04 — Inside-bar / NR7 narrow-range breakout

- **Source:** [Practitioner (Crabel)](https://www.quantconnect.com/learning/articles/investment-strategy-library) (1990)
- **Core hypothesis:** Narrow-range bars precede expansion.
- **Mechanism:** Place stop orders beyond narrow-range bar.
- **Timeframes / holding:** Daily / intraday
- **Suitability:** FX — Common. Commodities — Common. BTC — Common.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** False breaks.
- **Provisional score:** 39/100 (evidence 3, robustness_oos 3, risk_adjusted 3, cross_market 7, cost_resilience 5, regime_adaptability 5, feasibility 8, simplicity 5)

#### B05 — Trading-range breakout (channel)

- **Source:** [Brock, Lakonishok & LeBaron (1992) trading-range break rules](https://dx.doi.org/10.1111/j.1540-6261.1992.tb04681.x) (1992)
- **Core hypothesis:** Break of recent high/low continues.
- **Mechanism:** Buy when price exceeds prior N-day high.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Peer-reviewed (equity index); **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** False breaks; data snooping.
- **Provisional score:** 57/100 (evidence 12, robustness_oos 8, risk_adjusted 6, cross_market 7, cost_resilience 6, regime_adaptability 5, feasibility 8, simplicity 5)

### Market structure / price action

#### S01 — Support and resistance levels in FX

- **Source:** [Osler, 'Support for Resistance: Technical Analysis and Intraday Exchange Rates', FRBNY Economic Policy Review 6(2)](https://www.newyorkfed.org/research/epr/00v06n2/0007osle.html) (2000)
- **Core hypothesis:** Published support/resistance levels predict intraday trend interruptions in FX.
- **Mechanism:** Evaluate published S/R levels against random levels.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Directly studied. Commodities — Not studied. BTC — Not studied.
- **Cost sensitivity:** n/a
- **Evidence type:** Institutional (NY Fed) / peer-reviewed outlet; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified numerically in Gate 1.
- **Failure modes:** Levels published by firms; selection.
- **Provisional score:** 51/100 (evidence 12, robustness_oos 9, risk_adjusted 6, cross_market 3, cost_resilience 5, regime_adaptability 5, feasibility 7, simplicity 4)

#### S02 — Order clustering explanation of S/R and breakouts

- **Source:** [Osler, 'Currency Orders and Exchange Rate Dynamics: An Explanation for the Predictive Success of Technical Analysis', Journal of Finance 58(5)](https://onlinelibrary.wiley.com/doi/10.1111/1540-6261.00588) (2003)
- **Core hypothesis:** Stop-loss orders cluster beyond S/R levels (causing breakouts/trends) and take-profit orders cluster at round numbers (causing reversals).
- **Mechanism:** Microstructure explanation; informs level-based rules.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Directly studied. Commodities — n/a BTC — n/a
- **Cost sensitivity:** n/a
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified numerically.
- **Failure modes:** Explanatory, not a standalone strategy.
- **Provisional score:** 53/100 (evidence 15, robustness_oos 10, risk_adjusted 5, cross_market 3, cost_resilience 5, regime_adaptability 5, feasibility 6, simplicity 4)

#### S03 — Algorithmic chart patterns

- **Source:** [Lo, Mamaysky & Wang, 'Foundations of Technical Analysis', Journal of Finance 55(4)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=228099) (2000)
- **Core hypothesis:** Some chart patterns carry incremental information about return distributions.
- **Mechanism:** Kernel-regression pattern detection; compare conditional distributions.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Not original. Commodities — Not original. BTC — Not original.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Information content is not the same as tradable profit after costs.
- **Provisional score:** 45/100 (evidence 13, robustness_oos 8, risk_adjusted 5, cross_market 4, cost_resilience 4, regime_adaptability 4, feasibility 5, simplicity 2)

#### S04 — Fair value gap (FVG) retest

- **Source:** [ICT/SMC practitioner concept; tests: Tickfloor (2026), Tangirala SSRN (2026), Puravida Edge (2026)](https://tickfloor.com/research/claims/ict-smart-money-concepts) (2026)
- **Core hypothesis:** Price returns to fill imbalances (3-candle gaps) and continues.
- **Mechanism:** Trade first return into FVG in trend direction; fixed R target.
- **Timeframes / holding:** Intraday (1h tested) to daily
- **Suitability:** FX — Tickfloor silver-bullet page: no rule passed on two FX pairs (per Tickfloor). Commodities — Puravida: FVG weakest on gold. BTC — Tickfloor crypto test negative.
- **Cost sensitivity:** High intraday turnover.
- **Evidence type:** Practitioner tests (none peer-reviewed); **grade:** D
- **Reported metrics:** Tickfloor 8 crypto pairs 2017-2025, 1h: FVG retest -105.4 pts/yr vs benchmark, 13,429 trades. Tangirala: none of 44 SMC detectors beat random entry on S&P 500 daily 2010-2026. Puravida: FVG profit factor 1.45 on MNQ (218 trades), small edge.
- **Failure modes:** Subjective definitions; lookahead in labelling; long-bias mistaken for edge.
- **Provisional score:** 31/100 (evidence 4, robustness_oos 3, risk_adjusted 3, cross_market 5, cost_resilience 3, regime_adaptability 3, feasibility 7, simplicity 3)
- **Notes:** Evidence mixed-to-negative; flag weak evidence.

#### S05 — Order blocks

- **Source:** [ICT/SMC concept; tests: Markus (2026), Tickfloor (2026), Puravida Edge (2026)](https://tradermarkus.com/order-block/) (2026)
- **Core hypothesis:** Institutions defend the last opposing candle before an impulse move.
- **Mechanism:** Trade first retest of order-block zone.
- **Timeframes / holding:** Intraday to daily
- **Suitability:** FX — Not directly tested in retrieved sources. Commodities — Puravida includes gold. BTC — Markus: BTC bullish blocks -0.10R/trade.
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner tests; **grade:** D
- **Reported metrics:** Markus 2,812 order blocks (S&P 500, BTC, 9 stocks): no better than placebo candles; largest gap p=0.295 by shuffle. Tickfloor: OB retest -99.9 pts/yr vs benchmark. Puravida: OB long PF 1.21 (marginal).
- **Failure modes:** Definition variance; placebo-equivalent.
- **Provisional score:** 28/100 (evidence 3, robustness_oos 2, risk_adjusted 2, cross_market 5, cost_resilience 3, regime_adaptability 3, feasibility 7, simplicity 3)

#### S06 — Liquidity sweeps (stop hunts)

- **Source:** [ICT/SMC concept; Tickfloor, Tangirala, Puravida tests; related microstructure: Osler (2003)](https://tickfloor.com/research/claims/ict-smart-money-concepts) (2026)
- **Core hypothesis:** Price sweeps prior highs/lows to trigger stops, then reverses.
- **Mechanism:** Fade sweep of prior day high/low.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Osler documents stop clustering beyond levels in FX (mechanism, not profitability). Commodities — n/a BTC — Tickfloor negative.
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner tests; **grade:** D+
- **Reported metrics:** Tickfloor: liquidity sweep fade -134.3 pts/yr vs benchmark, 14,402 trades. Tangirala: sweep detectors best-measured, but a 30-50 bp edge cannot be ruled out. Puravida: sweep reversal PF 1.32 over 2,000+ trades.
- **Failure modes:** Mixed; definition-dependent.
- **Provisional score:** 31/100 (evidence 4, robustness_oos 3, risk_adjusted 3, cross_market 5, cost_resilience 3, regime_adaptability 3, feasibility 7, simplicity 3)

#### S07 — Break of structure / change of character

- **Source:** [ICT/SMC concept; Tickfloor test](https://tickfloor.com/research/claims/ict-smart-money-concepts) (2026)
- **Core hypothesis:** Higher highs/lows (or lower) confirm trend continuation.
- **Mechanism:** Enter with trend after structure break.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — n/a Commodities — n/a BTC — Tickfloor negative.
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner test; **grade:** D
- **Reported metrics:** Tickfloor: break of structure -163.0 pts/yr vs benchmark, 33,501 trades.
- **Failure modes:** Essentially a relabelled trend rule with more discretion.
- **Provisional score:** 29/100 (evidence 3, robustness_oos 2, risk_adjusted 2, cross_market 5, cost_resilience 3, regime_adaptability 4, feasibility 7, simplicity 3)

#### S08 — ICT Silver Bullet / kill zones / OTE

- **Source:** [ICT practitioner concepts; Tickfloor linked tests](https://tickfloor.com/research/claims/ict-smart-money-concepts) (2026)
- **Core hypothesis:** Specific time windows and Fibonacci retracement entries offer high-probability trades.
- **Mechanism:** Time-window entries with OTE retracement.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — Tickfloor: no rule passed on two FX pairs. Commodities — n/a BTC — Tickfloor: coded 62% OTE entry on crypto lost money.
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner test / none; **grade:** E; **UNVERIFIED**
- **Reported metrics:** See failure notes.
- **Failure modes:** Discretionary; time-zone/broker dependence.
- **Provisional score:** 23/100 (evidence 2, robustness_oos 2, risk_adjusted 2, cross_market 4, cost_resilience 2, regime_adaptability 3, feasibility 6, simplicity 2)

#### S09 — SMC combined 'perfect setup'

- **Source:** [Puravida Edge summary of ICT tests](https://puravidaedge.com/blog/ict-concepts-systematically-tested) (2026)
- **Core hypothesis:** Confluence of SMC signals improves odds.
- **Mechanism:** Combine sweep + structure + FVG.
- **Timeframes / holding:** Intraday
- **Suitability:** FX — n/a Commodities — n/a BTC — n/a
- **Cost sensitivity:** High.
- **Evidence type:** Practitioner; **grade:** E; **UNVERIFIED**
- **Reported metrics:** Puravida: combined setup 38 trades, 64% win rate, PF 1.78 - 'sample too small to mean anything yet'.
- **Failure modes:** Tiny samples; confluence overfitting.
- **Provisional score:** 25/100 (evidence 2, robustness_oos 2, risk_adjusted 3, cross_market 4, cost_resilience 3, regime_adaptability 3, feasibility 6, simplicity 2)

### Statistical models / regimes

#### Q01 — Markov regime-switching (HMM)

- **Source:** [Hamilton (1989) regime switching; Guidolin & Timmermann, 'Asset allocation under multivariate regime switching', Journal of Economic Dynamics and Control 31(11)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1083124) (1989 / 2007)
- **Core hypothesis:** Returns come from distinct latent regimes with different means/volatilities.
- **Mechanism:** Estimate regime probabilities; allocate conditionally.
- **Timeframes / holding:** Monthly / daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Regime switches add turnover.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified. Also 'Markov-switching asset allocation: Do profitable strategies exist?' raises doubts.
- **Failure modes:** Regime identification lag; label switching; overfitting number of states.
- **Provisional score:** 60/100 (evidence 13, robustness_oos 9, risk_adjusted 7, cross_market 8, cost_resilience 6, regime_adaptability 9, feasibility 6, simplicity 2)
- **Notes:** Candidate regime filter, not alpha source.

#### Q02 — Statistical jump models for regimes

- **Source:** [Shu, Yu & Mulvey, 'Downside Risk Reduction Using Regime-Switching Signals: A Statistical Jump Model Approach', arXiv 2402.05272; Nystrup/Kolm et al. extensions](https://arxiv.org/abs/2402.05272) (2024)
- **Core hypothesis:** Persistent regime states identified with jump penalties reduce downside risk.
- **Mechanism:** Cluster returns into regimes with jump penalty; reduce exposure in bear regime.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Working paper (arXiv) / some peer-reviewed extensions; **grade:** C+; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Mostly equity index tests.
- **Provisional score:** 54/100 (evidence 9, robustness_oos 8, risk_adjusted 7, cross_market 6, cost_resilience 6, regime_adaptability 9, feasibility 6, simplicity 3)

#### Q03 — Kalman filter for dynamic hedge ratios / trend

- **Source:** [State-space methods in pairs trading (practitioner/quant literature; no primary source retrieved in Gate 1)](https://www.tandfonline.com/doi/full/10.1080/14697680903124632) (n.d.)
- **Core hypothesis:** Time-varying relationships can be tracked online.
- **Mechanism:** Kalman filter estimates dynamic hedge ratio or latent trend; trade deviations.
- **Timeframes / holding:** Daily / intraday
- **Suitability:** FX — Possible. Commodities — Gold-silver. BTC — Possible.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Tuning of noise covariances.
- **Provisional score:** 39/100 (evidence 5, robustness_oos 5, risk_adjusted 5, cross_market 6, cost_resilience 5, regime_adaptability 6, feasibility 5, simplicity 2)

#### Q04 — GARCH volatility forecasting

- **Source:** [Hansen & Lunde, 'A Forecast Comparison of Volatility Models: Does Anything Beat a GARCH(1,1)?', Journal of Applied Econometrics 20(7)](https://onlinelibrary.wiley.com/doi/pdfdirect/10.1002/jae.800) (2005)
- **Core hypothesis:** Conditional volatility is predictable; GARCH(1,1) is a strong baseline.
- **Mechanism:** Forecast volatility for sizing/stops/regime.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** n/a (input)
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Not directional.
- **Provisional score:** 67/100 (evidence 15, robustness_oos 12, risk_adjusted 5, cross_market 9, cost_resilience 8, regime_adaptability 7, feasibility 8, simplicity 3)
- **Notes:** Input to risk engine, not a strategy.

#### Q05 — HAR-RV realised volatility

- **Source:** [Corsi, 'A Simple Approximate Long-Memory Model of Realized Volatility', Journal of Financial Econometrics 7(2)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1365738) (2009)
- **Core hypothesis:** Realised volatility has long memory approximated by daily/weekly/monthly components.
- **Mechanism:** Regress RV on lagged daily, weekly, monthly RV.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** n/a
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Needs intraday data for RV.
- **Provisional score:** 65/100 (evidence 15, robustness_oos 12, risk_adjusted 5, cross_market 8, cost_resilience 8, regime_adaptability 7, feasibility 6, simplicity 4)

#### Q06 — Bayesian online changepoint detection

- **Source:** [Adams & MacKay, 'Bayesian Online Changepoint Detection', arXiv 0710.3742](https://arxiv.org/abs/0710.3742) (2007)
- **Core hypothesis:** Changepoints in a data-generating process can be detected online.
- **Mechanism:** Recursive Bayesian run-length estimation.
- **Timeframes / holding:** Any
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** n/a
- **Evidence type:** Working paper (methods); **grade:** C; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Not a trading rule by itself.
- **Provisional score:** 52/100 (evidence 9, robustness_oos 7, risk_adjusted 4, cross_market 8, cost_resilience 7, regime_adaptability 8, feasibility 6, simplicity 3)

#### Q07 — Trend/volatility regime classification (ADX, vol percentile)

- **Source:** [Practitioner regime filters](https://www.quantconnect.com/learning/articles/investment-strategy-library) (n.d.)
- **Core hypothesis:** Simple indicators separate trending from ranging states.
- **Mechanism:** Gate trend vs reversion engines by ADX or volatility percentile.
- **Timeframes / holding:** Daily / H4
- **Suitability:** FX — Common. Commodities — Common. BTC — Common.
- **Cost sensitivity:** Low.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Lagging classification.
- **Provisional score:** 49/100 (evidence 4, robustness_oos 4, risk_adjusted 4, cross_market 8, cost_resilience 7, regime_adaptability 8, feasibility 9, simplicity 5)

### Machine learning

#### L01 — ML asset pricing (trees, NNs)

- **Source:** [Gu, Kelly & Xiu, 'Empirical Asset Pricing via Machine Learning', Review of Financial Studies 33(5)](https://www.nber.org/papers/w25398) (2020)
- **Core hypothesis:** Nonlinear ML models improve cross-sectional return prediction.
- **Mechanism:** Train trees/NNs on characteristics; long-short predicted winners/losers.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Not FX. Commodities — Not commodities. BTC — Not crypto.
- **Cost sensitivity:** High turnover possible.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified numerically.
- **Failure modes:** Cross-section of stocks; data hungry.
- **Provisional score:** 53/100 (evidence 15, robustness_oos 12, risk_adjusted 9, cross_market 3, cost_resilience 5, regime_adaptability 5, feasibility 3, simplicity 1)

#### L02 — Deep momentum networks

- **Source:** [Lim, Zohren & Roberts, 'Enhancing Time Series Momentum Strategies Using Deep Neural Networks', arXiv 1904.04912](https://arxiv.org/abs/1904.04912) (2019)
- **Core hypothesis:** DNNs can learn position sizing and trend estimation jointly, optimising Sharpe.
- **Mechanism:** LSTM/MLP output position size directly from features incl. TSMOM.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Futures incl. FX. Commodities — Futures incl. commodities. BTC — Not original.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Working paper (arXiv); **grade:** C+; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Complexity; retraining; overfit.
- **Provisional score:** 50/100 (evidence 9, robustness_oos 8, risk_adjusted 8, cross_market 8, cost_resilience 6, regime_adaptability 6, feasibility 4, simplicity 1)

#### L03 — Momentum Transformer

- **Source:** [Wood, Roberts & Zohren, 'Trading with the Momentum Transformer', arXiv 2112.08534](https://arxiv.org/html/2112.08534v2) (2021)
- **Core hypothesis:** Attention architectures improve momentum trading and regime awareness.
- **Mechanism:** Transformer-based position sizing on futures.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Futures incl. FX. Commodities — Futures incl. commodities. BTC — Not original.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Working paper (arXiv); **grade:** C+; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Complexity.
- **Provisional score:** 48/100 (evidence 8, robustness_oos 7, risk_adjusted 8, cross_market 8, cost_resilience 6, regime_adaptability 7, feasibility 3, simplicity 1)

#### L04 — LSTM equity prediction

- **Source:** [Fischer & Krauss, 'Deep learning with long short-term memory networks for financial market predictions', European Journal of Operational Research 270(2)](https://www.sciencedirect.com/science/article/abs/pii/S0377221717310652) (2018)
- **Core hypothesis:** LSTMs predict short-term direction of S&P 500 constituents.
- **Mechanism:** Daily long-short on predicted probabilities.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Not FX. Commodities — Not commodities. BTC — Not crypto.
- **Cost sensitivity:** High turnover.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified; literature notes decay after ~2010.
- **Failure modes:** Decay; costs.
- **Provisional score:** 41/100 (evidence 13, robustness_oos 8, risk_adjusted 7, cross_market 2, cost_resilience 3, regime_adaptability 4, feasibility 3, simplicity 1)

#### L05 — Trees/forests/DNN statistical arbitrage

- **Source:** [Krauss, Do & Huck, 'Deep neural networks, gradient-boosted trees, random forests: Statistical arbitrage on the S&P 500', EJOR 259(2)](https://www.sciencedirect.com/science/article/abs/pii/S0377221716308657) (2017)
- **Core hypothesis:** ML classifiers select stocks for daily stat arb.
- **Mechanism:** Rank by predicted probability; long top, short bottom daily.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Not FX. Commodities — Not commodities. BTC — Not crypto.
- **Cost sensitivity:** Very high turnover.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Costs; decay.
- **Provisional score:** 40/100 (evidence 13, robustness_oos 8, risk_adjusted 7, cross_market 2, cost_resilience 2, regime_adaptability 4, feasibility 3, simplicity 1)

#### L06 — Deep reinforcement learning for trading

- **Source:** [Zhang, Zohren & Roberts, 'Deep Reinforcement Learning for Trading', Journal of Financial Data Science 2(2)](https://www.researchgate.net/publication/346737283_Deep_Reinforcement_Learning_for_Trading) (2020)
- **Core hypothesis:** RL agents learn trading policies optimising risk-adjusted reward.
- **Mechanism:** DQN/PG/A2C agents on futures incl. commodities.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Some FX futures. Commodities — Commodity futures included. BTC — Not original.
- **Cost sensitivity:** Turnover depends on policy.
- **Evidence type:** Peer-reviewed (practitioner journal); **grade:** C+; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Instability; reproducibility; overfit.
- **Provisional score:** 42/100 (evidence 9, robustness_oos 6, risk_adjusted 6, cross_market 6, cost_resilience 5, regime_adaptability 6, feasibility 3, simplicity 1)

#### L07 — Meta-labelling

- **Source:** [Lopez de Prado, 'Advances in Financial Machine Learning' (2018) - not directly retrieved](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678) (2018)
- **Core hypothesis:** A secondary model decides whether to act on a primary signal and how much.
- **Mechanism:** Train classifier on primary-signal outcomes.
- **Timeframes / holding:** Any
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Depends.
- **Evidence type:** Practitioner (book); **grade:** C; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Adds complexity; leakage risk.
- **Provisional score:** 40/100 (evidence 6, robustness_oos 5, risk_adjusted 5, cross_market 7, cost_resilience 5, regime_adaptability 6, feasibility 4, simplicity 2)

### Portfolio / risk

#### P01 — Volatility targeting

- **Source:** [Harvey, Hoyle, Korgaonkar, Rattray, Sargaison & van Hemert (Man Group), 'The Impact of Volatility Targeting', Journal of Portfolio Management](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3175538) (2018)
- **Core hypothesis:** Scaling exposure inversely to recent volatility stabilises risk.
- **Mechanism:** Position = target vol / estimated vol.
- **Timeframes / holding:** Daily vol estimates
- **Suitability:** FX — Sharpe effect negligible for currencies. Commodities — Sharpe effect negligible for commodities. BTC — Not studied.
- **Cost sensitivity:** Scaling adds modest turnover.
- **Evidence type:** Institutional / peer-reviewed JPM; **grade:** A-
- **Reported metrics:** Sharpe improves for risk assets (equities, credit) only; negligible for bonds, currencies, commodities; reduces likelihood of extreme returns and left-tail severity across all 60+ assets.
- **Failure modes:** Vol estimate lag at sudden shocks; leverage in calm periods.
- **Provisional score:** 73/100 (evidence 16, robustness_oos 13, risk_adjusted 9, cross_market 8, cost_resilience 7, regime_adaptability 8, feasibility 7, simplicity 5)
- **Notes:** Risk overlay; on $500 min-lot granularity limits fine scaling.

#### P02 — Volatility-managed portfolios

- **Source:** [Moreira & Muir, 'Volatility-Managed Portfolios', Journal of Finance 72(4); critique Cederburg, O'Doherty, Wang & Yan, JFE 138(1) (2020)](https://doi.org/10.1111/jofi.12513) (2017 / 2020)
- **Core hypothesis:** Reducing exposure when volatility is high improves risk-adjusted returns.
- **Mechanism:** Scale factor by inverse prior-month realised variance.
- **Timeframes / holding:** Monthly
- **Suitability:** FX — Not original. Commodities — Not original. BTC — Not original.
- **Cost sensitivity:** Moderate.
- **Evidence type:** Peer-reviewed (both); **grade:** A-
- **Reported metrics:** Moreira-Muir: significant alpha for market, momentum, profitability. Cederburg et al.: in real time only momentum's Sharpe survives. Replication (Hofer): scaled momentum Sharpe +0.51 (CI 0.07-0.96) vs original, not significant after Holm correction.
- **Failure modes:** Real-time implementability; costs.
- **Provisional score:** 64/100 (evidence 16, robustness_oos 11, risk_adjusted 8, cross_market 5, cost_resilience 6, regime_adaptability 7, feasibility 7, simplicity 4)

#### P03 — Equal risk contribution / risk parity

- **Source:** [Maillard, Roncalli & Teiletche, 'The Properties of Equally Weighted Risk Contribution Portfolios', Journal of Portfolio Management 36(4)](https://www.pm-research.com/content/iijpormgmt/36/4/60) (2010)
- **Core hypothesis:** Allocating equal risk across components improves diversification.
- **Mechanism:** Weights such that each component contributes equal risk.
- **Timeframes / holding:** Monthly rebalance
- **Suitability:** FX — Applicable across FX positions. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Low.
- **Evidence type:** Peer-reviewed JPM; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Correlation spikes.
- **Provisional score:** 59/100 (evidence 13, robustness_oos 10, risk_adjusted 7, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 4, simplicity 3)
- **Notes:** With max 4 positions and min lots, allocation granularity is coarse.

#### P04 — Hierarchical Risk Parity

- **Source:** [Lopez de Prado, 'Building Diversified Portfolios that Outperform Out of Sample', Journal of Portfolio Management 42(4)](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678) (2016)
- **Core hypothesis:** Clustering-based allocation is more stable OOS than mean-variance.
- **Mechanism:** Hierarchical clustering, quasi-diagonalisation, recursive bisection.
- **Timeframes / holding:** Periodic
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Low.
- **Evidence type:** Peer-reviewed JPM; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Unnecessary with few positions.
- **Provisional score:** 53/100 (evidence 12, robustness_oos 10, risk_adjusted 6, cross_market 7, cost_resilience 8, regime_adaptability 5, feasibility 3, simplicity 2)

#### P05 — Fractional Kelly sizing

- **Source:** [Kelly (1956) criterion; practitioner fractional use (Thorp) - not retrieved in Gate 1](https://www.pm-research.com/content/iijpormgmt/36/4/60) (1956)
- **Core hypothesis:** Bet fraction proportional to edge/odds maximises long-run growth; fractions reduce drawdown.
- **Mechanism:** Size = fraction of Kelly estimate.
- **Timeframes / holding:** Per trade
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** n/a
- **Evidence type:** Practitioner / theory; **grade:** C; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Edge estimation error leads to overbetting.
- **Provisional score:** 49/100 (evidence 7, robustness_oos 6, risk_adjusted 6, cross_market 8, cost_resilience 7, regime_adaptability 5, feasibility 6, simplicity 4)
- **Notes:** User's fixed 1% risk overrides Kelly sizing unless approved.

#### P06 — Drawdown control (exposure cut on drawdown)

- **Source:** [Practitioner risk management; CPPI-like rules](https://www.man.com/insights/the-impact-of-volatility-targeting) (n.d.)
- **Core hypothesis:** Reducing exposure after losses limits tail losses.
- **Mechanism:** Cut size when equity drawdown exceeds thresholds.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Low.
- **Evidence type:** Practitioner / none; **grade:** D; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Locks in losses before recovery; whipsaw.
- **Provisional score:** 46/100 (evidence 4, robustness_oos 4, risk_adjusted 5, cross_market 8, cost_resilience 7, regime_adaptability 6, feasibility 8, simplicity 4)

#### P07 — Fixed-fractional risk per trade with ATR stops

- **Source:** [Practitioner standard (e.g. Turtle ATR 'N' sizing)](https://danelresearch.com/how-we-calculate/) (n.d.)
- **Core hypothesis:** Constant % risk per trade controls ruin risk.
- **Mechanism:** Lots = risk$ / (stop distance x value per price unit), rounded down.
- **Timeframes / holding:** Per trade
- **Suitability:** FX — Feasible on majors with intraday stops. Commodities — Min-lot limits on XAU, XAG, NATGAS. BTC — Min-lot limits on BTC.
- **Cost sensitivity:** n/a
- **Evidence type:** Practitioner; **grade:** C
- **Reported metrics:** See feasibility section.
- **Failure modes:** Rounding to min lot breaches risk if forced.
- **Provisional score:** 52/100 (evidence 7, robustness_oos 7, risk_adjusted 6, cross_market 7, cost_resilience 8, regime_adaptability 6, feasibility 6, simplicity 5)

#### P08 — Correlation-aware exposure limits

- **Source:** [Portfolio risk practice; Baltas & Kosowski discuss pairwise correlations in TSMOM](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091) (n.d.)
- **Core hypothesis:** Correlated positions compound risk.
- **Mechanism:** Cap aggregate risk across correlated instruments.
- **Timeframes / holding:** Per trade
- **Suitability:** FX — USD-legged FX pairs highly correlated. Commodities — Metals correlated; oil benchmarks correlated. BTC — Crypto correlated with risk.
- **Cost sensitivity:** n/a
- **Evidence type:** Practitioner / institutional; **grade:** C; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Correlation instability.
- **Provisional score:** 51/100 (evidence 7, robustness_oos 6, risk_adjusted 5, cross_market 8, cost_resilience 8, regime_adaptability 6, feasibility 7, simplicity 4)
- **Notes:** Relevant to 2% aggregate risk cap.

### Execution / costs

#### X01 — Almgren-Chriss optimal execution

- **Source:** [Almgren & Chriss, 'Optimal Execution of Portfolio Transactions', Journal of Risk 3(2)](https://risk.net/journal-risk/2161150/optimal-execution-portfolio-transactions) (2001)
- **Core hypothesis:** Optimal schedule trades off market impact against timing risk.
- **Mechanism:** Minimise expected cost + risk penalty over execution trajectory.
- **Timeframes / holding:** Intraday execution
- **Suitability:** FX — Retail MT5 sizes have negligible impact. Commodities — Same. BTC — Same.
- **Cost sensitivity:** Models impact.
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Institutional scale; little relevance at $500.
- **Provisional score:** 51/100 (evidence 13, robustness_oos 10, risk_adjusted 4, cross_market 7, cost_resilience 8, regime_adaptability 4, feasibility 3, simplicity 2)

#### X02 — Avellaneda-Stoikov market making

- **Source:** [Avellaneda & Stoikov, 'High-frequency trading in a limit order book', Quantitative Finance 8(3)](https://www.tandfonline.com/doi/full/10.1080/14697680701381228) (2008)
- **Core hypothesis:** Optimal quotes depend on inventory and volatility.
- **Mechanism:** Inventory-skewed bid/ask quotes.
- **Timeframes / holding:** High frequency
- **Suitability:** FX — Not accessible via retail MT5 CFD. Commodities — Same. BTC — Same.
- **Cost sensitivity:** n/a
- **Evidence type:** Peer-reviewed; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Requires limit-order-book access.
- **Provisional score:** 43/100 (evidence 13, robustness_oos 9, risk_adjusted 4, cross_market 5, cost_resilience 6, regime_adaptability 4, feasibility 1, simplicity 1)

#### X03 — FX liquidity measurement and cost modelling

- **Source:** [Karnaukh, Ranaldo & Soderlind, 'Understanding FX Liquidity', Review of Financial Studies 28(11)](https://academic.oup.com/rfs/article-abstract/28/11/3073/1636586) (2015)
- **Core hypothesis:** FX liquidity can be measured from daily data and varies systematically.
- **Mechanism:** Low-frequency liquidity measures from daily FX data.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Directly studied. Commodities — n/a BTC — n/a
- **Cost sensitivity:** Core topic.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Broker-specific spreads differ from interbank.
- **Provisional score:** 57/100 (evidence 15, robustness_oos 11, risk_adjusted 4, cross_market 3, cost_resilience 9, regime_adaptability 5, feasibility 7, simplicity 3)

#### X04 — Empirical trading cost estimates

- **Source:** [Frazzini, Israel & Moskowitz, 'Trading Costs', SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3229719) (2018)
- **Core hypothesis:** Realised institutional trading costs are lower than many academic assumptions, but scale with size.
- **Mechanism:** Measure live execution costs.
- **Timeframes / holding:** n/a
- **Suitability:** FX — Not FX retail. Commodities — Not commodities retail. BTC — Not crypto.
- **Cost sensitivity:** Core topic.
- **Evidence type:** Institutional (AQR) / SSRN; **grade:** B; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** Institutional vs retail cost gap.
- **Provisional score:** 51/100 (evidence 12, robustness_oos 9, risk_adjusted 4, cross_market 5, cost_resilience 9, regime_adaptability 4, feasibility 5, simplicity 3)

#### X05 — Anomalies net of trading costs

- **Source:** [Novy-Marx & Velikov, 'A Taxonomy of Anomalies and Their Trading Costs', Review of Financial Studies 29(1)](https://ideas.repec.org/a/oup/rfinst/v29y2016i1p104-147..html) (2016)
- **Core hypothesis:** Many anomalies lose profitability after costs, especially high-turnover ones.
- **Mechanism:** Cost-aware evaluation; buy/hold spreads to reduce turnover.
- **Timeframes / holding:** n/a
- **Suitability:** FX — Indirect. Commodities — Indirect. BTC — Indirect.
- **Cost sensitivity:** Core topic.
- **Evidence type:** Peer-reviewed; **grade:** A-; **UNVERIFIED**
- **Reported metrics:** Not verified.
- **Failure modes:** n/a
- **Provisional score:** 61/100 (evidence 15, robustness_oos 11, risk_adjusted 5, cross_market 6, cost_resilience 9, regime_adaptability 4, feasibility 7, simplicity 4)
- **Notes:** Supports turnover-reduction rules in Gate 3 cost tests.

#### X06 — Turnover buffering / rebalance thresholds

- **Source:** [Practitioner (Carver pysystemtrade buffering)](https://qoppac.blogspot.com/search/label/Trend%20following) (n.d.)
- **Core hypothesis:** Trading only when position deviates beyond a band cuts costs.
- **Mechanism:** No-trade band around target position.
- **Timeframes / holding:** Daily
- **Suitability:** FX — Applicable. Commodities — Applicable. BTC — Applicable.
- **Cost sensitivity:** Reduces costs.
- **Evidence type:** Practitioner; **grade:** C; **UNVERIFIED**
- **Reported metrics:** None verified.
- **Failure modes:** Drift from target.
- **Provisional score:** 48/100 (evidence 6, robustness_oos 6, risk_adjusted 4, cross_market 8, cost_resilience 9, regime_adaptability 5, feasibility 5, simplicity 5)
- **Notes:** Min-lot granularity makes buffering mostly moot at $500.

## Deployment-constraint feasibility

Constraints: platform: MT5; equity_usd: 500; risk_per_trade: 1% = $5; min_lot: 0.01; reward_risk: 1:2.5; max_positions: 4; max_aggregate_open_risk: 2% = $10; daily_drawdown_limit: 2.5% = $12.50.

Contract sizes: Danel Research, 'How we calculate' contract-size table, https://danelresearch.com/how-we-calculate/ (retrieved 25 Dec 2026). The page notes sizes marked * differ between platforms; the broker's MT5 symbol Specification is authoritative.

Prices/ATR: Daily bars from Yahoo Finance chart API (query1.finance.yahoo.com), 6-month window; last bar 24 Dec 2026 for commodity futures (GC, SI, CL, BZ, NG) and 25 Dec 2026 for FX and BTC-USD. Commodity figures are front-month futures, used as a proxy for the MT5 CFD. ATR14 = mean true range of the last 14 daily bars.

| Instrument | Price | D1 ATR14 | Units at 0.01 lot | USD per 1.0 price move at 0.01 lot | Max stop for 5 USD | Max stop in D1 ATR | Loss at 0.01 lot, 1x ATR | Loss at 1.5x ATR | % of 500 USD at 1.5x ATR | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD | 1.0716 | 0.00673 | 1000.0 | 1000.0 | 0.005 | 0.743 | 6.73 | 10.1 | 2.02% | Borderline: fits only with stops below ~0.74 D1 ATR |
| GBPUSD | 1.2779 | 0.00807 | 1000.0 | 1000.0 | 0.005 | 0.62 | 8.07 | 12.1 | 2.42% | Does not fit: 1% risk allows a stop of only 0.62 D1 ATR |
| AUDUSD | 0.6526 | 0.00591 | 1000.0 | 1000.0 | 0.005 | 0.846 | 5.91 | 8.86 | 1.77% | Borderline: fits only with stops below ~0.85 D1 ATR |
| USDJPY | 161.8 | 0.68936 | 1000.0 | 6.1805 | 0.809 | 1.174 | 4.26 | 6.39 | 1.28% | Borderline: fits only with stops below ~1.17 D1 ATR |
| GBPJPY | 207.161 | 1.31514 | 1000.0 | 6.1805 | 0.809 | 0.615 | 8.13 | 12.19 | 2.44% | Does not fit: 1% risk allows a stop of only 0.61 D1 ATR |
| EURGBP | 0.8366 | 0.00295 | 1000.0 | 1277.939 | 0.00391 | 1.327 | 3.77 | 5.65 | 1.13% | Borderline: fits only with stops below ~1.33 D1 ATR |
| XAUUSD | 3646.7 | 89.77145 | 1.0 | 1.0 | 5.0 | 0.056 | 89.77 | 134.66 | 26.93% | Does not fit: 1% risk allows a stop of only 0.06 D1 ATR |
| XAGUSD | 42.424 | 1.29257 | 50.0 | 50.0 | 0.1 | 0.077 | 64.63 | 96.94 | 19.39% | Does not fit: 1% risk allows a stop of only 0.08 D1 ATR |
| USOIL | 80.93 | 2.77786 | 1.0 | 1.0 | 5.0 | 1.8 | 2.78 | 4.17 | 0.83% | Fits 1% risk with a 1.5x D1 ATR stop at 0.01 lot |
| UKOIL | 90.8 | 2.92071 | 1.0 | 1.0 | 5.0 | 1.712 | 2.92 | 4.38 | 0.88% | Fits 1% risk with a 1.5x D1 ATR stop at 0.01 lot |
| NATGAS | 3.444 | 0.19714 | 100.0 | 100.0 | 0.05 | 0.254 | 19.71 | 29.57 | 5.91% | Does not fit: 1% risk allows a stop of only 0.25 D1 ATR |
| BTCUSD | 49964.2305 | 2268.58231 | 0.01 | 0.01 | 500.0 | 0.22 | 22.69 | 34.03 | 6.81% | Does not fit: 1% risk allows a stop of only 0.22 D1 ATR |

- Rule applied: a trade is only allowed if the loss at the stop on the minimum lot is <= $5 (1% of $500). If the minimum lot risks more than $5, the trade is skipped. The controls are not loosened.
- Typical-stop proxy: 1.5x the 14-day daily ATR. This is an illustration for swing/daily-horizon trades, not a strategy rule. Intraday stops can be smaller, so feasibility depends on the holding horizon.
- Spread, commission, slippage and swap are excluded, so real losses at the stop are larger than shown.
- FX majors: on USD-quoted pairs 0.01 lot is 1,000 units, so $5 buys a stop of about 50 pips. EURUSD, GBPUSD and AUDUSD daily ATR is 59-81 pips, so a 1.5x D1 ATR stop risks $8.9-$12.1 (1.8%-2.4%). Stops up to about 0.6-0.85 D1 ATR fit, which points to intraday (H1/M15) horizons or accepting fewer trades. USDJPY fits a 1x ATR stop ($4.26) but not 1.5x ($6.39). EURGBP is closest: 1.5x ATR costs $5.65.
- Crosses: GBPJPY 1.5x ATR risks about $12.2. JPY-quoted crosses have a smaller USD pip value, which helps, but their higher volatility offsets it.
- XAUUSD: 0.01 lot = 1 oz, so $5 allows a $5 stop. Daily ATR is about $90, so a 1x ATR stop risks about $90 (18% of $500) and 1.5x ATR about $135 (27%). Not feasible at 1% risk with daily-horizon stops. Only a broker offering smaller gold contract sizes or fractional ounces would change this, and none is assumed.
- XAGUSD: 0.01 lot = 50 oz, so $5 allows a $0.10 move. Daily ATR is about $1.29, so 1x ATR risks about $65 (13%). Not feasible.
- USOIL / UKOIL: if the contract is 100 barrels, 0.01 lot = 1 barrel, so $5 allows a $5 move, about 1.7-1.8x daily ATR. Feasible for daily-horizon stops under that assumption. If the broker's contract is 1,000 barrels, multiply losses by 10 and oil is not feasible. Must be checked in MT5 Specification.
- NATGAS: 0.01 lot = 100 MMBtu, so $5 allows a $0.05 move. Daily ATR is about $0.197, so 1x ATR risks about $19.7 (3.9%). Not feasible.
- BTCUSD: 0.01 lot = 0.01 BTC, so $5 allows a $500 move, about 0.22x daily ATR (ATR about $2,269). 1x ATR risks about $22.7 (4.5%), 1.5x about $34 (6.8%). Not feasible unless the broker offers a smaller minimum or contract size.
- Portfolio caps: 2% aggregate open risk = $10, so at most two positions at full 1% risk, or four positions only if each risks <= 0.5% ($2.50). The 4-position cap and the 2% aggregate cap therefore interact. 2.5% daily drawdown = $12.50, which is less than two full 1% stop-outs plus costs.
- Diversified academic implementations (TSMOM, FX carry/momentum, trend ensembles) hold dozens of instruments. With at most 2-4 small positions, APEX can only hold a concentrated slice, so published portfolio metrics will not transfer directly.
- Cross-sectional FX momentum and carry need a cross-section of currencies and simultaneous long and short legs. Each leg uses a minimum lot, which doubles the minimum risk per pair trade.

## Suggested shortlist for Gate 2 (not a decision)

- **Multi-horizon time-series trend (TSMOM 1/3/12-month, EWMAC, Donchian) with volatility scaling** (T01, T02, T04, T05, T08, T09): Strongest and longest evidence base across FX, commodities and (more recently) crypto; simple and low turnover. Must be tested against the Huang et al. (2020) critique and post-publication decay, and only on instruments that pass the min-lot check.
- **Volatility targeting / volatility-scaled exposure as a risk overlay** (P01, P02, M08, Q04, Q05): Robust evidence that it reduces tail risk across asset classes, though Sharpe gains are negligible for FX and commodities. Useful for drawdown control; min-lot granularity limits fine scaling.
- **FX carry and FX momentum (majors/crosses), possibly combined with trend** (M02, M03, M04, M05, T12): Peer-reviewed FX factor evidence, low turnover for carry. Needs cross-sectional breadth and two legs, which conflicts with the position and aggregate-risk caps; crash risk.
- **Regime detection as a filter (HMM / statistical jump models), benchmarked against simple filters** (Q01, Q02, Q06, Q07): Supports the user's regime-aware architecture. Evidence is mostly about allocation and downside reduction, not standalone alpha; must beat simple rules.
- **Donchian ensemble for BTC (research interest only)** (T09, M06): Crypto-specific trend evidence exists, but BTC at 0.01 lot cannot meet 1% risk with typical stops on $500 under the assumed contract size.
- **Cost and liquidity modelling inputs** (X03, X04, X05): Not strategies; needed so Gate 3 tests include realistic spreads, swaps and turnover costs.

## Likely rejections-in-waiting

- SMC/ICT concepts (FVG, order blocks, liquidity sweeps, break of structure, Silver Bullet/OTE): independent tests are mixed to negative, definitions are subjective, and none is peer-reviewed. Keep only as a pre-registered Gate 2 test against placebo entries if the user wants closure.
- Simple pairs/stat-arb: documented decay since about 2010 and high cost sensitivity; two legs double min-lot risk.
- Gold-silver ratio reversion: both legs breach 1% risk at minimum lot on $500.
- Generic oscillator/band mean reversion and practitioner breakouts (squeeze, NR7, ATR breakout): no verified evidence.
- Deep ML/RL (LSTM, transformers, RL): complexity, equity-specific evidence, turnover and reproducibility concerns; the simplicity principle favours trend baselines unless ML clearly adds value.
- Market making / optimal execution (Avellaneda-Stoikov, Almgren-Chriss): not relevant at $500 retail MT5 scale.

## Evidence gaps and open questions

- Most reported performance figures were not verified against the primary papers in Gate 1; entries marked UNVERIFIED need metric checks in Gate 2.
- Little evidence was retrieved that is specific to intraday (H1/M15) horizons, which are the horizons most compatible with 1% risk at 0.01 lot on FX.
- Broker-specific MT5 contract sizes, minimum lots, spreads and swaps are unknown until the broker is named and the symbol Specifications are read.
- Commodity evidence is mostly from futures; MT5 CFDs differ in roll handling and swap costs.
- Crypto evidence is mostly cross-sectional across many coins or long-biased; single-instrument BTCUSD evidence is thinner.
- Contradictory findings: TSMOM predictability (MOP 2012 vs Huang et al. 2020); volatility management (Moreira-Muir vs Cederburg et al.); SMC (Puravida small positive profit factors vs Tickfloor, Tangirala and Markus null/negative results).
- No independent APEX backtests have been run; all scores are judgement-based and provisional.

## Bibliography

- Moskowitz, Ooi & Pedersen, 'Time series momentum', Journal of Financial Economics 104(2) (2012). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2089463
- Hurst, Ooi & Pedersen (AQR), 'A Century of Evidence on Trend-Following Investing', Journal of Portfolio Management (2017 (AQR update 2014)). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2993026
- Huang, Li, Wang & Zhou, 'Time series momentum: Is it there?', Journal of Financial Economics 135(3) (2020). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3165284
- Baltas & Kosowski, 'Demystifying Time-Series Momentum Strategies', (Wiley 'Market Momentum' chapter; SSRN) (2013 (SSRN)). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091
- Robert Carver, 'Systematic Trading' (2015) and pysystemtrade open-source framework (2015). https://qoppac.blogspot.com/search/label/Trend%20following
- Brock, Lakonishok & LeBaron, 'Simple Technical Trading Rules and the Stochastic Properties of Stock Returns', Journal of Finance 47(5) (1992). https://dx.doi.org/10.1111/j.1540-6261.1992.tb04681.x
- Sullivan, Timmermann & White, 'Data-Snooping, Technical Trading Rule Performance, and the Bootstrap', Journal of Finance (1999). https://scite.ai/reports/data-snooping-technical-trading-rule-performance-v0GdR4
- Donchian channel rules; Turtle Traders (Dennis/Eckhardt, 1983) practitioner tradition; formalised for crypto by Zarattini, Pagani & Barbon (2025) (1983 / 2025). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5209907
- Man AHL / AQR trend-following research tradition (institutional) (n.d.). https://www.man.com/insights/the-impact-of-volatility-targeting
- Jegadeesh & Titman (1993), Journal of Finance (canonical; not directly retrieved in Gate 1 searches) (1993). https://doi.org/10.1111/jofi.12021
- Menkhoff, Sarno, Schmeling & Schrimpf, 'Currency momentum strategies', Journal of Financial Economics 106(3) (2012). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1988679
- Lustig, Roussanov & Verdelhan, 'Common Risk Factors in Currency Markets', Review of Financial Studies 24(11) (2011). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1139447
- Liu, Tsyvinski & Wu, 'Common Risk Factors in Cryptocurrency', Journal of Finance 77(2) (2022). https://doi.org/10.1111/jofi.13119
- Daniel & Moskowitz, 'Momentum crashes', Journal of Financial Economics 122(2) (2016). https://www.sciencedirect.com/science/article/pii/S0304405X16301490
- Barroso & Santa-Clara, 'Momentum has its moments', Journal of Financial Economics 116(1) (2015). https://doi.org/10.1016/j.jfineco.2014.11.010
- Szymanowska, de Roon, Nijman & van den Goorbergh, 'An Anatomy of Commodity Futures Risk Premia', Journal of Finance 69(1) (2014). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1343809
- QuantConnect Strategy Library, 'Combining Mean Reversion and Momentum in Forex Market' (n.d.). https://github.com/QuantConnect/Tutorials/blob/master/04%20Strategy%20Library/02%20Combining%20Mean%20Reversion%20and%20Momentum%20in%20Forex%20Market/03%20Method.html
- Research Affiliates, 'Factor timing: keep it simple' (n.d.). https://loved-novelty-f15595edb6.media.strapiapp.com/828_factor_timing_keep_it_simple_3d0bfa53a1.pdf
- Gatev, Goetzmann & Rouwenhorst, 'Pairs Trading: Performance of a Relative-Value Arbitrage Rule', Review of Financial Studies 19(3) (2006). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=141615
- Do & Faff, 'Does Simple Pairs Trading Still Work?', Financial Analysts Journal 66(4) (2010). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1656954
- Papers With Backtest, 'Statistical Arbitrage: What Pairs Trading Still Pays, on 27 Years of ETFs' (2026). https://paperswithbacktest.com/strategies/statistical-arbitrage
- Rad, Low & Faff, 'The profitability of pairs trading strategies: distance, cointegration and copula methods', Quantitative Finance 16(10) (2016). https://www.tandfonline.com/doi/full/10.1080/14697688.2016.1164337
- Avellaneda & Lee, 'Statistical arbitrage in the US equities market', Quantitative Finance 10(7) (2010). https://www.tandfonline.com/doi/full/10.1080/14697680903124632
- Baur & Tran, 'The long-run relationship of gold and silver and the influence of bubbles and financial crises', Empirical Economics 47(4) (2014). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2016631
- Short-term reversal literature (e.g. Lehmann 1990; Jegadeesh 1990) - not directly retrieved (1990). https://www.quantconnect.com/learning/articles/investment-strategy-library
- Krohn, Mueller & Whelan, 'Foreign Exchange Fixings and Returns around the Clock', Journal of Finance 79(1) (2024). https://econpapers.repec.org/RePEc:bla:jfinan:v:79:y:2024:i:1:p:541-578
- Practitioner; Puravida Edge comparison mentions VWAP reversion (2026). https://puravidaedge.com/blog/ict-concepts-systematically-tested
- Zarattini, Barbon & Aziz, 'A Profitable Day Trading Strategy For The U.S. Equity Market', SSRN (2024). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284
- Osler, 'Support for Resistance: Technical Analysis and Intraday Exchange Rates', FRBNY Economic Policy Review 6(2) (2000). https://www.newyorkfed.org/research/epr/00v06n2/0007osle.html
- Osler, 'Currency Orders and Exchange Rate Dynamics: An Explanation for the Predictive Success of Technical Analysis', Journal of Finance 58(5) (2003). https://onlinelibrary.wiley.com/doi/10.1111/1540-6261.00588
- Lo, Mamaysky & Wang, 'Foundations of Technical Analysis', Journal of Finance 55(4) (2000). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=228099
- ICT/SMC practitioner concept; tests: Tickfloor (2026), Tangirala SSRN (2026), Puravida Edge (2026) (2026). https://tickfloor.com/research/claims/ict-smart-money-concepts
- ICT/SMC concept; tests: Markus (2026), Tickfloor (2026), Puravida Edge (2026) (2026). https://tradermarkus.com/order-block/
- Hamilton (1989) regime switching; Guidolin & Timmermann, 'Asset allocation under multivariate regime switching', Journal of Economic Dynamics and Control 31(11) (1989 / 2007). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1083124
- Shu, Yu & Mulvey, 'Downside Risk Reduction Using Regime-Switching Signals: A Statistical Jump Model Approach', arXiv 2402.05272; Nystrup/Kolm et al. extensions (2024). https://arxiv.org/abs/2402.05272
- Hansen & Lunde, 'A Forecast Comparison of Volatility Models: Does Anything Beat a GARCH(1,1)?', Journal of Applied Econometrics 20(7) (2005). https://onlinelibrary.wiley.com/doi/pdfdirect/10.1002/jae.800
- Corsi, 'A Simple Approximate Long-Memory Model of Realized Volatility', Journal of Financial Econometrics 7(2) (2009). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1365738
- Adams & MacKay, 'Bayesian Online Changepoint Detection', arXiv 0710.3742 (2007). https://arxiv.org/abs/0710.3742
- Gu, Kelly & Xiu, 'Empirical Asset Pricing via Machine Learning', Review of Financial Studies 33(5) (2020). https://www.nber.org/papers/w25398
- Lim, Zohren & Roberts, 'Enhancing Time Series Momentum Strategies Using Deep Neural Networks', arXiv 1904.04912 (2019). https://arxiv.org/abs/1904.04912
- Wood, Roberts & Zohren, 'Trading with the Momentum Transformer', arXiv 2112.08534 (2021). https://arxiv.org/html/2112.08534v2
- Fischer & Krauss, 'Deep learning with long short-term memory networks for financial market predictions', European Journal of Operational Research 270(2) (2018). https://www.sciencedirect.com/science/article/abs/pii/S0377221717310652
- Krauss, Do & Huck, 'Deep neural networks, gradient-boosted trees, random forests: Statistical arbitrage on the S&P 500', EJOR 259(2) (2017). https://www.sciencedirect.com/science/article/abs/pii/S0377221716308657
- Zhang, Zohren & Roberts, 'Deep Reinforcement Learning for Trading', Journal of Financial Data Science 2(2) (2020). https://www.researchgate.net/publication/346737283_Deep_Reinforcement_Learning_for_Trading
- Lopez de Prado, 'Advances in Financial Machine Learning' (2018) - not directly retrieved (2018). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678
- Harvey, Hoyle, Korgaonkar, Rattray, Sargaison & van Hemert (Man Group), 'The Impact of Volatility Targeting', Journal of Portfolio Management (2018). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3175538
- Moreira & Muir, 'Volatility-Managed Portfolios', Journal of Finance 72(4); critique Cederburg, O'Doherty, Wang & Yan, JFE 138(1) (2020) (2017 / 2020). https://doi.org/10.1111/jofi.12513
- Maillard, Roncalli & Teiletche, 'The Properties of Equally Weighted Risk Contribution Portfolios', Journal of Portfolio Management 36(4) (2010). https://www.pm-research.com/content/iijpormgmt/36/4/60
- Practitioner standard (e.g. Turtle ATR 'N' sizing) (n.d.). https://danelresearch.com/how-we-calculate/
- Almgren & Chriss, 'Optimal Execution of Portfolio Transactions', Journal of Risk 3(2) (2001). https://risk.net/journal-risk/2161150/optimal-execution-portfolio-transactions
- Avellaneda & Stoikov, 'High-frequency trading in a limit order book', Quantitative Finance 8(3) (2008). https://www.tandfonline.com/doi/full/10.1080/14697680701381228
- Karnaukh, Ranaldo & Soderlind, 'Understanding FX Liquidity', Review of Financial Studies 28(11) (2015). https://academic.oup.com/rfs/article-abstract/28/11/3073/1636586
- Frazzini, Israel & Moskowitz, 'Trading Costs', SSRN (2018). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3229719
- Novy-Marx & Velikov, 'A Taxonomy of Anomalies and Their Trading Costs', Review of Financial Studies 29(1) (2016). https://ideas.repec.org/a/oup/rfinst/v29y2016i1p104-147..html
- Bridgholds summary, 'Time-Series Momentum: Evidence and Debate' (secondary) (2026). https://www.bridgholds.com/post/time-series-momentum-moskowitz-ooi-pedersen-2012
- Papers With Backtest, 'Time Series Momentum' replication (secondary) (2026). https://paperswithbacktest.com/strategies/time-series-momentum
- Cederburg, O'Doherty, Wang & Yan, 'On the performance of volatility-managed portfolios', JFE 138(1) (2020). https://www.sciencedirect.com/science/article/abs/pii/S0304405X2030132X
- Hofer, 'Volatility-managed portfolios: a replication...' (not peer-reviewed) (2026). https://www.carlohofer.com/projects/volatility-managed-portfolios/
- Tangirala, 'Do Smart Money Concepts Predict Returns?', SSRN working paper (2026). https://krishnaharsha.com/research/smc-ict-detectors
- Concretum Group, 'Catching Crypto Trends' summary (2025). https://concretumgroup.com/catching-crypto-trends-a-tactical-approach-for-bitcoin-and-altcoins/
- QuantPedia summary of Harvey et al., 'The Impact of Volatility Targeting' (2018). https://quantpedia.com/the-impact-of-volatility-targeting-on-equities-bonds-commodities-and-currencies/
