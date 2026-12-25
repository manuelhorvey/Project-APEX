# Project APEX — Gate 2 Specialist A: Trend-Following & Breakout (APEX-G2-A)

Scope: Gate 1 entries T01–T12 and B01–B05 (17). Research only; no backtests, code, repo or git changes.
Companion file: `findings.json` (per-entry standardized fields). Working notes and source PDFs: `_notes.md`, `src/`.

## 1. Summary

- **One ADVANCE: T02**, the multi-horizon (1/3/12-month) time-series trend blend. It has the strongest and longest verified record in scope, reported net of simulated costs and fees.
- **The edge is a portfolio edge.** HOP 2017 puts the average per-market Sharpe at about 0.4, and the 0.76 net Sharpe comes from diversifying across ~67 markets. With a 2% aggregate open-risk cap, at most **two** full-risk positions can be open, so most of that diversification is unavailable to a $500 account.
- **Post-publication performance is weaker but still positive.** HOP's own 2010–2016 decade shows a net Sharpe of 0.41, against 0.76 for the full sample. The 1-month signal decayed most (gross Sharpe 0.06 in 2010–2016), while the 12-month signal held up best (0.73).
- **The predictability debate is real.** HLWZ 2020 is verified at table level. Asset by asset, the evidence is weak, and on our instruments the single-asset TSM Sharpe ratios are close to zero (EUR/USD 0.03, GBP/USD 0.00, Gold 0.12). HLWZ still concede that the TSM strategy was profitable. Gate 3 must therefore benchmark trend against a static historical-mean rule.
- **FX daily technical rules, including MA and channel breakouts, decayed.** In developed currencies, significant predictability disappeared after the early 1990s (HSZ 2016). Out of sample, the mean Sharpe fell from 0.66 to 0.06 and did not survive modest costs (Hutchinson et al. 2022, abstract).
- **Timeframe.** The verified trend evidence is daily-to-monthly. Intraday technical profits are largely removed by real spreads (Frömmel & Lampaert 2016, RUB/USD). Man AHL find that faster trend speeds lose more Sharpe after costs. Safari & Schmidhuber (2025) find a trending regime from a few hours to a few years. Taken together, this favours **D1/H4 signal horizons with slow speeds**, not H1/M15.
- **Constraint conflict.** Slow trend needs protective stops on the scale of the D1 ATR. At the 0.01 minimum lot, a 1x D1 ATR stop risks $5.9–$8.1 on EURUSD/GBPUSD/AUDUSD, about $90 on gold, about $65 on silver, about $20 on natural gas and about $23 on BTC. Only USDJPY (1x ATR $4.26), some low-volatility crosses and oil (depending on contract size) plausibly fit. Shorter intraday stops would fit the $5 budget, but they sit in the horizon where the cost evidence is worst. This is an owner decision. No control was loosened.
- **Breakouts (B01–B05):** none advances. B01 is equity-specific. B02–B04 have no verified evidence. B05 duplicates T08 and shows out-of-sample decay.

## 2. Recommendations

| Rec | IDs | Reason (one line) |
|---|---|---|
| ADVANCE | T02 | Century-long, net-of-cost multi-horizon trend; positive every decade; more robust than single lookbacks |
| CONDITIONAL | T01 | Verified core TSMOM, but single lookback, weak per-asset FX/commodity results; keep as Gate 3 baseline |
| CONDITIONAL | T04 | Design guidance only (lower-turnover rules, better vol estimators); fold into T02 |
| CONDITIONAL | T05 | EWMAC ≈ TSMOM filter; practitioner source; alternative implementation, slow speeds only |
| CONDITIONAL | T08 | Donchian breakout: no verified standalone evidence; test only as alternative signal vs T02 |
| CONDITIONAL | T09 | Crypto Donchian ensemble (abstract only); BTC infeasible at min lot on $500 |
| CONDITIONAL | T12 | Trend+carry; carry evidence belongs to Specialist B; unverified here |
| ELIMINATE | T03 | Evidence check, not a strategy; retain as mandatory Gate 3 benchmark (historical-mean rule) |
| ELIMINATE | T06 | DJIA MA/TRB rules failed out of sample 1987–1996 (STW) |
| ELIMINATE | T07 | Methodology (Reality Check), not a strategy; retain for Gate 3 multiple-testing control |
| ELIMINATE | T10 | Duplicate of T02/T05; institutional breadth not replicable |
| ELIMINATE | T11 | Duplicate single-market MA crossover, no independent evidence |
| ELIMINATE | B01 | US-equity opening-range breakout on "stocks in play"; not transferable |
| ELIMINATE | B02, B03, B04 | No verified evidence (squeeze, ATR breakout, NR7) |
| ELIMINATE | B05 | Duplicate of T08; out-of-sample decay |

Counts: ADVANCE 1 · CONDITIONAL 6 · ELIMINATE 10.
Verification: VERIFIED 4 (T01, T02, T03, T07) · PARTIALLY VERIFIED 6 (T04, T06, T09, T10, B01, B05) · UNVERIFIED 7 (T05, T08, T11, T12, B02, B03, B04) · CITATION PROBLEM 0. Note: T10's Gate 1 URL points to a Man volatility-targeting article, not a multi-speed trend source; I used Man AHL "Need for Speed" instead.

## 3. Verification log

| Key | Source | Opened | Status | Key verified content |
|---|---|---|---|---|
| MOP2012 | Moskowitz, Ooi & Pedersen, JFE 104(2) | Published PDF | Full text | 58/58 instruments positive, 52 significant at 5%; diversified SR > 1; 1966–85 SR 1.1; currency panel t-stats (12m/1m = 3.41) |
| HOP2017 | Hurst, Ooi & Pedersen, JPM Fall 2017 | Published PDF, exhibits read as images | Full text | Exh 1: net SR 0.76 (1880–2016), 0.41 (2010–16); Exh 2 horizon/lag table; per-market SR ≈ 0.4; costs in Exh B1 |
| HLWZ2020 | Huang, Li, Wang & Zhou, JFE 135(3) | Published PDF | Full text | 47/55 t<1.65; 3 significant OOS; pooled t 4.34 < 12.53 / 4.83; Table 1 & 9 per-asset figures |
| STW1999 | Sullivan, Timmermann & White, JF 1999 | LSE DP PDF | Full text | BLL robust to snooping 1897–86; OOS 1987–96 reversed; S&P futures no outperformance |
| BLL1992 | Brock, Lakonishok & LeBaron, JF 1992 | Not opened (closed) | Via STW | — |
| BK2013 | Baltas & Kosowski | Abstract only | Partial | Range-based vol estimators help after costs; price-trend rules best OOS via lower turnover |
| HSZ2016 | Hsu, Taylor & Wang, "Technical trading: Is it still beating the FX market?", JIMF | Conference PDF of paper | Full text | >21,000 rules incl. 3,000 channel breakouts, 30 currencies 1971–2015; developed FX predictability gone since early 1990s |
| HKOS2022 | Hutchinson et al., RIBAF 2022 | Abstract (EconPapers) | Partial | Technical-rule Sharpe 0.66 in-sample → 0.06 OOS; fails modest costs OOS; TSMOM common factor |
| FL2016 | Frömmel & Lampaert, FRL 18 | Published PDF | Full text | RUB/USD intraday; real costs wipe away most technical profits |
| MAN-SPEED | Man AHL, "The Need for Speed in Trend-Following" | Web text | Partial (tables are images) | 1995–2022, 50 futures/FX; slower = higher Sharpe; faster = more positive skew; costs hit fast speeds more |
| MAN-DISP | Man Group, "Trend Following Deep Dive: Dispersion" | Web intro | Partial | SG Trend constituents aligned; 2011, 2018 broadly negative |
| ZPB2025 | Zarattini, Pagani & Barbon, SFI RP 25-80 | Abstract (RePEc) | Partial | Sharpe > 1.5; alpha 10.8% vs BTC; top-20 coin portfolio |
| ZBA2024 | Zarattini, Barbon & Aziz, SFI RP 24-98 | Abstract (RePEc) | Partial | Top-20 stocks in play: >1,600% net, Sharpe 2.81 |
| KL2014 | Kaminski & Lo, "When do stop-loss rules stop losses?" | Abstract (Crossref) | Partial | Under random walk, 0/1 stops reduce expected return; with momentum they can add value |
| SS2025 | Safari & Schmidhuber, arXiv 2501.16772 | Abstract | Partial | Trending regime from a few hours to a few years; reversion outside that range |
| CARVER | Carver blog / Systematic Trading | Blog post only | Unverified | No performance metrics |

## 4. Key questions

**Does TSMOM survive post-publication?** Partly. It stayed positive but weaker: HOP net Sharpe 0.41 for 2010–2016. I did not find or verify the third-party replication quoted in Gate 1 (Sharpe 0.75 → 0.41), so treat that figure as unverified. It is close to HOP's own 2010–2016 number.

**FX / commodities / BTC specifically.** In MOP, FX and commodities were positive in aggregate. At the single-asset level, HLWZ find weak predictability: among currencies only JPY/USD is significant, and gold, silver and natural gas are insignificant or negative. For BTC, the only in-scope evidence is ZPB 2025 (abstract), from a multi-coin portfolio, and BTC is infeasible at minimum lot.

**Multi-horizon vs single lookback.** HOP Exhibit 2 shows all three horizons positive over the full sample. In 2010–2016 the 1-month signal collapsed (0.06) while the 12-month held (0.73). A blend avoids depending on one horizon. MOP Table 2 shows horizons beyond 12 months reverse, especially in FX.

**Donchian / ATR breakout.** There is no verified standalone evidence for classic Donchian/Turtle rules or for ATR breakouts. Channel breakouts appear inside the FX technical-rule sets whose performance decayed.

**Timeframes and costs.** D1/monthly horizons with slow speeds are supported. H1/M15 are not supported by verified evidence and are cost-exposed.

**Stops and exits compatible with ~50-pip FX stops.** Kaminski & Lo: stops help only when momentum is present. Signal-reversal or channel exits still need a hard protective stop for the 1% rule. A ~50-pip stop is about 0.6–0.85 of the D1 ATR on EURUSD/GBPUSD/AUDUSD, which is tight for a multi-week trend hold and likely to cause premature stop-outs. This is a hypothesis for Gate 3, not a tested result. Compatible designs to test: (a) restrict to instruments where a D1-scale stop fits $5 (USDJPY, low-vol crosses, oil if the contract is 100 bbl); (b) H4-based stops only if Gate 3 shows the edge survives costs. Owner decisions, if any: capital, smaller contract sizes, or dropping instruments.

## 5. Compatibility notes

- T01, T02, T04, T05, T08, T10, T11 and B05 are **one exposure** (time-series trend). They should count as one survivor, with T02 as the reference and the others as signal variants to compare in Gate 3.
- T09 is the same exposure applied to crypto, and it is blocked by constraints.
- T12 overlaps with Specialist B's carry candidates.
- Trend is expected to complement mean reversion (Specialist C) and regime filters (D). Sizing and vol-targeting belong to E. Not assessed here.

## 6. Open questions

1. Which instruments pass the min-lot check with a trend-appropriate stop, once the broker's MT5 contract specs are confirmed (especially oil)?
2. Does a multi-horizon trend on 1–2 positions beat a static historical-mean rule after retail spreads and swaps? (Gate 3)
3. Does the third-party post-publication replication cited in Gate 1 exist as described? Not located in this pass.
4. Owner decision: capital, contract size, or instrument exclusions for gold, silver, natural gas and BTC.

## 7. Sources (deduplicated)

- MOP2012 — https://pages.stern.nyu.edu/~lpederse/papers/TimeSeriesMomentum.pdf
- HOP2017 — https://fairmodel.econ.yale.edu/ec439/hurst.pdf (SSRN 2993026)
- HLWZ2020 — https://down.aefweb.net/WorkingPapers/w717.pdf (JFE 135(3):774–794)
- STW1999 — https://researchonline.lse.ac.uk/id/eprint/119144/1/dp303.pdf
- BLL1992 — https://dx.doi.org/10.1111/j.1540-6261.1992.tb04681.x (not opened)
- BK2013 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2140091 (abstract via Semantic Scholar)
- HSZ2016 — https://www.cicfconf.org/sites/default/files/paper_412.pdf
- HKOS2022 — https://econpapers.repec.org/RePEc:eee:riibaf:v:63:y:2022:i:c:s0275531922001659
- FL2016 — https://biblio.ugent.be/publication/7190535/file/8197146.pdf
- MAN-SPEED — https://www.man.com/insights/need-for-speed-trend-following
- MAN-DISP — https://www.man.com/insights/deep-dive-trend-following
- ZPB2025 — https://ideas.repec.org/p/chf/rpseri/rp2580.html
- ZBA2024 — https://ideas.repec.org/p/chf/rpseri/rp2498.html
- KL2014 — https://papers.ssrn.com/sol3/papers.cfm?abstract_id=968338 (abstract via Crossref)
- SS2025 — https://arxiv.org/abs/2501.16772
- CARVER — https://qoppac.blogspot.com/2025/06/quickies-1-overfitting-and-ewmac.html
- Feasibility inputs — Gate 1 feasibility data (feasibility.json, local working file, not stored in the repository)
