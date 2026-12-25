# Project APEX — Gate 2 Specialist D: Quantitative Modelling & ML

Task ID: APEX-G2-D · Protocol role: Agent 06 (Quantitative Modelling & Machine Learning) · Scope: Gate 1 entries Q01–Q07 and L01–L07.
Research only. No backtests, no code, no repo changes.

## 1. Summary

- 14 entries reviewed. **ADVANCE: 0. CONDITIONAL: 5 (Q01, Q02, Q04, Q05, Q07). ELIMINATE: 9 (Q03, Q06, L01–L07).**
- Verification: VERIFIED 8 (Q02, L01–L06) · PARTIALLY VERIFIED 4 (Q01, Q04, Q05, Q06) · UNVERIFIED 1 (Q07) · CITATION PROBLEM 2 (Q03, L07).
- Nothing in this scope earns a place in APEX v1 on the evidence. The regime models have real but modest evidence, and only for switching equity-index exposure against buy-and-hold. No ML entry shows a cost-robust, independently replicated gain over simple baselines on FX, commodities or crypto that a small MT5 account could use.
- **Recommendation: ML stays out of APEX v1 and becomes a later research track.** Simple baselines go first: EWMA volatility, simple trend/volatility regime filters, and plain TSMOM.

## 2. Recommendations

### ADVANCE
None.

### CONDITIONAL
| ID | Name | Gate 1 → Gate 2 score | Reason |
|---|---|---|---|
| Q02 | Statistical jump models | 54 → 59 | Verified: beats HMM and buy-and-hold on Sharpe and MDD for S&P 500, DAX and Nikkei, 1990–2023, after 10 bp costs. Equity indices only, and never compared with simple filters. Gate 3 challenger only. |
| Q01 | Markov regime-switching (HMM) | 60 → 55 | Bulla et al. (2010) find OOS gains after costs on equity indices vs buy-and-hold. The gain is mostly lower volatility. No evidence on our markets, and none against simple filters. |
| Q04 | GARCH volatility forecasting | 67 → 62 | On exchange rates, nothing in the ARCH family beats GARCH(1,1). That does not show GARCH beats EWMA, and allocation studies find simple estimators competitive. EWMA stays the default. |
| Q05 | HAR-RV | 65 → 52 | Forecasting performance is credible (abstract only). It needs intraday data, and there is no evidence it improves sizing over EWMA. |
| Q07 | Simple trend/vol regime filters (ADX, vol percentile) | 49 → 47 | No primary evidence, but it is the baseline that complex regime models must beat in Gate 3. |

### ELIMINATE
| ID | Name | Score | Reason |
|---|---|---|---|
| Q03 | Kalman filter | 39 → 26 | The catalogue URL points to Avellaneda & Lee (2010) stat-arb, not a Kalman source. No performance evidence. Two-leg pairs are infeasible at the 0.01 min lot. |
| Q06 | Bayesian online changepoint detection | 52 → 37 | A methods paper with no trading evidence. In the Momentum Transformer, adding CPD lifts Sharpe only from 2.54 to 2.62, before costs. |
| L01 | GKX ML asset pricing | 53 → 50 | Strong evidence, but for cross-sectional US equities with long-short deciles. Not applicable. |
| L02 | Deep momentum networks | 50 → 47 | At 10 bp the LSTM with turnover regularisation scores Sharpe 0.912 vs 0.861 for Sgn(Returns) (Exhibit 8). Without regularisation it scores -5.313. |
| L03 | Momentum Transformer | 48 → 45 | Per-asset FX Sharpe turns negative between 1.0 and 1.5 bp (Exhibit 10). The headline results depend on diversification across about 50 futures. |
| L04 | Fischer-Krauss LSTM | 41 → 28 | The authors report that after 2010 "LSTM profitability fluctuating around zero after transaction costs". Equity cross-section. |
| L05 | Trees/DNN stat-arb | 40 → 29 | Equity stat-arb, reported before costs, with "profits are declining in recent years". |
| L06 | Deep RL | 42 → 41 | Tested on only 2011–2019. Same Oxford group as L02/L03. No independent replication found. |
| L07 | Meta-labelling | 40 → 28 | The catalogue URL points to "Building Diversified Portfolios that Outperform Out-of-Sample". No verified evidence. |

## 3. Key questions

**Do regime filters improve trend/MR strategies out of sample, compared with simple vol/trend filters?**
I found no rigorous study that answers this for FX, commodities or crypto. The verified regime evidence is about reducing equity-index exposure:
- Bulla et al. Table 5, OOS: S&P 500 Sharpe 0.390 for the index vs 0.577 for the strategy. Risk fell "on average by 41%".
- Shu et al. Table 4: JM Sharpe 0.68 vs B&H 0.48 vs HMM 0.54 on the S&P 500. MDD was -26.6% vs -55.2%.

Neither paper compares against a moving-average or volatility-percentile filter. Gate 1 also misread Bulla et al.: the paper's own conclusion supports Markov-switching allocation. The doubts come from studies it cites in its literature review (Bauer et al. 2004; Hess 2006).

**Is GARCH or realized-vol forecasting worth it over EWMA for sizing?**
There is no evidence that it is.
- Hansen & Lunde (2005) compare models within the ARCH family.
- Chincarini: "The GARCH models perform as badly as the traditional equally weighted historical averages of volatility."
- Romero & Opschoor (2026): EWMA "cannot consistently be outperformed" at daily and weekly horizons, and it brings transaction-cost benefits.

Use EWMA by default. Sizing itself belongs to specialist E.

**ML out-of-sample against simple baselines.**
- **BTC, hourly** (Bysik & Ślepaczuk 2026, preprint):
  - At 10 bp costs, every naive ML strategy collapses. XGBoost long-only goes from ARC 73.50% to -64.00% (Table 4).
  - With a cost-aware filter, XGBoost reaches SR 1.09, against 0.82 for buy-and-hold.
  - Even so, "None of the reported cost-aware strategies significantly outperforms buy-and-hold in Sharpe-ratio terms after Holm correction" (Table 8).
- **Crypto audit** (arXiv 2607.19453, preprint): "No evaluated policy passed its economic and evidence gates, so the operational conclusion remains NO_TRADE."
- **Futures ML** (DMN, Transformer, DRL): the gains over simple TSMOM are gross of costs or depend on diversification. They shrink quickly once costs rise.

**Overfitting and publication bias.**
- Bailey et al. (2015), PBO: hold-out methods "tend to be unreliable and inaccurate in the context of investment backtests".
- Bailey & López de Prado, DSR: it corrects "Selection bias under multiple testing and non-Normally distributed returns".
- Gort et al. (arXiv 2209.05559) say crypto DRL papers "may suffer from the false positive issue due to overfitting".
- L02, L03 and L06 come from one research group, so they are not independent confirmations of each other.

**Does ML belong in APEX v1?** No. Make it a later research track. Before any ML component is considered, it should have to meet all of these:
- a pre-registered protocol;
- comparison against simple baselines: TSMOM, buy-and-hold, EWMA sizing and simple regime filters;
- cost stress at realistic retail CFD levels;
- logged trial counts, with PBO and DSR;
- a benefit that holds on our instruments without relying on 50-contract diversification.

## 4. Verification log
| ID | Opened | Status |
|---|---|---|
| Q01 | Bulla et al. MPRA 21154 PDF (full text); Guidolin & Timmermann abstract (Crossref); Shu et al. PDF | PARTIALLY VERIFIED |
| Q02 | Shu, Yu & Mulvey arXiv 2402.05272v3 PDF, Tables 3–5 | VERIFIED |
| Q03 | Crossref lookup of the catalogue DOI; Elliott, van der Hoek & Malcolm (2004) PDF | CITATION PROBLEM |
| Q04 | Hansen & Lunde abstract (Crossref); forecastdom replication vignette; Chincarini abstract; Romero & Opschoor abstract | PARTIALLY VERIFIED |
| Q05 | Corsi (2009) abstract (EconPapers) | PARTIALLY VERIFIED |
| Q06 | Adams & MacKay arXiv 0710.3742 PDF; Wood et al. Exhibit 3 | PARTIALLY VERIFIED |
| Q07 | No primary source | UNVERIFIED |
| L01 | GKX RFS author PDF + NBER abstract | VERIFIED |
| L02 | Lim et al. arXiv 1904.04912 PDF, Exhibits 2, 3, 8 | VERIFIED |
| L03 | Wood et al. arXiv 2112.08534v3 PDF, Exhibits 3, 10 | VERIFIED |
| L04 | Fischer & Krauss abstract (EconPapers) | VERIFIED (abstract) |
| L05 | Krauss, Do & Huck abstract (EconPapers) | VERIFIED (abstract) |
| L06 | Zhang et al. arXiv 1911.10107 PDF, Tables 1–2 | VERIFIED |
| L07 | Crossref lookup of the catalogue DOI; arXiv search | CITATION PROBLEM |

SSRN blocked direct fetches, so abstracts came from Crossref, EconPapers or NBER instead. L04 and L05 were checked at abstract level only.

## 5. Compatibility notes
- Q01, Q02 and Q07 all try to capture the same thing: volatility or bear regimes. They would duplicate each other, and they overlap with volatility targeting in the risk engine.
- Q04 and Q05 are volatility estimators that compete with EWMA. They are inputs to sizing, which is specialist E's scope.
- L02, L03 and L06 are all ML versions of time-series momentum. They share exposure with the trend family (specialist A) and with each other, and they come from the same research group.
- L01, L04 and L05 are equity cross-sectional strategies and do not fit the APEX universe.

## 6. Constraint executability
The min-lot limits from Gate 1 still apply, and none are loosened here. ML and regime models that output continuous or volatility-scaled positions clash with 0.01-lot granularity on a $500 account. Two-leg Kalman pairs would double the minimum exposure. Whether to change capital, broker lot size or the market list is an owner decision.

## 7. Open questions
1. Gate 3 should run a head-to-head of simple regime filters (ADX, volatility percentile, moving average) against HMM and JM, applied to the surviving trend and MR strategies, after costs, on FX, commodities and BTC.
2. Does EWMA vs GARCH vs HAR change net results once lot rounding is applied?
3. What are realistic all-in retail MT5 costs per instrument, in bp? The ML cost thresholds (2–3 bp) depend on this.
4. Find the correct primary sources for Q03 (possibly de Moura, Pizzinga & Zubelli 2016) and L07 (AFML 2018, chapter on meta-labelling).

## 8. Sources (deduplicated)
| Key | Source | URL | Used for |
|---|---|---|---|
| ShuYuMulvey2024 | Shu, Yu & Mulvey, Statistical jump model | https://arxiv.org/abs/2402.05272 | Q01, Q02 |
| BullaEtAl2010 | Bulla, Mergner, Bulla, Sesboüé & Chesneau, Markov-switching asset allocation | https://mpra.ub.uni-muenchen.de/21154 | Q01 |
| GuidolinTimmermann2007 | Guidolin & Timmermann, multivariate regime switching (abstract) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=940652 | Q01 |
| ElliottEtAl2004 | Elliott, van der Hoek & Malcolm, Pairs Trading | working paper PDF retrieved from https://qiniu-images.datayes.com/uqer/4PAIRS%20TRADING.pdf | Q03 |
| HansenLunde2005 | Hansen & Lunde, Does anything beat a GARCH(1,1)? (abstract) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=264571 | Q04 |
| ForecastDomHL2005 | forecastdom replication vignette | https://cran.r-project.org/web/packages/forecastdom/vignettes/hl2005-spa-garch.html | Q04 |
| Chincarini2007 | Chincarini, Forecasting Volatility and Asset Allocation (abstract) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=995341 | Q04 |
| RomeroOpschoor2026 | Romero & Opschoor, Revisiting EWMA (abstract) | https://doi.org/10.1002/jae.70053 | Q04 |
| Corsi2009 | Corsi, HAR-RV (abstract) | https://doi.org/10.1093/jjfinec/nbp001 | Q05 |
| AdamsMacKay2007 | Adams & MacKay, BOCPD | https://arxiv.org/abs/0710.3742 | Q06 |
| GuKellyXiu2020 | Gu, Kelly & Xiu, Empirical Asset Pricing via ML | https://dachxiu.chicagobooth.edu/download/ML.pdf | L01 |
| LimZohrenRoberts2019 | Lim, Zohren & Roberts, Deep Momentum Networks | https://arxiv.org/abs/1904.04912 | L02 |
| WoodEtAl2022 | Wood, Giegerich, Roberts & Zohren, Momentum Transformer | https://arxiv.org/abs/2112.08534 | L03, Q06 |
| FischerKrauss2018 | Fischer & Krauss, LSTM (abstract) | https://econpapers.repec.org/RePEc:eee:ejores:v:270:y:2018:i:2:p:654-669 | L04 |
| KraussDoHuck2017 | Krauss, Do & Huck, DNN/GBT/RF stat-arb (abstract) | https://econpapers.repec.org/RePEc:eee:ejores:v:259:y:2017:i:2:p:689-702 | L05 |
| ZhangZohrenRoberts2019 | Zhang, Zohren & Roberts, Deep RL for Trading | https://arxiv.org/abs/1911.10107 | L06 |
| GortEtAl2023 | Gort et al., DRL crypto backtest overfitting | https://arxiv.org/abs/2209.05559 | L06, overfitting |
| BysikSlepaczuk2026 | Bysik & Ślepaczuk, ML Bitcoin trading under transaction costs | https://arxiv.org/abs/2606.00060 | ML OOS |
| Audit2026 | Predictive Extrema, Unprofitable Policies (crypto ML audit) | https://arxiv.org/abs/2607.19453 | ML OOS |
| BaileyEtAl2015 | Bailey, Borwein, López de Prado & Zhu, Probability of Backtest Overfitting | https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf | overfitting |
| BaileyLopezDePrado2014 | Bailey & López de Prado, Deflated Sharpe Ratio | https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf | overfitting |

Downloaded copies are in `sources/`.
