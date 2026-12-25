# Project APEX — Gate 2 Specialist E: Portfolio/Risk, Execution/Costs, Data & Feasibility

Task APEX-G2-E. Scope: P01–P08, X01–X06, deployment-constraint feasibility, Gate 3 data sources. Research only: no backtests, no code in the repo, no trades, no purchases.

## 1. Summary

- 14 entries reviewed. Verification: 4 VERIFIED (P01, P02, P03, X05); P05 is a CITATION PROBLEM because its catalogue URL points to the risk-parity paper, though Thorp 2006 was read in its place, 6 PARTIALLY VERIFIED (P04, P06, P07, X03, X04, X06), 3 UNVERIFIED (P08, X01, X02), 1 CITATION PROBLEM (P05).
- ADVANCE (3): **P01 volatility targeting** as a risk overlay (tail reduction, not Sharpe, for FX/commodities); **P07 fixed-fractional ATR sizing** as the baseline sizing rule of the risk engine; **X05 cost-aware evaluation / turnover control** as a Gate 3 evaluation rule.
- The min-lot feasibility problem is confirmed, and it is **worse than Gate 1 reported for oil and natural gas** once a real broker's minimum lot is used: IC Markets' commodity sheet sets the minimum oil and gas lot at **0.5**, not 0.01. It is better than reported for silver at that broker (contract 1,000 oz, not 5,000 oz), but silver still fails.
- Costs are small relative to the $5 risk on FX (about 1.4–2.4% of risk per round trip at 0.01 lot). The binding constraint is minimum position size, not spread.

## 2. Recommendations

| Rec | IDs |
|---|---|
| ADVANCE | P01, P07, X05 |
| CONDITIONAL | P02 (only as a P01 variant), P03 (risk-budget split), P06 (only over momentum/trend, inside the hard 2.5% daily limit), P08 (evidence unread), X03 (cost-model reference), X06 (low value at min lot) |
| ELIMINATE | P04 HRP (pointless with ≤4 positions), P05 Kelly (conflicts with fixed 1% rule; estimation error), X01 Almgren-Chriss (institutional size), X02 Avellaneda-Stoikov (needs market making), X04 (institutional equity costs, not retail CFD) |

## 3. Verification log

| ID | Status | What was opened |
|---|---|---|
| P01 | VERIFIED | Published JPM PDF (Duke-hosted), 21 pp |
| P02 | VERIFIED | Published JF PDF (Moreira & Muir); Cederburg et al. 2020 abstract + intro snippets (ScienceDirect); Liu, Tang & Zhou 2019 abstract (Semantic Scholar); Hofer replication page (not peer-reviewed) |
| P03 | VERIFIED | Author working paper May 2009 (Roncalli site); JPM 2010 not opened |
| P04 | PARTIALLY VERIFIED | Bibliography confirmed; claims only from Wikipedia |
| P05 | CITATION PROBLEM | Catalogue URL is the ERC paper. Thorp 2006 chapter read instead |
| P06 | PARTIALLY VERIFIED | Kaminski & Lo 2014 abstract/intro (ScienceDirect). Catalogue URL is the Man vol-targeting page |
| P07 | PARTIALLY VERIFIED | Practitioner rule; arithmetic re-derived |
| P08 | UNVERIFIED | Source identified (Baltas & Kosowski) but not opened |
| X01, X02 | UNVERIFIED | Bibliography only |
| X03 | PARTIALLY VERIFIED | Working paper version (April 2015) |
| X04 | PARTIALLY VERIFIED | AQR abstract |
| X05 | VERIFIED | Author PDF Aug 2015 |
| X06 | PARTIALLY VERIFIED | pysystemtrade buffering.py source |

Exact quotes and table references are in findings.json.

Key verified points:
- Harvey et al. 2018, conclusion: Sharpe effect of volatility scaling is "negligible" for "fixed income, currencies, and commodities"; it "reduces the likelihood of extreme returns" across asset classes — "one unambiguous effect".
- Moreira & Muir Table I: market alpha 4.86%, momentum 12.51%, FX carry 2.78%. Cederburg et al.: volatility-managed portfolios "do not systematically outperform" in direct comparisons; real-time versions "generally earn lower certainty equivalent returns and Sharpe ratios"; significant Sharpe gains "concentrated among momentum-related strategies".
- Thorp 2006 §7.3: half-to-full estimated Kelly "offers protection against g ≤ 0 with a reduction of g that is likely to be no more than 25%".
- Kaminski & Lo 2014: stop-loss rules "always decrease expected returns" under a random walk, can add value under momentum.
- Novy-Marx & Velikov: buy/hold spread is the most effective cost mitigation; few anomalies with >50% monthly turnover survive costs.

## 4. Min-lot feasibility re-check

Recomputed from the Gate 1 Yahoo daily files (feasibility_recheck.py → feasibility_recheck.json). Under Gate 1's contract assumptions every figure matches feasibility.json exactly.

Contract assumptions (must be confirmed in the owner's own MT5 Symbol Specification; specs differ by broker and entity):

| Scenario | FX | XAUUSD | XAGUSD | Oil | NatGas | BTCUSD |
|---|---|---|---|---|---|---|
| G1 (Gate 1) | 100,000/lot, min 0.01 | 100 oz, min 0.01 | 5,000 oz, min 0.01 | 100 bbl, min 0.01 | 10,000 MMBtu, min 0.01 | 1 BTC, min 0.01 |
| IC (IC Markets commodity sheet, modified 2024-07, Bahamas entity; crypto sheet) | same | 100 oz, min 0.01 | **1,000 oz**, min 0.01 | 100 bbl, **min 0.5** | 10,000, **min 0.5** | 1 BTC, min 0.01 |
| CENT (Exness Standard Cent help centre: 1 cent lot = 0.01 standard lot, min 0.01 cent lot; gold cent contract 1 oz per cent lot per a secondary broker-spec comparison) | 10 units at min | 0.01 oz | 0.1 oz (if 1,000 oz std) | 0.01 bbl | 1 MMBtu | 0.0001 BTC |

Loss at the minimum trade size, $ and % of $500:

| Instrument | D1 ATR14 | G1 1xATR | G1 1.5xATR | IC 1xATR | IC 1.5xATR | CENT 1.5xATR |
|---|---|---|---|---|---|---|
| EURUSD | 67 pips | $6.73 | $10.10 (2.0%) | same | same | $0.10 |
| GBPUSD | 81 pips | $8.07 | $12.10 (2.4%) | same | same | $0.12 |
| AUDUSD | 59 pips | $5.91 | $8.86 (1.8%) | same | same | $0.09 |
| USDJPY | 69 pips | $4.26 | $6.39 (1.3%) | same | same | $0.06 |
| GBPJPY | 132 pips | $8.13 | $12.19 (2.4%) | same | same | $0.12 |
| EURGBP | 30 pips | $3.77 | $5.65 (1.1%) | same | same | $0.06 |
| XAUUSD | $89.8 | $89.77 (18%) | $134.66 (27%) | same | same | $1.35 (0.3%) |
| XAGUSD | $1.29 | $64.63 | $96.94 (19%) | $12.93 | $19.39 (3.9%) | $0.19 |
| USOIL | $2.78 | $2.78 | $4.17 (0.8%) | **$138.89** | **$208.34 (42%)** | $0.04 |
| UKOIL | $2.92 | $2.92 | $4.38 (0.9%) | **$146.04** | **$219.05 (44%)** | $0.04 |
| NATGAS | $0.197 | $19.71 | $29.57 (5.9%) | **$985.71** | $1,478.57 | $0.30 |
| BTCUSD | $2,269 | $22.69 | $34.03 (6.8%) | same | same | $0.34 |

Caveats: ATR is the last 14 daily bars; the 6-month median ATR is higher for USDJPY, gold, silver and oil, so feasibility is somewhat worse on a typical day. Costs are excluded, so real stop losses are larger. BTC daily ATR ~4.5% of a ~$50k price is what the stored data shows.

Conclusion under the IC specification: at 1% risk on $500, with daily-horizon stops, **no instrument passes a 1.5x D1 ATR stop**. USDJPY (1x ATR $4.26) and EURGBP (1x ATR $3.77) pass a 1x ATR stop. Oil, which Gate 1 marked feasible, fails badly if the broker's minimum is 0.5 lot.

### Owner options (decisions for the owner; none recommended as a loosening)

**(a) Larger capital.** Capital at which the minimum trade's loss equals 1%:

| Instrument | 1x ATR stop | 1.5x ATR stop |
|---|---|---|
| EURUSD | $673 | $1,010 |
| GBPUSD | $807 | $1,210 |
| AUDUSD | $591 | $886 |
| USDJPY | $426 | $639 |
| GBPJPY | $813 | $1,219 |
| EURGBP | $377 | $565 |
| XAUUSD | $8,977 | $13,466 |
| XAGUSD (IC 1,000 oz) | $1,293 | $1,939 |
| USOIL (IC min 0.5) | $13,889 | $20,834 |
| UKOIL (IC min 0.5) | $14,604 | $21,905 |
| NATGAS (IC min 0.5) | $98,571 | $147,857 |
| BTCUSD | $2,269 | $3,403 |

Under Gate 1's 0.01-lot oil assumption oil needed only ~$280–$440; that depends entirely on the broker minimum.

**(b) Brokers with smaller minimum exposure.** Cent accounts: IC's cent-account page says cent positions are "1/100 the value" and lists cent metals, energies, BTC and ETH; Exness Standard Cent defines 1 cent lot = 0.01 standard lot with minimum 0.01 cent lot, and lists XAU, XAG, oil and BTC cent symbols. On that basis every instrument in the table fits 1% risk with 1.5x ATR stops (largest is gold at $1.35). Caveats: IC says cent accounts come "at the cost of a slightly wider spread"; cent contract sizes and minimums must be checked per symbol; availability depends on the broker entity and the client's jurisdiction/regulator; a third-party site claims IC has no cent account, contradicted by IC's own page. Regulatory protection and execution quality should be checked before relying on this.

**(c) Restrict the universe.** Under standard 0.01-lot specs, only FX pairs with stops at or below roughly 0.6–1.3x D1 ATR fit $5 (intraday H1/M15 horizons), plus USDJPY and EURGBP at about 1x ATR. Metals, gas, BTC and (at IC) oil would be excluded. This keeps all controls intact but narrows diversification.

**(d) Wider risk % — presented only as an option, not recommended.** To fit a 1.5x ATR stop at the minimum size, risk per trade would have to be about 2.0% EURUSD, 2.4% GBPUSD, 1.8% AUDUSD, 1.3% USDJPY, 2.4% GBPJPY, 1.1% EURGBP, 27% gold, 3.9% silver (IC), 42% WTI (IC), 6.8% BTC. This breaches the owner's 1% rule, and for gold, oil and BTC it also breaches the 2% aggregate and 2.5% daily limits. It is recorded only because the brief asked for the option to be quantified.

Portfolio caps unchanged: 2% aggregate = $10 allows at most two full-risk trades; 2.5% daily drawdown = $12.50 is less than two full stop-outs plus costs and gaps.

## 5. Retail MT5 cost assumptions for Gate 3 (proposed, to be replaced by the owner's broker data)

Source: IC Markets public pages (Raw Spread vs Standard average spreads; commodity and crypto specification sheets). Broker-published averages, not measured from the owner's account.

| Class | Spread assumption | Commission | Round-trip cost at minimum size |
|---|---|---|---|
| FX majors (raw) | EURUSD avg 0.01 pip raw; Standard avg 0.1 pip | Raw: $3.50/lot/side = $7/lot round turn → $0.07 at 0.01 lot | ~$0.07 (1.4% of $5) |
| FX crosses (raw) | GBPJPY avg 0.82 pip, EURGBP 0.27 pip raw | same | ~$0.10–0.12 (2.1–2.4% of $5) |
| Gold | avg 0.09 (raw) | $7/lot RT on raw | ~$0.16 at 0.01 lot |
| Silver | avg 0.03 | $7/lot RT | ~$0.37 at 0.01 lot (IC 1,000 oz) |
| Oil | avg 0.034 | none listed | ~$1.70 at IC min 0.5 lot |
| NatGas | avg 0.004 | none listed | ~$20 at IC min 0.5 lot |
| BTCUSD | avg 12.01 USD | none listed | ~$0.12 at 0.01 lot |

Other costs:
- Swaps: charged daily, with a triple charge on one weekday (Exness: triple swap covers the weekend). IC crypto sheet: BTC swap "in percentage terms (-15.00%). Triple on Friday". Swap rates change daily; Gate 3 should record the broker's swap table rather than assume a constant.
- Slippage: no reliable public retail statistic found. Propose Gate 3 stress cases: base = spread only; stressed = spread ×2 plus 0.5–1 pip FX slippage (assumption, not measured); stops filled at the worse of stop price or gap open.
- Weekend gaps (approximate, from Yahoo daily opens, |Monday open − previous close|, 26 weekends): median EURUSD 17.5 pips, GBPUSD 18.7, gold $10.1, silver $0.53, WTI $0.66; maxima EURUSD 80 pips, GBPJPY 289 pips, gold $61.8. A third-party study (fxbacktest.app, 835 weekends) reports a median EURUSD weekend gap of 6.5 pips and 90th percentile 31.8 pips; my daily-bar measure is larger, likely because of differing definitions and daily-open conventions. Treat gap risk as fat-tailed; BTC trades continuously so has no weekend close.
- Spreads widen at rollover, news and the weekly open (broker pages say so qualitatively; Karnaukh et al. show FX liquidity falls in stress).

## 6. Proposed Gate 3 data sources (free only; nothing purchased or downloaded beyond checks)

| Source | Use | Caveats |
|---|---|---|
| Owner's MT5 terminal history (broker export) | Primary: broker-specific OHLC, spreads if ticks exported, contract specs | History depth and timezone depend on broker; server time often GMT+2/+3 |
| Dukascopy historical data (free tick bid/ask) | FX, metals, some commodities; spread estimation | One broker's feed; not the owner's broker |
| HistData.com (free 1-minute FX) | FX intraday | Bid-only or limited quote data; gaps |
| Yahoo Finance chart API (already used in Gate 1) | Daily proxy | Futures proxies for CFDs, roll jumps, daily-open conventions, occasional bad bars |
| FRED / EIA | WTI, Brent, Henry Hub spot daily | Spot, not CFD; no intraday |
| Binance public data (data.binance.vision) | BTC klines/trades | Exchange spot, differs from broker BTC CFD; 24/7 calendar |
| Central bank policy rates | Swap/carry approximation | Not broker swap |

Quality checks for Gate 3: timezone normalisation to UTC, weekend/holiday handling, duplicate and missing bars, futures roll adjustment for commodity proxies, and comparison of at least two sources per instrument.

## 7. Compatibility notes

- P01, P02 and P07 overlap: all scale exposure by volatility or stop distance. Use one sizing rule (P07 fixed risk with ATR stop) plus P01 as a portfolio-level volatility scaler only if lot granularity allows.
- P03/P08 are risk-budget allocation rules on top of P07; they matter only with more than one open position.
- P06 overlaps the owner's hard daily drawdown limit; it can only tighten it.
- X05 and X06 are evaluation/turnover rules, compatible with all signal families.

## 8. Open questions

1. Which broker and entity will the owner use, and what are its MT5 contract sizes and minimum lots (especially oil and silver)?
2. Are cent accounts acceptable to the owner, given jurisdiction and regulation?
3. Holding horizon: daily-horizon stops vs intraday stops change FX feasibility.
4. P08 and HRP primary sources remain unread.

## 9. Sources (deduplicated)

- HarveyEtAl2018 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3175538 (PDF: https://people.duke.edu/~charvey/Research/Published_Papers/P135_The_impact_of.pdf)
- MoreiraMuir2017 — https://doi.org/10.1111/jofi.12513 (PDF: https://amoreira2.github.io/alan-moreira.github.io/VolPortfolios_published.pdf)
- CederburgEtAl2020 — https://www.sciencedirect.com/science/article/abs/pii/S0304405X2030132X
- LiuTangZhou2019 — https://doi.org/10.3905/jpm.2019.1.107
- BarrosoDetzel2021 — cited via ScienceDirect related-article abstract on the Cederburg page
- HoferReplication — https://www.carlohofer.com/projects/volatility-managed-portfolios/
- MaillardRoncalliTeiletche2010 — http://www.thierry-roncalli.com/download/erc.pdf
- LopezDePrado2016 — https://doi.org/10.3905/jpm.2016.42.4.059 (secondary: https://en.wikipedia.org/wiki/Hierarchical_Risk_Parity)
- Thorp2006 — https://gwern.net/doc/statistics/decision/2006-thorp.pdf
- KaminskiLo2014 — https://www.sciencedirect.com/science/article/abs/pii/S138641811300030X
- BaltasKosowski — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091
- AlmgrenChriss2001 — doi 10.21314/jor.2001.041
- AvellanedaStoikov2008 — doi 10.1080/14697680701381228
- KarnaukhRanaldoSoderlind2015 — https://ux-tauri.unisg.ch/RePEc/usg/sfwpfi/WPF-1315.pdf
- FrazziniIsraelMoskowitz2018 — https://www.aqr.com/Insights/Research/Working-Paper/Trading-Costs
- NovyMarxVelikov2016 — https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf
- CarverPysystemtrade — https://github.com/robcarver17/pysystemtrade/blob/develop/systems/buffering.py
- ICMarketsAccounts — https://www.icmarkets.com/global/en/trading-accounts/overview
- ICMarketsForexSpreads — https://www.icmarkets.com/global/en/trading-markets/forex
- ICMarketsSpreads — https://www.icmarkets.com/global/en/trading-pricing/spreads
- ICMarketsCommodities — https://cdn.icmarkets.com/uploads/SCB/Commodity-Specification-Sheet.pdf
- ICMarketsCrypto — https://cdn.icmarkets.com/uploads/Cryptocurrency-CFD-Product-Specification-Sheet.pdf
- ICMarketsCent — https://www.icmarkets.com/global/en/trading-accounts/cent-account
- ExnessCent — https://get.exness.help/hc/en-us/articles/17537782786588-Standard-Cent-account
- ExnessForex — https://www.exness.com/forex/ (triple swap statement)
- MidasGridGoldSpecs (secondary) — https://midasgrid.com/blog/xauusd-lot-size-contract-pip-value.html
- FxBacktestWeekendGaps (third-party) — https://fxbacktest.app/research/weekend-gap-statistics/
