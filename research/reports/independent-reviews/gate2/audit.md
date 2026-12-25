# Project APEX — Gate 2 Independent Research Audit (APEX-G2-Z, Agent 12)

Date: 25 Dec 2026 (GMT). Research only: no backtests, code, repo or git changes. Specialist folders were read, not edited.
Companion files: `audit.json` (per-entry verdicts), `exness_specs_check.md` (broker specs), `sources/` (auditor's own downloads).

## 1. Summary

- All 77 catalogue entries were reviewed. Verdicts: **66 CONFIRM, 11 CHALLENGE, 0 OVERTURN**.
- Challenged: T02, T08, T09, T12 (A); M02, M08, M09 (B); R04, R09 (C); P01, P08 (E).
- No elimination was overturned. No specialist fabricated a quoted metric: every headline figure I re-opened matched the source.
- The problems are about interpretation and consistency, not arithmetic:
  1. Two of the four ADVANCE labels (T02, P01) overstate what the evidence supports for APEX's markets and constraints.
  2. The other two ADVANCE labels (P07, X05) are a sizing rule and an evaluation rule, not strategies.
  3. The feasibility picture depends on the broker. Specialist E used IC Markets. The owner has since named Exness, and Exness specs differ.
- After deduplication, the conditional list is mostly components, variants and diagnostics. The number of distinct strategy hypotheses that could plausibly reach Gate 3 is small: trend (T02 reference), FX carry (M03), FX Bollinger reversion (R09), FX cointegration pairs (R04, weak), plus overlays.

## 2. Citation check log

| # | Claim checked | Source re-opened by auditor | Result |
|---|---|---|---|
| 1 | HOP 2017 net Sharpe 0.76 (1880–2016), 0.41 (2010–2016) | HOP JPM PDF, Exhibits 1–2 read as page images | **Accurate.** 0.76 is "Sharpe Ratio, Net of Fees and Costs". Exhibit 2 full sample gross: 1m 1.38 (lagged 0.45), 3m 1.19 (0.64), 12m 1.32 (1.04); 2010–2016: 0.06, 0.30, 0.73. Per-market average Sharpe "approximately 0.4" confirmed in text. |
| 2 | HLWZ 2020: 47/55 assets t<1.65; pooled t 4.34 vs 12.53 / 4.83 | HLWZ JFE 135(3) PDF | **Accurate.** Table 9 TSM Sharpe: EUR/USD 0.03, GBP/USD 0.00, Gold 0.12 confirmed. |
| 3 | LRV carry HML net 4.83%, Sharpe .54 | LRV NBER WP 14082 (Wayback copy) | **Accurate.** Table 1: HML with b-a, all countries 4.83%, SR 0.54; developed 3.46%, SR 0.40. Sample 11/1983–03/2008. Working-paper version. |
| 4 | Harvey et al. 2018: negligible Sharpe effect for FX/commodities | Harvey et al. JPM PDF | **Accurate.** Intro: "bonds, currencies, and commodities ... negligible"; conclusion: "fixed income, currencies, and commodities". Tail-risk reduction "one unambiguous effect". |
| 5 | Do & Faff 2012: ~30 bp/month, largely unprofitable after 2002 | SSRN 1707125 abstract (SSRN API) and OpenAlex abstract of JFR 2012 | **Accurate.** Sample 1963–2009. |
| 6 | Coakley et al. 2016 Bollinger/RSI robust to snooping | Coakley et al. IRFA 45 (2016) PDF | **Accurate, with caveats.** BB rule is contrarian. RSI rule is implemented as continuation (supports R10 elimination). Text: "we do not use transaction costs". Sample period differs inside the paper (abstract 1996:10; introduction 1997:10). |
| 7 | Osler 2000: 60.8% vs 56.2% | Osler FRBNY EPR PDF | **Accurate** (Table 8). |
| 8 | L02: 0.912 vs 0.861 at 10 bp | Lim, Zohren & Roberts arXiv 1904.04912 | **Accurate.** Exhibit 8, c = 10 bps: LSTM+Reg 0.912, Sgn(Returns) 0.861, LSTM −5.313. |
| 9 | L03: FX Sharpe negative between 1.0 and 1.5 bp | Wood et al. arXiv 2112.08534 Exhibit 10 | **Accurate.** |
| 10 | M02: developed FX momentum "basically non-existent" after costs | BIS WP 366 Table A.13 | **Quote accurate, summary overstated.** MOM(3,1) = 3.32% [t 2.05] after costs in 15 developed countries. |
| 11 | Novy-Marx & Velikov cost rule (X05) | NMV working paper Aug 2015 | **Accurate.** |
| 12 | Mahadzva 2026 SMC (SSRN 7430998) | SSRN metadata API abstract (PDF still blocked) | **Consistent with C.** "no evidence that ICT/SMC concepts work as literally taught"; sweeps chose continuation in 65 of 66 fold-selections; CHoCH+FVG fade EURUSD H1 p = 0.0192 (holdout 60 trades, PF 1.50), AUDUSD H1 p = 0.0074; both fail DSR "at every defensible count". C's "63 trades" is the OOS count from the SetupBook summary, not the holdout. |
| 13 | Mahadzva 2026 ORB (SSRN 7435081) | SSRN metadata API abstract | **Consistent.** All four ORB combinations lose OOS and on holdout; zero combinations clear the validation bar. |
| 14 | Babayans 2026 (SSRN 7608245) | SSRN metadata API abstract | **Consistent.** "Timing contributes nothing". Net positive only in 2021–2026, never significant. Author declares he developed the indicator and teaches SMC courses. Also: "A trend filter alone is not a viable strategy once financing is charged" (gold, 1-minute). |
| 15 | Tangirala 2026 | Author project page | **Consistent.** None of 44 detectors beats random entry; for two liquidity-sweep detectors a 30–50 bp edge cannot be ruled out. S&P 500 daily, not FX. |

### Flagged citation mismatches (all confirmed)

| Entry | Gate 1 URL resolves to | Confirmed by |
|---|---|---|
| Q03 | Avellaneda & Lee (2010), "Statistical arbitrage in the US equities market", QF | Crossref DOI 10.1080/14697680903124632 |
| L07 | López de Prado, "Building Diversified Portfolios that Outperform Out-of-Sample" | Crossref, SSRN 2708678 |
| P05 | Maillard, Roncalli & Teïletche, "The Properties of Equally Weighted Risk Contribution Portfolios", JPM 36(4) 60–70 | Crossref |
| P06 | Man Group "The impact of volatility targeting" page | Catalogue URL |
| M01 | Asness, Moskowitz & Pedersen (2013), "Value and Momentum Everywhere" | Crossref DOI 10.1111/jofi.12021 |
| T10 | Man Group "The impact of volatility targeting" page (same URL as P06) | Catalogue URL |

Minor error: B cites Hutchinson et al. (2022) IRFA as volume 76; Crossref gives volume 83.

## 3. Bias findings

- **Diversification / breadth bias.** T02's 0.76 and the ML trend models' headline Sharpes are portfolio results across ~50–88 markets. APEX can hold at most 2 full-risk positions. Specialists flag this, but T02 still carries an ADVANCE label.
- **Static-tilt vs timing.** HLWZ show TSM performs about the same as a historical-mean strategy. Any trend survivor must beat that benchmark in Gate 3. A records this; it should be a formal Gate 3 acceptance condition.
- **Look-ahead.** No look-ahead found in the audited primary results. M10's full-sample normalisation was correctly flagged by B. HOP Exhibit 2 shows short-horizon signals are very sensitive to a one-month lag (1m 1.38 → 0.45).
- **Survivorship.** HOP's 67 markets and crypto multi-coin portfolios carry selection concerns; crypto evidence (T09) is a top-20 rotation.
- **Multiple testing.** Technical-rule studies (HSZ, Coakley) and SMC preprints handle snooping explicitly. R04's FX cointegration paper has no multiple-testing adjustment.
- **Gross-of-cost evidence.** Coakley (R09) excludes costs. MOP figures are gross. Retail swaps/financing are missing from carry and pairs evidence.
- **Equity-to-FX transfer.** M08 (US equity momentum), Q01/Q02 (equity indices), P02 (mostly equity factors), pairs decay (US equities), Tangirala (S&P 500). Transfers are labelled by specialists in most cases; M08 is the weakest.
- **Practitioner sources as evidence.** T05 (Carver blog), M04 post-2013 decay (Alpha Architect blog), SMC practitioner tests (Tickfloor, Markus, Puravida), R03 (Papers With Backtest), X06 (code). Acceptable as context, not as primary evidence. Puravida's small positive SMC profit factors are minority evidence only.
- **Vendor authorship.** HOP (AQR) and Harvey et al. (Man Group) are written by firms that sell these strategies. A and E note this.
- **Unrealistic execution.** Academic carry uses interbank forward bid-ask; retail MT5 swaps include broker markups and can be negative on both sides (B). Babayans shows financing can make a trend filter unviable on gold intraday.

## 4. Cross-specialist conflicts → proposed disagreement register

| ID | Topic | Positions | Auditor note / proposed resolution |
|---|---|---|---|
| DR-01 | Broker feasibility basis | A, B, C use Gate 1 assumptions (oil 100 bbl/lot, min 0.01). E uses IC Markets (oil/gas min 0.5 lot; silver 1,000 oz). Owner now names **Exness**. | Exness Help Center: USOIL/UKOIL **1000 BBL** per lot, min 0.01 → 10 bbl at min lot; silver 5000 oz; gold 100 oz; min 0.01 throughout. Standard-account 1x D1 ATR loss at min lot: oil ≈ $27.8 / $29.2, silver $64.63, gold $89.77, BTC $22.69. Only USDJPY ($4.26) and EURGBP ($3.77) fit $5 at 1x ATR. Recompute all feasibility on Exness specs. See `exness_specs_check.md`. |
| DR-02 | Cent account coverage | E: cent accounts make every instrument fit. | Exness Standard Cent lists XAU, XAG, oil and BTC cent symbols, but **not natural gas**. Gold cent ≈ $1.35 at 1.5x ATR confirmed via secondary spec comparison. Silver and oil cent contract sizes not confirmed per symbol. Cent spreads "from 0.3 pips". Owner decision. |
| DR-03 | Oil feasibility for M09 and trend | B: WTI/Brent pass min-lot under 100-bbl assumption. A: oil "depending on contract size". | On Exness Standard oil fails (≈ $28–29 at 1x ATR). M09's feasibility premise does not hold on Exness Standard. |
| DR-04 | Volatility scaling | A: T01/T02 are vol-scaled TSMOM. B: M08 vol-scaled momentum conditional overlay (equity evidence). E: P01 ADVANCE as tail overlay; P02 conditional; cites Cederburg and Barroso & Detzel critiques. | Same mechanism counted in three places. HLWZ cite Kim et al. (2016) that TSM profits are driven by volatility scaling, while Harvey et al. find negligible Sharpe effect for FX/commodities. Resolve as one overlay question for Gate 3; test scaled vs unscaled on APEX instruments. |
| DR-05 | Trend vs momentum overlap | A: T01/T02/T04/T05/T08 are one exposure. B: M04 includes time-series analogues; M02 time-series analogue overlaps A. D: L02/L03/L06 are ML versions of TSMOM. | Count one trend exposure. Do not count M04, T01, T04, T05, T08 as separate survivors. |
| DR-06 | Trend + carry (T12) | A: conditional, unverified, deferred to B. B: did not assess the combination directly. | Record as a combination hypothesis for Gate 3, not a survivor. |
| DR-07 | P08 vs T04 | E: P08 correlation-aware exposure limits, source Baltas & Kosowski, unread. A: T04 same paper, trend design guidance. | Same source; count once. P08 conditional is unsupported as an exposure-limit rule. |
| DR-08 | Stop-loss evidence | A and E both use Kaminski & Lo (stops help only with momentum). | Consistent; same source, count once. |
| DR-09 | Hutchinson 2022 | A cites RIBAF 63 "Technical trading rule profitability in currencies: It's all about momentum" (0.66 → 0.06). B cites IRFA "Are carry, momentum and value still there in currencies?" (+0.39 → −0.32). | Two different papers by the same author team. Not double counting, but not independent teams. |
| DR-10 | Scoring vs disposition | M07 score 70 (conditional diagnostic); P07 score 62 (ADVANCE, evidence 8/20); T08 44 conditional vs B05 37 eliminated (same idea); R11 53 eliminated. | Scores are not comparable across specialists as a ranking of tradability. Director should rank by disposition category (strategy / component / diagnostic / rule), not by total score. |

## 5. Source-level deduplication

- Trend exposure cluster: T01, T02, T04, T05, T08, T10, T11, B05, T09 (crypto), plus ML trend L02, L03, L06. One exposure.
- Volatility scaling cluster: P01, P02, M08, and the vol-scaling embedded in T01/T02. One overlay question.
- Round-number S/R: S01 and S02, same author (Osler). One component.
- Baltas & Kosowski: T04 and P08. One source.
- Kaminski & Lo: A (stops) and E (P06). One source.
- Channel breakout: T08 and B05. One variant.
- Carry: M03 and M09 share the carry concept; T12 combines trend and carry.
- Practitioner SMC tests are reused across S04–S09; they are not independent confirmations per concept.

## 6. Recommended changes to ADVANCE / CONDITIONAL lists

**ADVANCE (specialists): T02, P01, P07, X05**

| ID | Audit recommendation | Reason |
|---|---|---|
| T02 | Keep as the trend reference for Gate 3, relabelled **conditional on Gate 3**: must beat historical-mean benchmark; must be feasible on instruments that pass min-lot under Exness specs or a cent account. | Accurate evidence, but portfolio-level, weakened post-2010, weak per-asset on our instruments. |
| P01 | Downgrade to **conditional overlay**. | No Sharpe benefit for FX/commodities per the source; lot granularity blocks scaling on standard accounts; overlaps M08/P02. |
| P07 | Keep as **baseline sizing rule**, not a strategy survivor. | Owner's mandated rule. |
| X05 | Keep as **Gate 3 evaluation rule**, not a strategy survivor. | Methodological rule. |

**CONDITIONAL changes**

- T08: demote to trend-signal variant (same status as B05).
- T09: park; BTC infeasible on Exness Standard.
- T12: record as T02 + M03 combination hypothesis.
- M08: merge into the P01 overlay question.
- M09: park on Exness Standard (oil fails min lot); reopen only with cent account or capital change.
- R04: keep as low-priority hypothesis only.
- R09: keep conditional only with cost-inclusive and 1:2.5 R:R test.
- P08: keep as portfolio note only; unverified and duplicates T04.
- M02 (eliminated): keep eliminated as a standalone cross-sectional strategy, but correct the reason and record the MOM(3,1) developed-currency result.

## 7. Minority findings that must stay visible

1. HLWZ 2020: TSM profit is real historically but close to a historical-mean strategy; per-asset predictability weak.
2. HOP 2017: 2010–2016 net Sharpe 0.41; 1-month signal gross Sharpe 0.06 in that decade.
3. BIS WP 366 Table A.13: developed-currency MOM(3,1) 3.32% [t 2.05] after costs.
4. Mahadzva 2026: CHoCH+FVG fade significant OOS on EURUSD/AUDUSD H1 before deflation, but fails DSR.
5. Mahadzva 2026: liquidity sweeps predict continuation, not reversal (65/66).
6. Tangirala 2026: a 30–50 bp edge for two liquidity-sweep detectors cannot be ruled out (S&P 500 daily).
7. Puravida practitioner tests: small positive profit factors for some SMC setups, small samples.
8. Babayans 2026: "A trend filter alone is not a viable strategy once financing is charged" (gold intraday).
9. Harvey et al. 2018 vs Kim et al. 2016 (via HLWZ): conflicting views on whether volatility scaling adds Sharpe for trend/FX/commodities.
10. Cederburg et al. 2020 and Barroso & Detzel 2021: volatility-managed portfolios often fail to improve real-time, cost-adjusted performance.
11. Hutchinson et al. 2022 (IRFA): carry/momentum/value OOS Sharpe fell from +0.39 to −0.32 (abstract only).

## 8. Top issues for the director

1. Recompute feasibility on **Exness** specs: oil is 1000 BBL/lot; natural gas is not on Standard Cent. This changes M09 and any oil/trend assumption.
2. Decide how to label T02 and P01: both are overstated as ADVANCE for APEX's markets and constraints.
3. Separate strategies from rules/overlays/diagnostics before counting toward the 10–15 target (P07, X05, M07, M08, P01, Q04, Q05).
4. Resolve volatility-scaling overlap and the Harvey vs Kim conflict as one Gate 3 test.
5. Correct M02's elimination rationale and keep the MOM(3,1) minority result visible.
