# Project APEX — Gate 2 Specialist C report (APEX-G2-C)

Scope: R01–R12 (mean reversion, pairs, cointegration, z-score, Bollinger/RSI, intraday reversion) and S01–S09 (market structure, SMC, S/R, session effects). Research only: no backtests, no code, no repo changes.

## Summary
- 21 entries reviewed. ADVANCE: **0**. CONDITIONAL: **4** (R04 FX cointegration pairs, R09 Bollinger/z-score reversion, S01/S02 objective round-number support/resistance as a component). ELIMINATE: **17**.
- Verification: VERIFIED 8, PARTIALLY VERIFIED 12, UNVERIFIED 1, CITATION PROBLEM 0 (see counts).
- Nothing in this scope is strong enough to ADVANCE on its own. The conditional items are components or hypotheses that still need cost-inclusive Gate 3 tests.

Counts: VERIFIED 8 (R02, R03, R04, R05, R06, R11, S01, S09); PARTIALLY VERIFIED 12 (R01, R07, R08, R09, R10, S02, S03, S04, S05, S06, S07, S08); UNVERIFIED 1 (R12); CITATION PROBLEM 0.
"Verified" here means the quoted metric was read in the primary abstract or full text. Several SSRN PDFs were behind a bot wall, so for those I used publisher repository abstracts or full texts hosted elsewhere.

## Recommendations

| ID | Name | Rec. | Verification | Rescore | One-line reason |
|---|---|---|---|---|---|
| R04 | Cointegration pairs (FX) | CONDITIONAL | VERIFIED | 49 | FX cointegration screen improves Sharpe vs naive pairs, but ~0.49%/yr unlevered, swaps omitted, two-leg min-lot granularity |
| R09 | Bollinger / z-score reversion | CONDITIONAL | PARTIALLY VERIFIED | 51 | FX BB rules survive data-snooping tests, but the study excludes transaction costs |
| S01 | S/R levels in FX | CONDITIONAL | VERIFIED | 49 | Bounce frequency 60.8% vs 56.2% artificial; informational, not shown profitable; use as filter only |
| S02 | Order clustering at round numbers | CONDITIONAL | PARTIALLY VERIFIED | 50 | Mechanism for S01; same author; count once with S01 |
| R01 | Distance pairs | ELIMINATE | PARTIALLY VERIFIED | 45 | Equity edge decayed after 2002/2009 |
| R02 | Pairs decay | ELIMINATE | VERIFIED | 44 | Diagnostic, confirms decay |
| R03 | ETF pairs replication | ELIMINATE | VERIFIED | 30 | Negative 2010–2026 after costs |
| R05 | Copula pairs | ELIMINATE | VERIFIED | 37 | ~5 bp/month after costs |
| R06 | OU residual stat arb | ELIMINATE | VERIFIED | 42 | Needs broad equity cross-section; degraded after 2003 |
| R07 | Gold–silver ratio | ELIMINATE | PARTIALLY VERIFIED | 29 | Unstable cointegration; both legs infeasible at min lot |
| R08 | Short-horizon reversal | ELIMINATE | PARTIALLY VERIFIED | 34 | Weekly FX shows momentum not reversal; intraday reversal negative after costs |
| R10 | RSI reversion | ELIMINATE | PARTIALLY VERIFIED | 37 | No verified contrarian-RSI evidence; FX RSI study used continuation rules, no costs |
| R11 | FX fixing seasonality | ELIMINATE | VERIFIED | 53 | Robust pattern, negative after costs for liquidity takers; keep as execution-timing note |
| R12 | VWAP reversion | ELIMINATE | UNVERIFIED | 27 | Practitioner win rate only |
| S03 | Algorithmic chart patterns | ELIMINATE | PARTIALLY VERIFIED | 39 | Information content in equities, no costed rule |
| S04 | FVG | ELIMINATE | PARTIALLY VERIFIED | 31 | Contradictory/negative independent tests |
| S05 | Order blocks | ELIMINATE | PARTIALLY VERIFIED | 30 | No better than placebo candles |
| S06 | Liquidity sweeps | ELIMINATE | PARTIALLY VERIFIED | 34 | FX test favours continuation, not reversal |
| S07 | BoS / CHoCH | ELIMINATE | PARTIALLY VERIFIED | 30 | Negative crypto test; overlaps breakouts |
| S08 | Silver Bullet / kill zones / OTE | ELIMINATE | PARTIALLY VERIFIED | 26 | No verified positive evidence |
| S09 | SMC combined setup | ELIMINATE | VERIFIED | 22 | 38 trades |

## Key questions

### Pairs-trading decay
- GGR (2006) abstract: "average annualized excess returns of up to 11%" for self-financing pairs portfolios, US stocks 1962–2002.
- Do & Faff (2010) abstract: "confirm a continuation of the declining trend in profitability" to June 2008; decline attributed to less reliable convergence, not hedge-fund activity.
- Do & Faff (2012) abstract: after commissions, impact and short fees, "risk-adjusted return of about 30 basis points per month" for refined industry pairs, and pairs and industry-relative reversal "largely unprofitable after 2002".
- Independent replication (RStudio-pubs, secondary): post-2009 monthly excess ~0.04–0.07%, "essentially zero".
- PWB sector-ETF replication: 3.63%/yr in 2000–2009, −0.50%/yr 2010–2019, −1.31%/yr 2020–2026 after 5 bp/leg.
- Rad, Low & Faff (2016): after costs 38/33/5 bp per month for distance/cointegration/copula; distance and cointegration opportunities "reduced considerably" from 2009.

### FX/commodity spread viability
- FX: Lemishko, Landi & Caicedo-Llano (2024, SSRN) — cointegration-screened pairs on 7 USD crosses, 2007–2025, 2 bp cost: Sharpe 0.55 vs −0.04 at threshold 1, but annual return 0.49%; swaps excluded; no multiple-testing adjustment. Working paper, not peer reviewed.
- XAU/XAG: Baur & Tran (2014) find cointegration but "influenced by bubble-like episodes and financial crises". Caporale et al. (2026): break in late 2017; no stable long-run equilibrium full-sample. No costed ratio-trading study found. Both legs infeasible at 0.01 lot (1x D1 ATR loss $89.77 gold, $64.63 silver vs $5).
- WTI/Brent: Quantpedia summary of the source strategy: "OOS back-test shows slightly negative performance". Lubnau & Todorova (2015) find profitable Bollinger mean reversion on energy *calendar* spreads after costs, which is a different spread and needs futures term structure.
- AUD/NZD: no primary academic trading study located; only practitioner pages.

### Short-horizon FX reversal after costs
- Raza, Marshall & Visaltanachoti (2014): 1–4 week FX returns show momentum, not reversal (up to 9% p.a., costs not reported).
- Krohn, Mueller & Whelan (2024): W-shaped intraday USD pattern around Tokyo/ECB/London fixes, ~2 bp per leg, but "transaction cost adjusted returns are significantly negative" for liquidity demanders (Table X).

### SMC / price action: objective vs subjective
| Concept | Objectively testable? | Evidence found |
|---|---|---|
| FVG | Yes: 3-candle gap, low[3] > high[1] | Mixed: Tickfloor negative; Puravida PF 1.45 on small MNQ sample; Mahadzva fade direction beat textbook |
| Order block | Mostly: last opposite candle before impulse + BoS; impulse threshold varies | Markus placebo test: no difference (shuffle p 0.295) |
| Liquidity sweep | Yes: breach of prior high/low and close back inside | FX: continuation chosen in 65/66 picks (Mahadzva); Puravida PF 1.32 |
| BoS / CHoCH | Yes, given swing definition (lookback L) | Tickfloor negative; overlaps breakout family |
| Kill zones / session windows | Yes: clock windows | Session effects real but cost-negative for takers (Krohn) |
| OTE (Fib retracement) | Yes if swing anchors fixed | Puravida tier F |
| "Institutional intent", discretionary bias | No | Not testable from retail charts |
| S/R | Yes if levels rule-based (round numbers) | Osler: small but significant bounce effect |

No peer-reviewed journal test of SMC concepts was found. The rigorous tests are 2026 SSRN preprints (Tangirala; Mahadzva; Babayans — Babayans abstract snippet: "Timing contributes nothing", spot gold 1-minute; not fully read) and practitioner tests.

### Opening range and session timing
- FxBacktest London opening-range study (practitioner, 26 instruments, 2010–2026): range broke on 99.8% of days; follow-through 50.3%; "a coin flip before costs".
- Mahadzva "Session Microstructure and the Momentum Mirage" (SSRN abstract snippet): opening-range breakout "all four lose money out-of-sample and on holdout".
- Open Market Journal (practitioner, ~1 year): all EUR/USD ORB variants negative; two gold short variants positive (+0.122R, +0.052R) but short sample, flagged as leads only.
- Gold: Batten et al. (2017) document intraday periodicity in gold returns/volatility linked to market opens, but no tradable session rule.
- Overlap: opening-range breakout is a breakout strategy (Specialist A scope); reported here only for the session question.

## Compatibility notes
- R04 (FX cointegration pairs) and R09 (single-asset FX reversion) are both range-regime reversion exposures and likely correlate in ranging FX; they would compete for the same 2 full-risk slots.
- R04 uses two legs per trade, so one spread uses 2 of 4 position slots.
- S01/S02 are one component (round-number S/R), not two independent signals. S/R breaks relate to breakout logic (Specialist A).
- R11 session pattern is best treated as an execution-timing consideration (avoid spread-paying entries around fixes), not alpha.

## Constraint flags (owner decisions, not changed)
- XAU/XAG pairs infeasible at 1% risk with 0.01 lots.
- Two-leg FX spreads: hedge ratios other than 1:1 cannot be matched at 0.01-lot granularity.
- Mean-reversion fades often target < 2.5R; the min 1:2.5 R:R rule may exclude typical reversion exits.

## Open questions
1. Can the Mahadzva, Tangirala and Babayans SSRN PDFs be read in full (blocked here)? Their FX/gold SMC results deserve direct checking by the auditor.
2. Does FX cointegration pairs trading survive swap/financing costs?
3. Do Bollinger reversion rules on FX survive realistic retail spreads and 1:2.5 exits?

## Verification log
| Source key | Opened | Used for |
|---|---|---|
| GatevGoetzmannRouwenhorst2006 | RFS abstract (IDEAS); NBER w7032 abstract | R01 |
| DoFaff2010 | FAJ abstract (UQ eSpace) | R02 |
| DoFaff2012 | JFR abstract (UQ eSpace) | R02 |
| PapersWithBacktest2026_ETFPairs | Article page | R03 |
| RadLowFaff2016 | Abstract (UQ eSpace) | R04, R05 |
| LemishkoLandiCaicedoLlano2024 | Abstract + PWB replication page | R04 |
| LandiLemishko2024 | Secondary German summary only | R04 |
| AvellanedaLee2010 | Published PDF full text | R06 |
| BaurTran2014 | Abstract (IDEAS) | R07 |
| CaporaleFonsPalomaresGilAlana2026 | Abstract (Brunel repository) | R07 |
| EscribanoGranger1998 | Abstract (OpenAlex) | R07 |
| RazaMarshallVisaltanachoti2014 | Abstract via PWB page | R08 |
| CoakleyMarzanoNankervis2016 | Full text (hosted PDF) | R09, R10 |
| LubnauTodorova2015 | Abstract (EconPapers) | R09 |
| KrohnMuellerWhelan2024 | Full paper (2022 version) | R11, R08 |
| Osler2000 | Full PDF | S01 |
| Osler2003 | Staff Report 125 full PDF | S02, S06 |
| LoMamayskyWang2000 | Abstract (MIT) + secondary summary | S03 |
| Tangirala2026 | Author project page | S04–S06 |
| Mahadzva2026_SMC | Abstract snippets + SetupBook summary | S04–S08 |
| Tickfloor2026 | Page | S04–S07 |
| Markus2026 | Page | S05 |
| PuravidaEdge2026 | Page | S04–S09, R12 |
| FxBacktest2026_LondonORB | Page | opening range |
| OpenMarketJournal2026_ORB | Page | opening range |
| Quantpedia_WTIBrent | Page | spreads |
| BattenEtAl2017 | Abstract (PLOS) | gold session |
| JeppesenMatoso2020 | CBS thesis PDF (secondary) | R02 |
| RStudioReplication2021 | Page (secondary) | R01 |

## Sources (deduplicated)
- GatevGoetzmannRouwenhorst2006 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=141615 ; https://ideas.repec.org/a/oup/rfinst/v19y2006i3p797-827.html
- DoFaff2010 — https://espace.library.uq.edu.au/view/UQ:219326
- DoFaff2012 — https://espace.library.uq.edu.au/view/UQ:277593
- PapersWithBacktest2026_ETFPairs — https://paperswithbacktest.com/strategies/statistical-arbitrage
- RadLowFaff2016 — https://espace.library.uq.edu.au/view/UQ:384347
- LemishkoLandiCaicedoLlano2024 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4771108 ; https://paperswithbacktest.com/strategies/cointegration-based-strategies-in-forex-pair-trading
- LandiLemishko2024 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5068086
- AvellanedaLee2010 — https://traders.studentorg.berkeley.edu/papers/Statistical%20arbitrage%20in%20the%20US%20equities%20market.pdf
- BaurTran2014 — https://ideas.repec.org/a/spr/empeco/v47y2014i4p1525-1541.html
- CaporaleFonsPalomaresGilAlana2026 — https://bura.brunel.ac.uk/handle/2438/33980
- EscribanoGranger1998 — https://e-archivo.uc3m.es/bitstreams/05b872ef-5efc-46a7-b491-228018546245/download
- RazaMarshallVisaltanachoti2014 — https://paperswithbacktest.com/strategies/is-there-momentum-or-reversal-in-weekly-currency-returns
- CoakleyMarzanoNankervis2016 — https://iranarze.ir/storage/uploads/2017/02/E3545.pdf
- LubnauTodorova2015 — https://econpapers.repec.org/RePEc:eee:eneeco:v:51:y:2015:i:c:p:312-319
- KrohnMuellerWhelan2024 — https://www.paris-december.eu/sites/default/files/papers/2022/Krohn_2022v2.pdf
- Osler2000 — https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf
- Osler2003 — https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf
- LoMamayskyWang2000 — https://web.mit.edu/Alo/www/Papers/techanal.html
- Tangirala2026 — https://krishnaharsha.com/research/smc-ict-detectors
- Mahadzva2026_SMC — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7430998 ; summary https://setupbook.io/blog/smart-money-concepts-ssrn-fx-study
- Mahadzva2026_ORB — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7435081
- Babayans2026 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7608245
- Tickfloor2026 — https://tickfloor.com/research/claims/ict-smart-money-concepts
- Markus2026 — https://tradermarkus.com/order-block/
- PuravidaEdge2026 — https://puravidaedge.com/blog/ict-concepts-systematically-tested
- FxBacktest2026_LondonORB — https://fxbacktest.app/research/london-opening-range-break/
- OpenMarketJournal2026_ORB — https://openmarketjournal.com/research/opening-range-four-rules-three-markets
- Quantpedia_WTIBrent — https://quantpedia.com/strategies/trading-wti-brent-spread
- BattenEtAl2017 — https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0174232
- JeppesenMatoso2020 — https://research-api.cbs.dk/ws/portalfiles/portal/62182077/905597_Liquidity_Premium_in_Pairs_Trading.pdf
- RStudioReplication2021 — https://rstudio-pubs-static.s3.amazonaws.com/762156_9893fc1914ee4feea863872bf65e02bb.html
