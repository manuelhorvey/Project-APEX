# Project APEX — Gate 2 Specialist B: Momentum, Carry & Macro / Cross-Asset

Task ID: APEX-G2-B (protocol Agents 07 Macro & Cross-Asset + 01 Academic). Scope: Gate 1 entries M01–M11. Research only: no backtests, code, repo or git changes.
Date: 25 Dec 2026 (GMT). Status: specialist findings, pending independent audit (protocol section 7).

## 1. Summary

- 11 entries reviewed. Verification: 5 VERIFIED (published versions opened), 5 PARTIALLY VERIFIED (working-paper versions or abstract only), 0 UNVERIFIED, 1 CITATION PROBLEM (M01's catalogue URL points to Asness-Moskowitz-Pedersen 2013, not Jegadeesh-Titman 1993).
- Recommendations: **0 ADVANCE**, **5 CONDITIONAL** (M03 FX carry, M04 value & momentum everywhere, M07 momentum crashes as a risk diagnostic, M08 vol-scaled momentum as an overlay for Specialist E, M09 commodity carry/basis), **6 ELIMINATE** (M01, M02, M05, M06, M10, M11).
- No new candidate added. Time-series ("timing") carry from Koijen et al. (2013) is recorded as an implementation form of M03/M09 rather than a new entry.
- Central conclusion: the cross-sectional premia in this scope (FX carry, FX momentum, FX value, commodity basis, crypto momentum) are real in diversified academic portfolios, but a book of at most 4 positions and 2 full-risk trades cannot reproduce them. Only single-instrument, time-series forms (carry sign, own-momentum) could even be tested, and those collide with the stop-size limits on monthly horizons.

## 2. Recommendation tables

### ADVANCE
None. No entry in this scope is both robust out of sample and executable under the $500 / 1% / 0.01-lot / 2%-aggregate constraints.

### CONDITIONAL
| ID | Name | Re-score | Condition |
|---|---|---|---|
| M03 | FX carry | 54 | Test only as a carry tilt/filter or single-cross expression, and only after the broker's MT5 swap long/short values are read. Needs a holding horizon compatible with the stop limit (owner decision; controls unchanged). Account for crash risk and post-2008 decay. |
| M04 | Value and momentum everywhere | 62 | Keep as a design principle (value and momentum are negatively correlated: FX corr −0.42/−0.43) and as time-series analogues; not as a cross-sectional portfolio. Dedupe time-series momentum with Specialist A. |
| M07 | Momentum crashes / crash risk | 70 | Not a strategy. Adopt as a risk requirement: stress-test momentum and carry components for panic-state crashes. Dynamic weighting goes to Specialist E. |
| M08 | Volatility-scaled momentum | 65 | Sizing overlay; hand to Specialist E. Min-lot granularity means scaling can only be 0.01 lot or flat. |
| M09 | Commodity basis / carry | 50 | Only WTI/Brent pass the min-lot check (100-barrel assumption). Conditional on broker roll/CFD methodology and access to futures-curve data; NatGas infeasible. Full Szymanowska text still to be checked. |

### ELIMINATE
| ID | Name | Re-score | Reason |
|---|---|---|---|
| M01 | Cross-sectional equity momentum | 54 | Equity strategy outside the APEX universe; needs a wide stock cross-section. Background literature only. |
| M02 | Currency cross-sectional momentum | 45 | Headline ~10% p.a. comes from broad samples incl. emerging currencies; in 15 developed currencies net of costs it is "basically non-existent" (BIS WP 366, Table A.13); post-publication decay reported. |
| M05 | FX value (PPP) | 44 | Marginally significant standalone (AMP FX value P3−P1 t 1.89), multi-year horizon incompatible with stop limits, OOS doubts. |
| M06 | Crypto cross-sectional momentum | 43 | Needs hundreds of coins; BTCUSD-only universe; BTC 0.01 lot risks ~$22.7 at 1× D1 ATR vs $5 limit. |
| M10 | QuantConnect MR + momentum FX tutorial | 21 | Tutorial, no metrics; reversal feature uses full-sample mean/sd of price (look-ahead). |
| M11 | Factor timing (Research Affiliates) | 38 | Equity style-factor allocation; not applicable to APEX instruments. |

## 3. Verification log

| ID | Source opened | Version | Status | Key exact figures |
|---|---|---|---|---|
| M01 | Jegadeesh & Titman (1993), JF 48(1) 65–91 | Published (JSTOR copy) | CITATION PROBLEM (URL) | 12/3 strategy "yields 1.31% per month" (no lag), "1.49% per month" (1-week lag) |
| M02 | Menkhoff, Sarno, Schmeling & Schrimpf, BIS WP 366 (Dec 2011) | Working paper of JFE 2012 | PARTIALLY VERIFIED | MOM(1,1) 9.46% p.a., SR 0.95 (Table 1); after full spreads 3.92% (Table 8); developed 15, after costs MOM(1,1) 0.79% [t 0.44] (Table A.13) |
| M03 | Lustig, Roussanov & Verdelhan, draft 9 Jul 2008 (SNB PDF) | Working paper of RFS 2011 | PARTIALLY VERIFIED | HML net of b-a 4.83%, SR .54; developed SR 0.39–0.40 (Table 1) |
| M04 | Asness, Moskowitz & Pedersen (2013), JF 68(3) | Published | VERIFIED | FX 50/50 combo Sharpe 0.63 (P3−P1) / 0.69 (Factor); FX value P3−P1 3.3% (t 1.89); FX momentum P3−P1 3.5% (t 1.90) (Table I Panel B) |
| M05 | AMP (2013) FX value definition and Table I | Published | PARTIALLY VERIFIED | as above; wider FX value literature not opened |
| M06 | Liu, Tsyvinski & Wu, NBER WP 25882 | Working paper of JF 2022 | PARTIALLY VERIFIED | 1–4 week momentum long-short 2.7%, 3.3%, 4.1%, 2.5% per week (Table 4) |
| M07 | Daniel & Moskowitz (2016), JFE 122, 221–247 | Published | VERIFIED | Sharpe WML 0.682 → dyn OOS 1.194 (Table 7); FX WML 0.296, skew −0.54 (Table 11) |
| M08 | Barroso & Santa-Clara (2015), JFE 116, 111–120 | Published | VERIFIED | WML Sharpe 0.53 → risk-managed 0.97; kurtosis 18.24 → 2.68; skew −2.47 → −0.42 |
| M09 | Szymanowska et al., SSRN abstract only | Abstract | PARTIALLY VERIFIED | spot premia HML "between 5% and 14% per annum", term premia "between 1% and 3% per annum" |
| M10 | QuantConnect tutorial 03 Method | Web tutorial | VERIFIED (as tutorial) | no metrics |
| M11 | Research Affiliates, "Factor Timing: Keep It Simple" (Apr 2021) | Practitioner PDF | VERIFIED | discount+momentum timing 5.5% p.a., t 4.83 |

Supporting sources opened: Menkhoff et al., "Carry Trades and Global FX Volatility", MPRA 14728 (2009); Brunnermeier, Nagel & Pedersen, NBER WP 14473 (2008); Koijen, Moskowitz, Pedersen & Vrugt, "Carry", NBER WP 19325 (2013); Liu & Tsyvinski, NBER WP 24877 (2018/2020 snapshot). Abstract only: Hutchinson et al. (2022, IRFA); Fan et al. (2022, JIFMIM). Practitioner: Alpha Architect (2026) post-publication VME review. Platform docs: MQL5 swap properties; practitioner pages on negative swaps on both sides and oil CFD rollover.

## 4. Key questions

### 4.1 FX carry evidence and crash risk
- Evidence is solid in-sample and net of bid-ask: LRV HML 4.83% net, SR .54 (developed SR ~0.39); Menkhoff et al. developed H/L 2.48% net, SR 0.26.
- Crash risk is structural: BNP find carry portfolios negatively skewed (−0.717 weekly for 1 long/1 short) and "no evidence that the negative skewness or excess kurtosis get diversified away as more currencies are added". Menkhoff et al. (vol): H/L skew −0.99 gross, −1.04 net; high-interest currencies lose when global FX volatility is high.
- Decay: Fan et al. (2022) document weaker carry after the 2008 GFC; Hutchinson et al. (2022) report OOS Sharpe of carry/momentum/value falling from +0.39 to −0.32 after publication (both abstract-level).

### 4.2 Currency momentum
- Menkhoff et al.: momentum H−L is essentially uncorrelated with carry H−L (0.04 / 0.01 / 0.07, Table 5) and slightly positively skewed, so it is complementary in principle. But net of costs in developed currencies it is mostly insignificant.

### 4.3 Value & momentum everywhere; momentum crashes
- AMP verified. In FX the individual value and momentum legs are marginal; the 50/50 combination is significant. Post-2013 decay in the aggregate "everywhere" portfolio (Sharpe 1.25 → 0.20, Alpha Architect, practitioner).
- Daniel-Moskowitz: crashes occur in panic states and also affect FX and commodity momentum; FX momentum skew −0.54.

### 4.4 Commodity carry / term structure (oil, gas)
- Koijen et al.: commodity carry cross-sectional Sharpe 0.60; commodity carry timing vs zero Sharpe 0.40, vs rolling mean 0.75. Szymanowska et al. abstract: basis sorts produce spot premia of 5–14% p.a.
- MT5 oil/gas CFDs: rollover handling is broker-specific (dated futures with adjustments vs cash-style pricing), so the curve signal and its carry may not pass through as in futures. WTI/Brent pass min-lot only if the contract is 100 barrels; NatGas fails.

### 4.5 Crypto momentum
- Cross-sectional crypto momentum (LTW) needs many coins. Single-BTC time-series momentum (Liu-Tsyvinski) is Specialist A's area. BTCUSD fails the min-lot check.

### 4.6 Swap / financing on MT5 CFDs
- MT5 exposes SYMBOL_SWAP_MODE, SYMBOL_SWAP_LONG, SYMBOL_SWAP_SHORT and SYMBOL_SWAP_ROLLOVER3DAYS; modes include points, money and annual-interest (MQL5 documentation).
- Brokers add a financing markup, and both long and short swaps can be negative (practitioner sources). So academic carry, measured from interbank forwards, overstates what a retail MT5 account receives. The broker is not named yet, so actual swaps are unknown.

### 4.7 Can a 4-position / 2-full-risk portfolio capture cross-sectional premia?
- Largely no. Academic carry/momentum portfolios sort dozens of currencies into 5–6 portfolios. APEX can hold at most 2 positions at full 1% risk, or 4 at ≤0.5% each.
- A single cross pair can express one relative-value carry or momentum bet with one min lot, which avoids doubling min-lot risk. But it is one concentrated bet, not the diversified premium, and BNP show crash skew persists even in 1×1 carry.
- Horizon conflict: carry, momentum and value are monthly or slower. On USD majors $5 buys a ~50-pip stop at 0.01 lot, while one month of movement is several times the daily ATR (illustration: ~√21 × D1 ATR ≈ 250–370 pips). A stop that fits 1% risk would sit inside normal monthly noise. Holding without a stop would break the controls. Not loosened; flagged as an owner decision.

## 5. Compatibility notes
- M03 (carry) and M02 (FX momentum): near-zero correlation (0.01–0.07), complementary in diversified portfolios, but M02 is eliminated.
- M04: FX value and momentum negatively correlated (−0.42/−0.43); value is eliminated as standalone (M05).
- M03 carry and M09 commodity carry share "carry" exposure; Koijen et al. find carry strategies across asset classes do poorly together in global recessions.
- M03/M02/M04 momentum exposure overlaps time-series trend (Specialist A): cross-sectional and time-series momentum are related; director should check double counting.
- M07 and M08 are risk/sizing inputs, not independent return sources; M08 belongs to Specialist E.
- All carry/momentum survivors load on risk-on/risk-off: crash risk clusters in the same panic states.

## 6. Open questions
1. Which broker, and what are its MT5 swap long/short values, swap modes and triple-swap day for FX, oil and gas?
2. Are USOIL/UKOIL 100- or 1,000-barrel contracts, and how are rolls handled (adjustment vs price jump)?
3. Can futures-curve data (front vs second month) be obtained for WTI/Brent without paid services?
4. Owner decision: are monthly-horizon carry/value holds acceptable given stop limits, or should carry be only a filter on trades entered for other reasons?
5. Full text of Szymanowska et al. (2014) and published versions of LRV (RFS 2011), Menkhoff et al. (JFE 2012) and LTW (JF 2022) should be checked for differences from the working papers.
6. Post-publication evidence for FX carry/momentum after 2022 not reviewed.

## 7. Sources (deduplicated, stable keys)
| Key | Source | URL | Accessed as |
|---|---|---|---|
| JegadeeshTitman1993 | Returns to Buying Winners and Selling Losers, JF 48(1) | https://doi.org/10.1111/j.1540-6261.1993.tb04702.x | JSTOR copy via Wayback (bauer.uh.edu mirror) |
| MenkhoffSarnoSchmelingSchrimpf2012 | Currency Momentum Strategies, JFE 106(3) | https://www.bis.org/publications/working-paper-366-currency-momentum-strategies.pdf | BIS WP 366 |
| LustigRoussanovVerdelhan2011 | Common Risk Factors in Currency Markets, RFS 24(11) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1139447 | 2008 draft via SNB |
| MenkhoffSarnoSchmelingSchrimpf2012b | Carry Trades and Global Foreign Exchange Volatility, JF | https://mpra.ub.uni-muenchen.de/14728 | MPRA WP |
| BrunnermeierNagelPedersen2008 | Carry Trades and Currency Crashes, NBER WP 14473 | https://www.nber.org/papers/w14473 | NBER PDF via Wayback |
| AsnessMoskowitzPedersen2013 | Value and Momentum Everywhere, JF 68(3) | https://doi.org/10.1111/jofi.12021 | Published PDF via NYU/Wayback |
| DanielMoskowitz2016 | Momentum crashes, JFE 122(2) | https://www.sciencedirect.com/science/article/pii/S0304405X16301490 | Published PDF via kentdaniel.net/Wayback |
| BarrosoSantaClara2015 | Momentum has its moments, JFE 116(1) | https://doi.org/10.1016/j.jfineco.2014.11.010 | Published PDF via author page/Wayback |
| SzymanowskaDeRoonNijmanVanDenGoorbergh2014 | An Anatomy of Commodity Futures Risk Premia, JF 69(1) | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1343809 | Abstract only (Wayback) |
| KoijenMoskowitzPedersenVrugt2018 | Carry, JFE 127(2) | https://www.nber.org/papers/w19325 | NBER WP 19325 via Wayback |
| LiuTsyvinskiWu2022 | Common Risk Factors in Cryptocurrency, JF 77(2) | https://doi.org/10.1111/jofi.13119 | NBER WP 25882 via Wayback |
| LiuTsyvinski2021 | Risks and Returns of Cryptocurrency | https://www.nber.org/papers/w24877 | NBER PDF via Wayback |
| HutchinsonEtAl2022 | Are carry, momentum and value still there in currencies?, IRFA | https://doi.org/10.1016/j.irfa.2022.102245 | Abstract |
| FanPasekaQiZhang2022 | Currency carry trade: The decline in performance after the 2008 GFC, JIFMIM 76 | https://doi.org/10.1016/j.intfin.2021.101460 | Abstract (RePEc) |
| AlphaArchitect2026 | Value and momentum everywhere: what happened after 2013? | https://alphaarchitect.com/value-momentum-everywhere/ | Practitioner article |
| QuantConnect_n.d. | Combining Mean Reversion and Momentum in Forex Market | https://github.com/QuantConnect/Tutorials/blob/master/04%20Strategy%20Library/02%20Combining%20Mean%20Reversion%20and%20Momentum%20in%20Forex%20Market/03%20Method.html | Tutorial |
| ResearchAffiliates2021 | Factor Timing: Keep It Simple (Aked) | https://loved-novelty-f15595edb6.media.strapiapp.com/828_factor_timing_keep_it_simple_3d0bfa53a1.pdf | Practitioner PDF |
| MQL5_Swaps | MQL5 Programming for Traders: Getting swap sizes | https://www.mql5.com/en/book/automation/symbols/symbols_swaps | Documentation |
| TradersMBA_NegSwap | Why Forex Swap Can Be Negative on Both Buy and Sell Positions | https://traders.mba/education/forex-negative-swap-both-buy-sell-positions-explained/ | Practitioner |
| MonolithMarket2026 | Contango and backwardation in oil: a CFD pricing guide | https://monolithmarket.com/insights/contango-and-backwardation-in-oil-a-cfd-pricing-guide | Practitioner |
| Gate1Feasibility | APEX Gate 1 feasibility table | Gate 1 feasibility data (feasibility.json, local working file, not stored in the repository) | Internal |

Downloaded copies are in `sources/` inside this folder.
