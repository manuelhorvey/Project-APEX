# Project APEX — Gate 2 Evidence & Elimination

Director integration (protocol Stage D/E) · 25 Dec 2026 (GMT) · Research only: no backtests, repo changes, git operations or trades. Submitted for owner review; not yet owner-accepted.

## Summary

Of 77 catalogue entries, 11 strategy/signal candidates (12 entries; S01/S02 counted once) advance to Gate 3, all conditional. Nine catalogue entries plus the broker feasibility gate form the risk and evaluation framework (class 2); three entries are diagnostics/benchmarks (class 3). 53 entries are eliminated, including all 7 ML entries (parked as a later track). Feasibility depends on the broker profile: only Exness Standard Cent makes the full offered universe executable at D1-scale stops.

Director decisions applied:
- **A.** Three classes separated; only class 1 counts toward the 10-15 target. 11 class-1 candidates, all CONDITIONAL.
- **B.** Feasibility from broker-agnostic model (Exness Standard, Exness Standard Cent, IC Markets Standard) at 0.5x/1x/1.5x D1 ATR14; owner decisions open; no control loosened.
- **C.** Six citation mismatches plus Hutchinson volume fix listed in corrections log; Gate 1 files not edited.

Controls unchanged: equity usd 500; risk per trade 1% = $5; min lot broker profile (0.01 typical); reward risk 1:2.5; max positions 4; max aggregate open risk 2% = $10; daily drawdown limit 2.5% = $12.50.

## Report B — Class 1 strategy / signal candidates advancing to Gate 3 (11, all CONDITIONAL)

Scores are judgement scores, shown for information only; disposition class decides, not score (DR-10). Feasibility shows how many instruments in the candidate universe pass the $5 minimum-lot risk test at 0.5x / 1x / 1.5x D1 ATR14.

| # | ID | Candidate | Label | Evidence | G1 → G2 score | Audit | Feasibility Cent / Exness Std / IC Std (0.5x/1x/1.5x) |
|---|---|---|---|---|---|---|---|
| 1 | T02 | Century-long trend-following (1/3/12-month blend) | Trend reference, conditional | T02: VERIFIED | T02: 76 → 72 | T02: CHALLENGE | Cent 20/20/20; ExStd 15/5/0; IC 15/5/0 |
| 2 | T01 | Time-series momentum (12-month sign, vol-scaled) | Gate 3 baseline | T01: VERIFIED | T01: 77 → 64 | T01: CONFIRM | Cent 20/20/20; ExStd 15/5/0; IC 15/5/0 |
| 3 | T09 | Donchian ensemble trend model for Bitcoin and crypto (Zarattini, Pagani & Barbon 2025) | Conditional; cent/MT5 profiles only | T09: PARTIALLY VERIFIED | T09: 54 → 41 | T09: CHALLENGE | Cent 1/1/1; ExStd 0/0/0; IC 0/0/0 |
| 4 | M03 | FX carry (dollar and carry factors) | Conditional | M03: PARTIALLY VERIFIED | M03: 62 → 54 | M03: CONFIRM | Cent 15/15/15; ExStd 15/5/0; IC 15/5/0 |
| 5 | M09 | Commodity futures risk premia (basis, momentum) | Conditional; Exness Standard Cent only | M09: PARTIALLY VERIFIED | M09: 56 → 50 | M09: CHALLENGE | Cent 2/2/2; ExStd 0/0/0; IC 0/0/0 |
| 6 | R04 | Cointegration pairs | Conditional, low priority | R04: VERIFIED | R04: 49 → 49 | R04: CHALLENGE | Cent 15/15/15; ExStd 15/5/0; IC 15/5/0 |
| 7 | R09 | Bollinger-band / z-score single-asset reversion | Conditional | R09: PARTIALLY VERIFIED | R09: 38 → 51 | R09: CHALLENGE | Cent 15/15/15; ExStd 15/5/0; IC 15/5/0 |
| 8 | Q07 | Trend/volatility regime classification (ADX, vol percentile) | Conditional baseline | Q07: UNVERIFIED | Q07: 49 → 47 | Q07: CONFIRM | Cent 20/20/20; ExStd 15/5/0; IC 15/5/0 |
| 9 | Q01 | Markov regime-switching (HMM) | Conditional challenger vs Q07 | Q01: PARTIALLY VERIFIED | Q01: 60 → 55 | Q01: CONFIRM | Cent 20/20/20; ExStd 15/5/0; IC 15/5/0 |
| 10 | Q02 | Statistical jump models for regimes | Conditional challenger vs Q07 | Q02: VERIFIED | Q02: 54 → 59 | Q02: CONFIRM | Cent 20/20/20; ExStd 15/5/0; IC 15/5/0 |
| 11 | S01/S02 | Round-number support/resistance (S01 S/R levels + S02 order clustering) | Conditional filter component | S01: VERIFIED, S02: PARTIALLY VERIFIED | S01: 51 → 49, S02: 53 → 50 | S01: CONFIRM, S02: CONFIRM | Cent 15/15/15; ExStd 15/5/0; IC 15/5/0 |

### 1. T02 — Century-long trend-following (1/3/12-month blend)

- Role: Trend engine reference specification. Label: **Trend reference, conditional**.
- Specialist A recommendation: T02 ADVANCE.
- Universe: All 21 instruments (trend evidence is cross-asset); natural gas not offered on Exness Standard Cent.
- Conditions:
  - Portfolio-level evidence only: HOP 2017 net Sharpe 0.76 (1880-2016) comes from ~67 markets, average per-market Sharpe ~0.4; 2010-2016 net Sharpe 0.41.
  - Weak single-asset evidence on APEX instruments: HLWZ 2020 TSM Sharpe EUR/USD 0.03, GBP/USD 0.00, Gold 0.12.
  - Must beat the T03 historical-mean (TSH) benchmark and buy-and-hold on timing value, not raw profit.
  - Must be positive net of spread, commission, swaps and slippage on instruments that pass the broker feasibility gate at the stop used.
  - Diversification is limited to at most 2 full-risk positions (2% aggregate open-risk cap).
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.0x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD)
  - exness-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
  - icmarkets-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
- Overlap: Same trend exposure as T01 (baseline), T04/T05/T08/T10/T11/B05 variants and ML trend L02/L03/L06. Count one trend exposure.
- Complementarity: Carry (M03) is historically low/negatively correlated with momentum in FX; mean reversion (R09) is the opposite exposure. T12 trend+carry is a combination hypothesis, not a candidate.
- Audit notes:
  - T02: Quoted HOP figures are accurate (Exh 1 net-of-fees-and-costs Sharpe 0.76 for 1880-2016 and 0.41 for 2010-2016; Exh 2 horizon figures match).
  - T02: The 0.76 is a ~67-market portfolio result; HOP puts the average per-market Sharpe at ~0.4. With at most 2 full-risk positions the diversification that produces 0.76 is unavailable.
  - T02: HLWZ 2020: asset-level TSM predictability is weak, and the TSM strategy performs about the same as a historical-mean (TSH) strategy. Specialist A records this but still labels T02 ADVANCE.
  - T02: Single-asset TSM Sharpe on our instruments is ~0-0.14 (HLWZ Table 9).
  - T02: On Exness Standard, D1-scale stops at 0.01 lot exceed $5 on every instrument except USDJPY and EURGBP at 1x ATR; oil fails on Exness (1000 bbl contract).
  - T02: Recommendation: relabel T02 'ADVANCE TO GATE 3 AS TREND REFERENCE SPECIFICATION, CONDITIONAL'. It should not be read as validated for APEX's universe or constraints. Gate 3 must benchmark it against the TSH/historical-mean rule and a long-only tilt.

### 2. T01 — Time-series momentum (12-month sign, vol-scaled)

- Role: Single-lookback (12-month sign) TSMOM baseline. Label: **Gate 3 baseline**.
- Specialist A recommendation: T01 CONDITIONAL.
- Universe: All 21 instruments; natural gas not offered on Exness Standard Cent.
- Conditions:
  - Kept as the Gate 3 baseline/benchmark, not a separate survivor.
  - Single lookback dominated by the multi-horizon blend (T02), especially post-2010 (1-month signal gross Sharpe 0.06 in 2010-2016).
  - Weak per-asset FX/commodity predictability (HLWZ 2020).
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.0x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD)
  - exness-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
  - icmarkets-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
- Overlap: Subset of the T02 trend exposure; benchmark role alongside T03 and buy-and-hold.
- Complementarity: Reference point for judging T02, T09 and regime filters.
- Audit notes:
  - T01: Correctly kept as Gate 3 baseline rather than a separate survivor.
  - T01: Per-asset HLWZ Sharpe figures re-checked: EUR/USD 0.03, GBP/USD 0.00, Gold 0.12 (Table 9, 1986-2015).

### 3. T09 — Donchian ensemble trend model for Bitcoin and crypto (Zarattini, Pagani & Barbon 2025)

- Role: BTC Donchian ensemble trend. Label: **Conditional; cent/MT5 profiles only**.
- Specialist A recommendation: T09 CONDITIONAL.
- Universe: BTCUSD only; BTCUSDc is MT5-only on Exness Standard Cent and unavailable to some entities (e.g. Kenya).
- Conditions:
  - Only feasible on cent profiles (BTC 1x D1 ATR at min lot: $0.23 cent vs $22.69 standard).
  - Evidence is abstract-only and from a top-20 crypto rotation, not BTC alone.
  - Must beat BTC buy-and-hold and T01 net of costs; survivorship concern in multi-coin samples.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 1/1 (BTCUSD); 1.0x 1/1 (BTCUSD); 1.5x 1/1 (BTCUSD)
  - exness-standard: 0.5x 0/1 (none); 1.0x 0/1 (none); 1.5x 0/1 (none)
  - icmarkets-standard: 0.5x 0/1 (none); 1.0x 0/1 (none); 1.5x 0/1 (none)
- Overlap: Crypto expression of the same trend/Donchian exposure (T08/B05).
- Complementarity: Different asset class from FX trend; correlation with FX trend to be measured in Gate 3.
- Audit notes:
  - T09: Abstract only; 20-coin portfolio, not BTC alone.
  - T09: BTC infeasible on Exness Standard ($22.69 at 1x D1 ATR). Only testable on a cent account. Treat as parked, not conditional-active.

### 4. M03 — FX carry (dollar and carry factors)

- Role: FX carry as tilt/filter or single cross. Label: **Conditional**.
- Specialist B recommendation: M03 CONDITIONAL.
- Universe: 15 FX pairs.
- Conditions:
  - Use only as a carry tilt/filter on trades entered for other reasons, or as a single-cross expression.
  - Needs the broker's live MT5 swap long/short values (swaps can be negative on both sides).
  - Crash risk: carry is negatively skewed and crashes are not diversified away in a 1-2 position book (M07 stress test required).
  - Post-2008 decay reported (Fan et al. 2022; Hutchinson et al. 2022 IRFA, abstract).
  - Monthly carry horizons conflict with tight stops; holding horizon is an open owner decision.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY)
  - exness-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
  - icmarkets-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
- Overlap: Shares the carry concept with M09; T12 = T02 + M03 combination hypothesis.
- Complementarity: Historically low correlation with FX momentum; potential diversifier to trend if swaps allow.
- Audit notes:
  - M03: LRV figures re-checked in NBER WP 14082 Table 1: HML net of bid-ask 4.83%, SR 0.54 (all countries); developed 3.46%, SR 0.40.
  - M03: Working-paper version; published RFS 2011 not checked.
  - M03: Conditions (broker swaps, crash risk, post-2008 decay, horizon vs stop) are appropriate. Single-cross carry is one concentrated bet.

### 5. M09 — Commodity futures risk premia (basis, momentum)

- Role: Commodity carry/basis (time-series) on WTI/Brent. Label: **Conditional; Exness Standard Cent only**.
- Specialist B recommendation: M09 CONDITIONAL.
- Universe: WTI (USOIL) and Brent (UKOIL).
- Conditions:
  - Feasible only on Exness Standard Cent per F (oil 1x ATR min-lot risk: $0.28/$0.29 cent vs $27.78/$29.21 Exness Standard, $138.89/$146.04 IC Markets).
  - Needs futures term-structure (curve) data; Exness oil CFDs have no expiry, so roll/curve pass-through is broker-specific.
  - Szymanowska et al. full text not yet checked (abstract only).
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 2/2 (WTI, BRENT); 1.0x 2/2 (WTI, BRENT); 1.5x 2/2 (WTI, BRENT)
  - exness-standard: 0.5x 0/2 (none); 1.0x 0/2 (none); 1.5x 0/2 (none)
  - icmarkets-standard: 0.5x 0/2 (none); 1.0x 0/2 (none); 1.5x 0/2 (none)
- Overlap: Carry concept shared with M03.
- Complementarity: Commodity exposure distinct from FX; only testable on cent profile.
- Audit notes:
  - M09: Condition rests on 'WTI/Brent pass the min-lot check (100-barrel assumption)'. Exness Help Center: USOIL and UKOIL contract size 1000 BBL, min 0.01 lot, so 0.01 lot = 10 bbl; 1x D1 ATR loss about $27.8 (USOIL) / $29.2 (UKOIL) on Exness Standard.
  - M09: Exness: oil CFDs have no expiry; curve/roll pass-through is broker-specific.
  - M09: Szymanowska full text not checked by B.
  - M09: NatGas not offered on Exness Standard Cent.
  - M09: Conditional status survives only if the owner uses a cent account (USOILc/UKOILc listed) or changes capital.

### 6. R04 — Cointegration pairs

- Role: FX cointegration pairs. Label: **Conditional, low priority**.
- Specialist C recommendation: R04 CONDITIONAL.
- Universe: Two FX legs per trade.
- Conditions:
  - Only supporting FX evidence is a non-peer-reviewed SSRN working paper (Lemishko et al.): Sharpe 0.55, ~0.49%/yr unlevered, swaps excluded, no multiple-testing adjustment.
  - Two legs occupy 2 of 4 position slots and double min-lot exposure; hedge ratios cannot be matched exactly at minimum lot.
  - Gate 3 test must include costs and swaps on both legs and a multiple-testing adjustment.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY)
  - exness-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
  - icmarkets-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
- Two-leg aggregate check (both legs at minimum lot, $10 aggregate cap):
  - exness-standard-cent: 0.5x worst two legs $0.08, within cap: yes; 1.0x worst two legs $0.16, within cap: yes; 1.5x worst two legs $0.24, within cap: yes
  - exness-standard: 0.5x worst two legs $8.1, within cap: yes; 1.0x worst two legs $8.77, within cap: yes; 1.5x worst two legs n/a, within cap: n/a (fewer than two legs pass)
  - icmarkets-standard: 0.5x worst two legs $8.1, within cap: yes; 1.0x worst two legs $8.77, within cap: yes; 1.5x worst two legs n/a, within cap: n/a (fewer than two legs pass)
  - Each leg at minimum lot; combined minimum-lot stop risk must stay within the 2% aggregate open-risk cap ($10). Hedge ratios other than 1:1 may need a larger leg, which can breach the cap.
- Overlap: Pairs family otherwise eliminated (R01-R03, R05-R07) for decay.
- Complementarity: Market-neutral relative-value exposure, potentially complementary to directional trend, but weak evidence.
- Audit notes:
  - R04: Only supporting FX evidence is a non-peer-reviewed SSRN working paper (Lemishko et al.), ~0.49%/yr unlevered, swaps excluded, no multiple-testing adjustment.
  - R04: Two legs use 2 of 4 position slots and double min-lot exposure; hedge ratios not matchable at 0.01 lot.
  - R04: Weak conditional; acceptable only as a low-priority Gate 3 hypothesis.

### 7. R09 — Bollinger-band / z-score single-asset reversion

- Role: Bollinger-band / z-score FX reversion. Label: **Conditional**.
- Specialist C recommendation: R09 CONDITIONAL.
- Universe: 15 FX pairs.
- Conditions:
  - Must meet the minimum 1:2.5 reward:risk after costs; mean-reversion exits often target less than 2.5R.
  - Coakley et al. 2016 evidence is gross of costs ('we do not use transaction costs') and robust to snooping only before costs.
  - Short-horizon FX shows momentum rather than reversal in some studies (R08 evidence).
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY)
  - exness-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
  - icmarkets-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
- Overlap: Opposite exposure to trend; regime filters (Q07/Q01/Q02) may decide when reversion is allowed.
- Complementarity: Potential diversifier to trend in ranging regimes; untested.
- Audit notes:
  - R09: Coakley et al. 2016 re-checked: BB rules are contrarian (buy on crossing lower band); abstract says BB and RSI rules remain robustly profitable in 2006-2015.
  - R09: Coakley text: 'we do not use transaction costs'. Evidence is gross.
  - R09: Coakley RSI rule is continuation, not reversal (supports R10 elimination).
  - R09: Sample period differs within the paper: abstract 1996:10-2015:06, introduction 1997:10-2015:06. Minor.
  - R09: Mean-reversion exits often target < 2.5R, conflicting with the min 1:2.5 R:R rule (C flags this). Keep conditional only with cost- and R:R-inclusive Gate 3 test.

### 8. Q07 — Trend/volatility regime classification (ADX, vol percentile)

- Role: Simple trend/volatility regime filter (ADX, vol percentile). Label: **Conditional baseline**.
- Specialist D recommendation: Q07 CONDITIONAL.
- Universe: Filter applied to host strategy instruments.
- Conditions:
  - No primary evidence (UNVERIFIED); included as the simple baseline that Q01/Q02 must beat.
  - Evaluated only as a filter on a host strategy (trend or reversion), net of costs, OOS.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.0x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD)
  - exness-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
  - icmarkets-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
- Overlap: Overlaps Q01/Q02 (same regime information) and volatility targeting in the risk engine.
- Complementarity: Component, not standalone; adds value only if it improves a host strategy OOS after costs.
- Audit notes:
  - Q07: Unverified but correctly framed as the baseline complex models must beat.

### 9. Q01 — Markov regime-switching (HMM)

- Role: HMM regime filter. Label: **Conditional challenger vs Q07**.
- Specialist D recommendation: Q01 CONDITIONAL.
- Universe: Filter applied to host strategy instruments.
- Conditions:
  - Evidence is equity-index exposure switching vs buy-and-hold (Bulla et al. 2010); gains mostly lower volatility.
  - Must beat Q07 simple filters OOS after costs on APEX instruments and host strategies.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.0x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD)
  - exness-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
  - icmarkets-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
- Overlap: Same regime information as Q02 and Q07.
- Complementarity: Component only.
- Audit notes:
  - Q01: Equity-index evidence only; challenger to simple filters.

### 10. Q02 — Statistical jump models for regimes

- Role: Statistical jump-model regime filter. Label: **Conditional challenger vs Q07**.
- Specialist D recommendation: Q02 CONDITIONAL.
- Universe: Filter applied to host strategy instruments.
- Conditions:
  - Best-documented regime model, but equity indices only (Shu et al.: S&P 500 Sharpe 0.68 vs B&H 0.48 vs HMM 0.54), never compared with simple filters.
  - Must beat Q07 simple filters OOS after costs on APEX instruments and host strategies.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.0x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD); 1.5x 20/20 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY, XAUUSD, XAGUSD, WTI, BRENT, BTCUSD)
  - exness-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
  - icmarkets-standard: 0.5x 15/21 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/21 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/21 (none)
- Overlap: Same regime information as Q01 and Q07.
- Complementarity: Component only.
- Audit notes:
  - Q02: Equity indices only.

### 11. S01/S02 — Round-number support/resistance (S01 S/R levels + S02 order clustering)

- Role: Objective round-number support/resistance (one component). Label: **Conditional filter component**.
- Specialist C recommendation: S01 CONDITIONAL, S02 CONDITIONAL.
- Universe: FX pairs (Osler sample: DEM, JPY, GBP in the 1990s).
- Conditions:
  - Informational effect only: bounce frequency 60.8% vs 56.2% at artificial levels (Osler 2000, Table 8); not shown profitable.
  - Use only as a filter/level input to another candidate; must add value net of costs in Gate 3.
  - S01 and S02 share author and mechanism; counted once.
- Feasibility by profile (instruments passing):
  - exness-standard-cent: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY)
  - exness-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
  - icmarkets-standard: 0.5x 15/15 (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, EURGBP, GBPJPY, EURJPY, AUDJPY, AUDCAD, GBPCHF, CHFJPY, NZDJPY); 1.0x 5/15 (USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY); 1.5x 0/15 (none)
- Overlap: S01 and S02 are one component.
- Complementarity: Possible entry/exit filter for trend or reversion candidates.
- Audit notes:
  - S01: Osler 2000 re-checked: 60.8% vs 56.2% (Table 8). Informational effect only; filter use is appropriate.
  - S01: DEM/JPY/GBP sample from the 1990s; not re-tested on current majors.
  - S02: Mechanism for S01; same author; count once.

Combination hypothesis (not a candidate): T12 = T02 + M03, tested only if both pass individually.

## Class 2 — Rules / overlays for the risk & evaluation framework

| IDs | Item | Role | Conditions |
|---|---|---|---|
| P07 | Fixed-fractional ATR position sizing (round down to lot step; skip if below minimum lot) | Baseline sizing rule of the risk engine | Risk per trade fixed at 1% ($5); include spread/commission/expected slippage in the risk amount. Round the computed volume DOWN to the broker's volume step; skip the trade if the result is below volume_min or if minimum-lot risk exceeds $5. Owner-mandated rule; not a strategy and not counted toward the 10-15 target. |
| P01, P02, M08 | Volatility scaling / volatility targeting (ONE Gate 3 question) | Risk overlay question | Merged: P01 volatility targeting, P02 volatility-managed portfolios, M08 volatility-scaled momentum, plus the vol-scaling embedded in T01/T02. Harvey et al. 2018: Sharpe effect negligible for fixed income, currencies and commodities; tail-risk reduction is the 'one unambiguous effect'. Kim et al. 2016 (via HLWZ) attribute TSM profits partly to volatility scaling. Cederburg et al. 2020 and Barroso & Detzel 2021: real-time, cost-adjusted benefits often fail. M08 evidence is US equity momentum. On standard accounts at 0.01 lot, scaling collapses to trade / no-trade; works as designed only on cent sizing or larger capital. Gate 3 tests scaled vs unscaled versions of the same signals on APEX instruments, per broker profile. |
| P03 | Risk-budget split (equal risk contribution / inverse volatility) | Portfolio budgeting rule | Only relevant when more than one position is open; at 2-4 positions it is a budgeting rule, not a performance source. Must respect the 2% aggregate open-risk cap and 1% per trade. |
| P06 | Drawdown control (exposure cut on drawdown) | Risk overlay | Evidence (Kaminski & Lo 2014) supports loss-triggered de-risking only when returns are persistent; test only as an overlay on trend strategies. Always subordinate to the hard 2.5% daily drawdown limit ($12.50); cannot loosen it. Gate 1 citation mismatch: catalogue URL is the Man volatility-targeting page (see corrections log). |
| Q04 | EWMA default volatility estimator (GARCH as challenger) | Volatility estimator for sizing/stops | EWMA is the default; no evidence GARCH improves trading outcomes over EWMA (Chincarini 2007; Romero & Opschoor 2026). GARCH tested only as a Gate 3 challenger for the risk engine. |
| X05 | Novy-Marx & Velikov cost discipline | Gate 3 evaluation rule | Evaluate every candidate net of costs and turnover; prefer low-turnover implementations and buy/hold spreads. Evaluation rule, not a strategy. |
| X03 | FX liquidity and cost-model reference (Karnaukh, Ranaldo & Soderlind) | Cost-model reference | Input to the Gate 3 cost model (spreads widen in stress, at rollover and news); replace with broker-measured spreads when available. |
| F-broker-profiles | Broker feasibility gate (broker-agnostic profile) | Pre-trade feasibility gate | Reads contract size, min lot, lot step, tick value, stops level, swaps and trading hours live from MT5 symbol info into a broker profile. Order: offered -> min-lot risk + round-trip cost <= $5 budget -> stop >= stops level -> size floored to volume step -> skip if below volume_min. Fail closed: missing sizing fields block the instrument; no defaults. Profiles evaluated in Gate 2: Exness Standard Cent, Exness Standard, IC Markets Standard (documentation-based, non-authoritative until reconciled with a live MT5 snapshot). Proposed as a future ADR; no repository change made. |

## Class 3 — Diagnostics / benchmarks / methods

| ID | Item | Role | Evidence | G2 score | Audit |
|---|---|---|---|---|---|
| T03 | Huang-Li-Wang-Zhou historical-mean (TSH) benchmark | Mandatory benchmark: any trend candidate must beat a static historical-mean rule and be judged on timing value. | VERIFIED | 60 | CONFIRM |
| T07 | Sullivan-Timmermann-White Reality Check / data-snooping control | Gate 3 multiple-testing control, together with deflated Sharpe ratio and logged trial counts. | VERIFIED | 46 | CONFIRM |
| M07 | Momentum/carry crash stress test | Gate 3 risk requirement: momentum and carry components must be stress-tested for panic-state crashes; crash risk cannot be diversified away in a 1-2 position book. | VERIFIED | 70 | CONFIRM |

## Report C — Elimination report (53 entries)

Eliminated means not advanced as a separate candidate. Variants may still inform implementation; ML is parked as a later research track.

| ID | Entry | Family | Specialist rec. | Evidence | G2 score | Reason category | Reason | Audit verdict |
|---|---|---|---|---|---|---|---|---|
| T04 | Volatility-estimator and trading-rule variants of TSMOM (Baltas & Kosowski) | Trend-following | CONDITIONAL | PARTIALLY VERIFIED | 54 | Duplicate / variant / combination, not a separate candidate | Useful design guidance (prefer lower-turnover trend rules; efficient vol estimators) but not a separate strategy. Fold into the T02 trend engine as an implementation option. Note: Design guidance only (lower-turnover rules, vol estimators); may inform the T02 implementation and the Q04 estimator choice. | CONFIRM |
| T05 | EWMAC multi-speed trend (Carver) | Trend-following | CONDITIONAL | UNVERIFIED | 52 | Duplicate / variant / combination, not a separate candidate | Same exposure as T02 with a different filter; treat as an alternative signal implementation inside the trend engine, restricted to slow speeds. Not an independent survivor. Note: EWMAC is an alternative signal implementation of the same trend exposure; slow speeds only. | CONFIRM |
| T06 | Moving-average and trading-range break rules (Brock, Lakonishok & LeBaron 1992) | Trend-following | ELIMINATE | PARTIALLY VERIFIED | 39 | Decayed / failed out of sample | Equity-index evidence that did not survive out-of-sample; superseded by T02/T05 as trend implementations. | CONFIRM |
| T08 | Donchian channel breakout (Turtle-style) | Trend-following / breakout | CONDITIONAL | UNVERIFIED | 44 | Duplicate / variant / combination, not a separate candidate | Plausible breakout expression of trend but no verified standalone evidence; test in Gate 3 only as an alternative signal within the trend engine, benchmarked against T02. Note: Audit challenge: record as one trend-signal variant together with B05, not a conditional survivor. | CHALLENGE |
| T10 | Multi-speed trend with volatility scaling (institutional CTA style) | Trend-following | ELIMINATE | PARTIALLY VERIFIED | 53 | Duplicate / variant / combination, not a separate candidate | Not a distinct strategy; duplicates T02/T05. Eliminate as separate candidate, use Man findings as cost/speed context. | CONFIRM |
| T11 | Dual moving-average crossover (single market) | Trend-following | ELIMINATE | UNVERIFIED | 38 | Duplicate / variant / combination, not a separate candidate | Duplicate, no independent evidence; subsumed by multi-speed trend. | CONFIRM |
| T12 | Trend + carry combination | Trend-following / carry | CONDITIONAL | UNVERIFIED | 41 | Duplicate / variant / combination, not a separate candidate | Defer to Specialist B for carry evidence; do not count as a trend survivor. Note: Audit challenge: record as a Gate 3 combination hypothesis (T02 + M03), not a candidate in its own right. | CHALLENGE |
| M01 | Cross-sectional equity momentum | Momentum | ELIMINATE | CITATION PROBLEM | 54 | Outside APEX universe / not transferable | Foundational evidence for momentum, but it is an equity strategy outside the APEX universe and needs a wide cross-section. Keep as background literature only. | CONFIRM |
| M02 | Currency cross-sectional momentum | Momentum | ELIMINATE | PARTIALLY VERIFIED | 45 | Needs broad cross-section; reason corrected by audit | Eliminated as a standalone cross-sectional strategy (needs many currencies; not capturable with 2-4 small positions). CORRECTION: the specialist's statement that developed-currency momentum is 'basically non-existent' after costs overstates the source. BIS WP 366 Table A.13 (15 developed countries, after costs): MOM(3,1) 3.32% p.a. [t 2.05], significant, alongside MOM(1,1) 0.79% [t 0.44]. Kept visible as a minority finding; its time-series analogue overlaps T01/T02. | CHALLENGE |
| M04 | Value and momentum everywhere | Momentum / value | CONDITIONAL | VERIFIED | 62 | Duplicate / variant / combination, not a separate candidate | Verified, high-quality cross-asset evidence, but it is a portfolio result. CONDITIONAL only as a design principle (value and momentum diversify each other) and as time-series analogues for Gate 3; not as a cross-sectional strategy. Overlaps Specialist A on time-series momentum - director should dedupe. Note: Design principle only (value and momentum diversify); time-series analogues overlap trend. | CONFIRM |
| M05 | FX value (PPP / real exchange rate reversion) | Value | ELIMINATE | PARTIALLY VERIFIED | 44 | Weak evidence / horizon incompatible with stops | Weak standalone significance, very slow horizon incompatible with the stop/risk limits, and out-of-sample doubts. At most a slow macro context variable, not a strategy. | CONFIRM |
| M06 | Cryptocurrency momentum and risk factors | Momentum | ELIMINATE | PARTIALLY VERIFIED | 43 | Outside APEX universe / not transferable | Real cross-sectional crypto evidence, but unusable with one coin and infeasible at min lot on $500. | CONFIRM |
| M10 | Combining mean reversion and momentum in FX | Momentum / mean reversion | ELIMINATE | VERIFIED | 21 | Unvalidated source / look-ahead | Unvalidated tutorial with look-ahead in the reversal feature. Eliminate. | CONFIRM |
| M11 | Factor timing with valuation and momentum | Momentum / value | ELIMINATE | VERIFIED | 38 | Outside APEX universe / not transferable | About timing equity factor allocations; outside APEX markets. Eliminate as a strategy candidate. | CONFIRM |
| R01 | Distance-method pairs trading | Mean reversion / pairs | ELIMINATE | PARTIALLY VERIFIED | 45 | Decayed / failed out of sample | Historically real in US equities but decayed; no verified transfer to our markets; poor fit with min-lot constraints. | CONFIRM |
| R02 | Pairs trading decay (Do & Faff 2010) | Mean reversion / pairs (evidence check) | ELIMINATE | VERIFIED | 44 | Decayed / failed out of sample | Verified decay evidence; not a candidate strategy in its own right. | CONFIRM |
| R03 | Recent sector-ETF pairs replication (Papers With Backtest) | Mean reversion / pairs (evidence check) | ELIMINATE | VERIFIED | 30 | Negative or decayed after costs | Post-2010 losses after modest costs. | CONFIRM |
| R05 | Copula pairs trading | Mean reversion / pairs | ELIMINATE | VERIFIED | 37 | Negative or decayed after costs | After costs the edge is ~5 bp/month in equities. | CONFIRM |
| R06 | Ornstein-Uhlenbeck residual statistical arbitrage (Avellaneda & Lee) | Mean reversion / statistical arbitrage | ELIMINATE | VERIFIED | 42 | Outside APEX universe / not transferable | Equity cross-sectional method, not portable to our universe or constraints. | CONFIRM |
| R07 | Gold-silver long-run relationship / ratio reversion | Mean reversion / pairs | ELIMINATE | PARTIALLY VERIFIED | 29 | Unstable relationship and infeasible at min lot | Unstable relationship, no costed rule evidence, and both legs infeasible under constraints. | CONFIRM |
| R08 | Short-horizon reversal | Mean reversion | ELIMINATE | PARTIALLY VERIFIED | 34 | Negative or decayed after costs | FX evidence points to short-horizon momentum rather than reversal, and cost-adjusted intraday reversal is negative. | CONFIRM |
| R10 | RSI / oscillator mean reversion | Mean reversion | ELIMINATE | PARTIALLY VERIFIED | 37 | No verified evidence | No verified evidence for contrarian RSI after costs. | CONFIRM |
| R11 | FX intraday seasonality around fixings | Mean reversion / intraday | ELIMINATE | VERIFIED | 53 | Negative or decayed after costs | Robust pattern but negative after costs for takers. Useful as an execution-timing/avoidance input, not a strategy. Note: Retain as an execution-timing note (fixing-time effects), not a strategy. | CONFIRM |
| R12 | VWAP mean reversion (intraday) | Mean reversion | ELIMINATE | UNVERIFIED | 27 | No verified evidence | No verifiable evidence. | CONFIRM |
| B01 | Opening range breakout (stocks in play) | Breakout | ELIMINATE | PARTIALLY VERIFIED | 39 | Outside APEX universe / not transferable | Evidence is equity-specific and relies on cross-sectional stock selection; not transferable to our markets. | CONFIRM |
| B02 | Volatility-contraction breakout (squeeze) | Breakout / volatility expansion | ELIMINATE | UNVERIFIED | 25 | No verified evidence | No verified evidence. | CONFIRM |
| B03 | ATR / volatility breakout (open +/- k*ATR) | Breakout / volatility expansion | ELIMINATE | UNVERIFIED | 25 | No verified evidence | No verified evidence; intraday cost concerns. | CONFIRM |
| B04 | Inside-bar / NR7 narrow-range breakout | Breakout | ELIMINATE | UNVERIFIED | 27 | No verified evidence | No verified evidence. | CONFIRM |
| B05 | Trading-range breakout (channel) | Breakout | ELIMINATE | PARTIALLY VERIFIED | 37 | Duplicate / variant / combination, not a separate candidate | Duplicate of T08 with evidence of OOS decay; eliminate as separate candidate. | CONFIRM |
| S03 | Algorithmic chart patterns (Lo, Mamaysky & Wang 2000) | Market structure / price action | ELIMINATE | PARTIALLY VERIFIED | 39 | No verified evidence | Shows objective pattern detection is possible, but no costed, market-relevant edge. | CONFIRM |
| S04 | Fair value gap (FVG) retest | Market structure / SMC | ELIMINATE | PARTIALLY VERIFIED | 31 | SMC/price action: independent tests negative or absent | Independent tests: Tangirala (2026, SSRN, S&P 500 daily 2010-2026): 'none of the 44 detectors beats random entry at any horizon'; for liquidity-sweep detectors 'a true edge of 30-50 basis points cannot yet be ruled out'. Mahadzva (2026, SSRN, G10 FX H1/M15, MT5 broker feed): 'no evidence that ICT/SMC concepts work as literally taught'; every strategy Deflated Sharpe 0.00 (via SetupBook summary). Tickfloor (crypto 1h 2017-2025) negative vs long benchmark. Puravida (MNQ/gold 5m, 12 months) reports PF 1.2-1.5 but small samples. | CONFIRM |
| S05 | Order blocks | Market structure / SMC | ELIMINATE | PARTIALLY VERIFIED | 30 | SMC/price action: independent tests negative or absent | No better than placebo candles in the controlled test. | CONFIRM |
| S06 | Liquidity sweeps (stop hunts) | Market structure / SMC | ELIMINATE | PARTIALLY VERIFIED | 34 | SMC/price action: independent tests negative or absent | Textbook reversal direction not supported in FX; at best a weak, unresolved effect. | CONFIRM |
| S07 | Break of structure / change of character | Market structure / SMC | ELIMINATE | PARTIALLY VERIFIED | 30 | SMC/price action: independent tests negative or absent | Negative test; duplicates breakout logic. | CONFIRM |
| S08 | ICT Silver Bullet / kill zones / OTE | Market structure / SMC | ELIMINATE | PARTIALLY VERIFIED | 26 | SMC/price action: independent tests negative or absent | No verified positive evidence. | CONFIRM |
| S09 | SMC combined 'perfect setup' | Market structure / SMC | ELIMINATE | VERIFIED | 22 | SMC/price action: independent tests negative or absent | Sample too small; components unsupported. | CONFIRM |
| Q03 | Kalman filter for dynamic hedge ratios / trend | Statistical model | ELIMINATE | CITATION PROBLEM | 26 | No verified evidence (citation mismatch) | Citation mismatch and no verified performance evidence; pairs implementation is infeasible under min-lot constraints. | CONFIRM |
| Q05 | HAR-RV realised volatility | Statistical model / volatility | CONDITIONAL | PARTIALLY VERIFIED | 52 | Estimator, no benefit over EWMA; later research track | Credible forecasting model but adds data requirements without demonstrated sizing benefit over EWMA. Later research track. Note: Later research track: needs intraday data, no demonstrated sizing benefit over EWMA. | CONFIRM |
| Q06 | Bayesian online changepoint detection | Statistical model / regime | ELIMINATE | PARTIALLY VERIFIED | 37 | No verified evidence | Statistical detection method without trading evidence; at most a feature inside later ML research. | CONFIRM |
| L01 | ML asset pricing (trees, NNs) | Machine learning | ELIMINATE | VERIFIED | 50 | ML: out of v1, parked as later research track | Strong evidence within US equities, but not applicable to APEX markets or constraints. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L02 | Deep momentum networks | Machine learning | ELIMINATE | VERIFIED | 47 | ML: out of v1, parked as later research track | Large gross gains, but cost-adjusted edge over simple TSMOM is marginal; complexity and turnover unjustified for v1. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L03 | Momentum Transformer | Machine learning | ELIMINATE | VERIFIED | 45 | ML: out of v1, parked as later research track | Impressive gross diversified results, but FX legs and cost sensitivity undermine relevance for APEX. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L04 | LSTM equity prediction | Machine learning | ELIMINATE | VERIFIED | 28 | ML: out of v1, parked as later research track | Equity cross-sectional strategy whose edge decayed after 2010. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L05 | Trees/forests/DNN statistical arbitrage | Machine learning | ELIMINATE | VERIFIED | 29 | ML: out of v1, parked as later research track | Equity stat-arb, pre-cost, declining; not applicable. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L06 | Deep reinforcement learning for trading | Machine learning / RL | ELIMINATE | VERIFIED | 41 | ML: out of v1, parked as later research track | Positive in-paper results but short sample, no independent replication, high complexity. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| L07 | Meta-labelling | Machine learning | ELIMINATE | CITATION PROBLEM | 28 | ML: out of v1, parked as later research track | No verified evidence; citation mismatch; later research track at most. Note: Parked as a later research track; re-entry requires pre-registered protocol, simple baselines, cost stress, logged trials with PBO/DSR. | CONFIRM |
| P04 | Hierarchical Risk Parity | Portfolio / risk | ELIMINATE | PARTIALLY VERIFIED | 44 | Low value at this portfolio size / granularity | Unnecessary at this portfolio size; simpler inverse-vol/ERC budgeting covers the same need. | CONFIRM |
| P05 | Fractional Kelly sizing | Portfolio / risk | ELIMINATE | CITATION PROBLEM | 49 | Conflicts with fixed 1% risk rule | Fractional Kelly is a reasonable caution about overbetting, but it conflicts with the fixed-risk rule and adds estimation risk. Do not use unless the owner approves replacing fixed 1% sizing. | CONFIRM |
| P08 | Correlation-aware exposure limits | Portfolio / risk | CONDITIONAL | UNVERIFIED | 52 | Duplicate / variant / combination, not a separate candidate | Sensible risk-engine rule but evidence not verified. Conditional pending source check; implement as simple currency concentration limits rather than estimated correlation optimisation. Note: Audit challenge: unverified and same source as T04 (Baltas & Kosowski); portfolio-construction note only. | CHALLENGE |
| X01 | Almgren-Chriss optimal execution | Execution / costs | ELIMINATE | UNVERIFIED | 37 | Institutional execution, not retail MT5 | Not relevant at retail minimum size. | CONFIRM |
| X02 | Avellaneda-Stoikov market making | Execution / costs | ELIMINATE | UNVERIFIED | 30 | Institutional execution, not retail MT5 | Out of scope for a retail MT5 taker. | CONFIRM |
| X04 | Empirical trading cost estimates (Frazzini, Israel & Moskowitz) | Execution / costs | ELIMINATE | PARTIALLY VERIFIED | 43 | Outside APEX universe / not transferable | Institutional equity costs do not represent retail CFD costs; broker documentation is the right source. | CONFIRM |
| X06 | Turnover buffering / rebalance thresholds | Execution / costs | CONDITIONAL | PARTIALLY VERIFIED | 44 | Low value at this portfolio size / granularity | Compatible with X05 turnover reduction but low standalone evidence and limited use at min-lot granularity. Note: Compatible with X05 turnover control but moot at minimum-lot granularity. | CONFIRM |

**M02 correction.** Specialist original reason: Headline ~10% p.a. comes from broad samples incl. emerging currencies and before costs; in developed currencies net returns are near zero. Not capturable with 2-4 small positions. Its near-zero correlation with carry is noted for completeness but does not rescue executability.

## Unresolved-disagreement register

### DR-01 — Broker feasibility basis (Method resolved (broker-agnostic); live specs pending)

- **A, B, C:** Used Gate 1 assumptions (oil 100 bbl/lot, min 0.01).
- **E:** Used IC Markets specs (oil/gas min 0.5 lot; silver 1,000 oz).
- **Owner:** Has since named Exness.
- Audit: Exness: USOIL/UKOIL 1000 BBL per lot, min 0.01 (10 bbl at min lot); silver 5000 oz; gold 100 oz. On Exness Standard only USDJPY and EURGBP fit $5 at 1x ATR.
- Director handling: Feasibility now uses the broker-agnostic model in F with three profiles (Exness Standard, Exness Standard Cent, IC Markets Standard). Documentation profiles are non-authoritative until reconciled with live MT5 symbol info.
- Resolving test: Load the owner's live MT5 broker profile and recompute the feasible universe per stop multiple.

### DR-02 — Cent account coverage (Open — owner decision)

- **E:** Cent accounts make every instrument fit.
- **Audit / F:** Exness Standard Cent offers XAU, XAG, oil and BTC cent symbols but not natural gas; BTCUSDc is MT5-only and entity-dependent. Silver and oil cent contract sizes are derived, not confirmed per symbol.
- Audit: Gold cent ~ $1.35 at 1.5x ATR (secondary spec). Cent spreads 'from 0.3 pips'.
- Director handling: Recorded as an open owner decision; no control loosened.
- Resolving test: Owner decision on account type, plus MT5 Symbol Specification check of cent contract sizes, spreads and swaps.

### DR-03 — Oil feasibility for M09 and trend (Resolved for profiling; depends on owner account decision)

- **B:** WTI/Brent pass the min-lot check under the 100-bbl assumption.
- **A:** Oil feasibility depends on contract size.
- **Audit / F:** On Exness Standard oil fails (~$28-29 at 1x ATR); on IC Markets ~ $139-146.
- Audit: M09's feasibility premise does not hold on Exness Standard.
- Director handling: M09 kept conditional, feasible only on Exness Standard Cent.
- Resolving test: Gate 3 runs M09 only on the cent profile with curve data; standard profiles skip oil via the feasibility gate.

### DR-04 — Volatility scaling (P01 / P02 / M08 and vol-scaling inside T01/T02) (Open — Gate 3 test)

- **A:** T01/T02 are vol-scaled TSMOM.
- **B:** M08 vol-scaled momentum is a conditional overlay (equity evidence).
- **E:** P01 advances as a tail-risk overlay; P02 conditional; cites Cederburg and Barroso & Detzel critiques.
- **Harvey et al. 2018:** Negligible Sharpe effect for fixed income, currencies and commodities; reduces extreme returns.
- **Kim et al. 2016 (via HLWZ):** TSM profits are driven partly by volatility scaling.
- Audit: Same mechanism counted in three places; resolve as one overlay question.
- Director handling: Merged into ONE class-2 Gate 3 question: volatility scaling.
- Resolving test: Gate 3: scaled vs unscaled versions of T02/T01 (and M03 if tested) on APEX instruments, per profile, net of costs; compare Sharpe, max drawdown, tail loss (CVaR) and skew; check lot-granularity collapse on standard profiles.

### DR-05 — Trend vs momentum overlap (Resolved by director classification)

- **A:** T01/T02/T04/T05/T08 are one exposure.
- **B:** M04 includes time-series analogues; M02 time-series analogue overlaps A.
- **D:** L02/L03/L06 are ML versions of TSMOM.
- Audit: Count one trend exposure; do not count M04, T01, T04, T05, T08 as separate survivors.
- Director handling: T02 is the trend reference and T01 the baseline; T04, T05, T08, M04 eliminated as separate candidates (variants).
- Resolving test: Gate 3 signal-correlation check between trend variants; count one exposure in portfolio construction.

### DR-06 — Trend + carry (T12) (Parked as combination hypothesis)

- **A:** Conditional, unverified, deferred to B.
- **B:** Did not assess the combination directly.
- Audit: Record as a combination hypothesis for Gate 3, not a survivor.
- Director handling: T12 eliminated as a separate candidate; kept as combination hypothesis T02 + M03.
- Resolving test: Gate 3: only if T02 and M03 each pass individually, test the combination against each alone, net of swaps.

### DR-07 — P08 vs T04 (Resolved by director classification)

- **E:** P08 correlation-aware exposure limits, source Baltas & Kosowski, unread.
- **A:** T04 same paper, trend design guidance.
- Audit: Same source; count once. P08 conditional unsupported as an exposure-limit rule.
- Director handling: Both eliminated as separate candidates; portfolio-construction note only.
- Resolving test: None required for Gate 3 unless currency-concentration limits are designed; then read Baltas & Kosowski in full.

### DR-08 — Stop-loss evidence (Resolved (no conflict))

- **A:** Uses Kaminski & Lo (stops help only with momentum).
- **E:** Uses Kaminski & Lo for P06.
- Audit: Consistent; same source, count once.
- Director handling: Counted once; P06 kept as class-2 overlay subordinate to the hard 2.5% daily limit.
- Resolving test: Gate 3 overlay test of P06 on trend candidates within the hard daily limit.

### DR-09 — Hutchinson 2022 citations (Resolved (citation note))

- **A:** Cites RIBAF 63 'Technical trading rule profitability in currencies: It's all about momentum' (0.66 -> 0.06).
- **B:** Cites IRFA 'Are carry, momentum and value still there in currencies?' (+0.39 -> -0.32); cites IRFA volume 76.
- Audit: Two different papers by the same author team; not double counting, but not independent teams. Crossref gives IRFA volume 83.
- Director handling: Both kept as separate sources; recorded in corrections log (volume fix).
- Resolving test: None; bibliographic correction only.

### DR-10 — Scoring vs disposition (Resolved by director classification)

- **Specialists:** Total scores used within each family (e.g. M07 70 conditional diagnostic; P07 62 ADVANCE with evidence 8/20; T08 44 conditional vs B05 37 eliminated; R11 53 eliminated).
- **Audit:** Scores are not comparable across specialists as a ranking of tradability.
- Audit: Rank by disposition category (strategy / component / diagnostic / rule), not by total score.
- Director handling: Classification into three classes precedes any score; scores shown for information only.
- Resolving test: Gate 3 replaces judgement scores with net-of-cost OOS results.

### DR-11 — Trend: portfolio-level vs single-asset evidence (Open — Gate 3 test)

- **A / HOP 2017, MOP 2012:** Diversified trend is profitable net of costs over a century (net Sharpe 0.76, 1880-2016; 0.41 in 2010-2016); positive in every decade.
- **HLWZ 2020:** Asset-by-asset TSM predictability is weak (47/55 assets t < 1.65); TSM performs about the same as a historical-mean strategy; single-asset Sharpe on APEX instruments ~0-0.14 (EUR/USD 0.03, GBP/USD 0.00, Gold 0.12). HLWZ concede the TSM strategy was profitable.
- **Constraint:** At most 2 full-risk positions, so the diversification behind 0.76 is unavailable.
- Audit: T02 relabelled trend reference, conditional; must beat the historical-mean benchmark and a long-only tilt.
- Director handling: T02 conditional trend reference; T01 baseline; T03 mandatory benchmark.
- Resolving test: Gate 3: T02 and T01 vs T03 historical-mean rule and buy-and-hold, per instrument and on the feasible 1-2 position portfolio, net of costs, with multiple-testing control.

### DR-12 — Holding horizon vs stop size and $5 risk (Open — owner decision)

- **A:** Verified trend evidence is daily-to-monthly; slow speeds lose less to costs; D1/H4 favoured.
- **Constraint:** Slow trend needs stops on the scale of D1 ATR, which exceed $5 at 0.01 lot on most instruments on standard profiles.
- **Shorter stops:** Intraday stops fit the $5 budget on more instruments, but intraday technical profits are largely removed by spreads (Frömmel & Lampaert 2016; Man AHL speed study).
- Audit: Owner decision; no control loosened.
- Director handling: Left open for the owner; cent profile removes the conflict for offered instruments.
- Resolving test: Owner decision on account/horizon, then Gate 3 tests D1/H4 signals on feasible instruments per profile.

## Minority findings (kept visible)

1. HLWZ 2020: TSM profit is real historically but close to a historical-mean strategy; per-asset predictability weak. _(bears on T02, T01, T03)_
2. HOP 2017: 2010-2016 net Sharpe 0.41; 1-month signal gross Sharpe 0.06 in that decade. _(bears on T02)_
3. BIS WP 366 Table A.13: developed-currency MOM(3,1) 3.32% p.a. [t 2.05] after costs (15 developed countries). M02 stays eliminated as a standalone cross-sectional strategy. _(bears on M02)_
4. Mahadzva 2026: CHoCH+FVG fade significant OOS on EURUSD/AUDUSD H1 before deflation, but fails DSR. _(bears on S04, S07)_
5. Mahadzva 2026: liquidity sweeps predict continuation, not reversal (65/66 fold selections). _(bears on S06)_
6. Tangirala 2026: a 30-50 bp edge for two liquidity-sweep detectors cannot be ruled out (S&P 500 daily). _(bears on S06)_
7. Puravida practitioner tests: small positive profit factors for some SMC setups, small samples. _(bears on S04-S09)_
8. Babayans 2026: 'A trend filter alone is not a viable strategy once financing is charged' (gold intraday). _(bears on intraday trend, swaps)_
9. Harvey et al. 2018 vs Kim et al. 2016 (via HLWZ): conflicting views on whether volatility scaling adds Sharpe for trend/FX/commodities. _(bears on volatility scaling (class 2))_
10. Cederburg et al. 2020 and Barroso & Detzel 2021: volatility-managed portfolios often fail to improve real-time, cost-adjusted performance. _(bears on P01, P02, M08)_
11. Hutchinson et al. 2022 (IRFA): carry/momentum/value OOS Sharpe fell from +0.39 to -0.32 (abstract only). _(bears on M03, M02)_

## Corrections log for the Gate 1 catalogue (Gate 1 files not edited)

| Entry | Gate 1 URL / citation | Resolves to / issue | Correction |
|---|---|---|---|
| Q03 | https://www.tandfonline.com/doi/full/10.1080/14697680903124632 State-space methods in pairs trading (practitioner/quant literature; no primary source retrieved in Gate 1) | Avellaneda & Lee (2010), 'Statistical arbitrage in the US equities market', Quantitative Finance | Remove the mismatched URL; correct Kalman source still to be identified (D suggests possibly de Moura, Pizzinga & Zubelli 2016). Disposition unchanged: eliminated. |
| L07 | https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2708678 Lopez de Prado, 'Advances in Financial Machine Learning' (2018) - not directly retrieved | Lopez de Prado, 'Building Diversified Portfolios that Outperform Out-of-Sample' (SSRN 2708678) | Point to Advances in Financial Machine Learning (2018), meta-labelling chapter. Correct source not yet checked. Disposition unchanged: eliminated for v1, parked. |
| P05 | https://www.pm-research.com/content/iijpormgmt/36/4/60 Kelly (1956) criterion; practitioner fractional use (Thorp) - not retrieved in Gate 1 | Maillard, Roncalli & Teiletche, 'The Properties of Equally Weighted Risk Contribution Portfolios', JPM 36(4) 60-70 | Point to Thorp (2006), 'The Kelly Criterion in Blackjack, Sports Betting, and the Stock Market' (read by E) or Kelly (1956). Disposition unchanged: eliminated. |
| P06 | https://www.man.com/insights/the-impact-of-volatility-targeting Practitioner risk management; CPPI-like rules | Man Group, 'The impact of volatility targeting' | Point to Kaminski & Lo (2014), 'When do stop-loss rules stop losses?', Journal of Financial Markets 18, 234-254. Disposition: class 2 overlay. |
| T10 | https://www.man.com/insights/the-impact-of-volatility-targeting Man AHL / AQR trend-following research tradition (institutional) | Man Group, 'The impact of volatility targeting' (same URL as P06) | Point to Man AHL, 'The Need for Speed in Trend-Following Strategies' (used by A). Disposition unchanged: eliminated as duplicate. |
| M01 | https://doi.org/10.1111/jofi.12021 Jegadeesh & Titman (1993), Journal of Finance (canonical; not directly retrieved in Gate 1 searches) | Asness, Moskowitz & Pedersen (2013), 'Value and Momentum Everywhere', JF 68(3) | Point to Jegadeesh & Titman (1993), JF 48(1), DOI 10.1111/j.1540-6261.1993.tb04702.x. Disposition unchanged: eliminated. |
| B-Hutchinson-IRFA-volume |  Specialist B cites Hutchinson et al. (2022) IRFA as volume 76 | Crossref: IRFA volume 83 (Oct 2022) | Correct volume to 83. Also note DR-09: A and B cite two different Hutchinson et al. 2022 papers (RIBAF 63 and IRFA 83). |

## Progress dashboard (protocol section 10)

| Metric | Value |
|---|---|
| Total tasks | 8 (A trend/breakout, B momentum/carry/macro, C mean reversion/structure, D quant/ML, E risk/execution, Z independent audit, F broker profiles, Director integration (this report)) |
| Submitted | 8 |
| Independently reviewed | 5 — Specialist reports A-E audited by Z (66 CONFIRM, 11 CHALLENGE, 0 OVERTURN). F broker profiles checked against the auditor's Exness spec check; director integration awaits owner review. |
| Accepted by owner | 0 — Gate 2 integration is submitted for owner sign-off; nothing is owner-accepted yet. |
| In progress | 0 |
| Blocked | 0 |
| Under review | 1 (director integration, awaiting owner sign-off) |
| Entries reviewed | 77 |
| Verification after Gate 2 | VERIFIED 28 · PARTIALLY VERIFIED 33 · UNVERIFIED 12 · CITATION PROBLEM 4 (Gate 1: 66 of 77 unverified) |
| Audit verdicts | CONFIRM 66 · CHALLENGE 11 · OVERTURN 0 |
| Sources collected (unique after dedup) | 112 = 102 research + 10 broker/platform/third-party pages; 115 listed before dedup |
| Strategies discovered | 77 catalogue entries |
| Class 1 candidates | 11 (12 entries) |
| Class 2 rules/overlays | 9 catalogue entries + broker feasibility gate from F |
| Class 3 diagnostics | 3 |
| Strategies rejected (eliminated) | 53 (incl. 7 ML parked) |
| Evidence gaps | 13 |

Evidence gaps:
- Live MT5 broker specs not yet read: Exness volume step, stops level, typical spreads, swap tables; cent contract sizes for silver and oil unconfirmed per symbol.
- Retail slippage not measured; Gate 3 slippage cases are assumptions.
- Q07 simple regime filters have no primary source (UNVERIFIED).
- T09 evidence abstract-only and from a multi-coin rotation, not BTC alone.
- M09: Szymanowska et al. full text not checked; futures-curve data access and broker roll pass-through unknown.
- M03: LRV figures from working-paper version; published RFS 2011 not checked; broker swap markup unknown.
- R04: only non-peer-reviewed FX evidence; swaps excluded; no multiple-testing adjustment.
- R09: evidence gross of costs; compatibility with 1:2.5 R:R untested.
- Q01/Q02: no evidence on FX, commodities or crypto, and never compared with simple filters.
- S01/S02: 1990s DEM/JPY/GBP sample; not re-tested on current majors; not shown profitable.
- Trend: single-asset edge on APEX instruments weak; portfolio evidence not transferable to a 1-2 position book.
- Six Gate 1 citation mismatches and one volume error pending correction in the Gate 1 catalogue.
- Correct primary sources for Q03 and L07 not yet identified/checked.

## Owner decisions needed

- **Account type / capital / universe** (Open): Exness Standard Cent: all 20 offered instruments fit $5 risk even at 1.5x D1 ATR (natural gas not offered; BTC cent MT5-only). / Add capital: on standard profiles, equity needed for 1% at 1x ATR ranges from ~$377 (EURGBP) to ~$8,977 (gold) on Exness Standard. / Narrower universe on standard account: at 1x ATR only USDJPY, NZDUSD, EURGBP, AUDCAD, NZDJPY fit; nothing fits at 1.5x ATR.
- **Holding horizon** (Open): D1/H4 slow signals (best cost evidence) need D1-scale stops. / Intraday stops fit $5 on more standard-account instruments but sit where cost evidence is worst.
- **Gate 3 start and proposal** (Open): Approve, amend or reject the Gate 3 proposal below.
- **Gate 1 catalogue corrections** (Open): Approve a docs/research PR applying the corrections log (not done; Gate 1 files untouched).
- **Broker-agnostic profile ADR** (Open): Approve drafting the ADR proposed in F through a PR.

## Gate 3 proposal (proposal only)

PROPOSAL ONLY — not started; requires owner approval.

**Datasets (free only):**
- Owner's MT5 terminal history export (primary, broker-specific OHLC and specs) once connected
- Dukascopy historical tick bid/ask (FX, metals, some commodities; spread estimation)
- HistData.com 1-minute FX
- Yahoo Finance daily (proxy; futures proxies for CFDs need roll handling)
- FRED / EIA daily WTI, Brent, Henry Hub spot; futures term-structure for M09 only if a free curve source is found (e.g. EIA/CME public settlements) — availability to be confirmed
- Binance public data (data.binance.vision) for BTC
- Central bank policy rates as a carry approximation until broker swaps are read

**Quality checks:** Normalise to UTC; Weekend/holiday handling; Duplicate/missing bars; Roll adjustment for commodity proxies; Compare at least two sources per instrument.

**Per-profile cost assumptions:**
- exness-standard-cent: Spreads not published ('from 0.3 pips'); use MT5-measured spreads when available; cent contract scaling 1/100; swaps from MT5.
- exness-standard: Spreads not published; use MT5-measured spreads; swaps from MT5 (triple swap covers weekend).
- icmarkets-standard: Published averages: FX majors Standard ~0.1 pip; raw ~0.01 pip + $7/lot round-turn commission; crosses higher (GBPJPY raw ~0.82 pip); BTC swap ~-15% p.a.
- stress: Base = spread + commission + swaps; stressed = spread x2 plus 0.5-1 pip FX slippage (assumption); stops filled at worse of stop price or gap open; weekend gaps fat-tailed.

**Walk-forward / OOS design:**
- walk forward: Rolling walk-forward: e.g. 5-year in-sample / 1-year out-of-sample windows stepped yearly (final values proposed, to be fixed before testing).
- holdout: Final untouched holdout (most recent ~2 years) opened once after selection.
- pre registration: Candidate definitions, parameter grids and acceptance thresholds fixed before running; every trial logged.
- per profile: Each candidate run on each broker profile's feasible universe using the broker feasibility gate; trades failing min-lot risk are skipped, never resized above 1%.
- sizing: P07 fixed-fractional ATR sizing with round-down and skip-below-min-lot; 2% aggregate cap; 2.5% daily DD hard limit; 1:2.5 minimum R:R.

**Benchmarks:** T03 historical-mean (TSH) rule; T01 single-lookback TSMOM baseline; Buy-and-hold (and long-only tilt); Q07 simple regime filter as baseline for Q01/Q02.

**Multiple-testing control:** Log every trial; White's Reality Check / Sullivan-Timmermann-White snooping control; deflated Sharpe ratio; report PBO where many variants are tried.

**Proposed acceptance thresholds:**
- Net-of-cost, net-of-swap OOS expectancy > 0 and OOS Sharpe above the relevant benchmark (T03 and buy-and-hold for trend) in walk-forward and holdout.
- Deflated Sharpe / Reality Check remains significant after logged trials.
- Survives stressed costs and the M07 crash stress test (momentum/carry).
- Executable within $5 risk, 2% aggregate cap, 2.5% daily DD and 1:2.5 R:R on the profile under test, with a minimum trade count set before testing.
- Regime challengers Q01/Q02 must beat Q07 net of costs OOS; volatility scaling must improve tails without degrading net Sharpe materially.

**Proposed failure conditions:**
- Net OOS result <= benchmark or <= 0 after costs
- Edge disappears under stressed costs or swaps
- Fails multiple-testing adjustment
- Not executable on any owner-approved profile without loosening controls

## Feasibility by broker profile (F, gross of costs, $5 budget)

| Instrument | Cent 0.5x / 1x / 1.5x | Exness Std 0.5x / 1x / 1.5x | IC Std 0.5x / 1x / 1.5x |
|---|---|---|---|
| EURUSD | PASS $0.03 / PASS $0.07 / PASS $0.1 | PASS $3.37 / FAIL $6.73 / FAIL $10.1 | PASS $3.37 / FAIL $6.73 / FAIL $10.1 |
| GBPUSD | PASS $0.04 / PASS $0.08 / PASS $0.12 | PASS $4.03 / FAIL $8.07 / FAIL $12.1 | PASS $4.03 / FAIL $8.07 / FAIL $12.1 |
| USDJPY | PASS $0.02 / PASS $0.04 / PASS $0.06 | PASS $2.13 / PASS $4.26 / FAIL $6.39 | PASS $2.13 / PASS $4.26 / FAIL $6.39 |
| USDCHF | PASS $0.04 / PASS $0.07 / PASS $0.11 | PASS $3.68 / FAIL $7.35 / FAIL $11.03 | PASS $3.68 / FAIL $7.35 / FAIL $11.03 |
| AUDUSD | PASS $0.03 / PASS $0.06 / PASS $0.09 | PASS $2.95 / FAIL $5.91 / FAIL $8.86 | PASS $2.95 / FAIL $5.91 / FAIL $8.86 |
| NZDUSD | PASS $0.02 / PASS $0.04 / PASS $0.07 | PASS $2.23 / PASS $4.47 / FAIL $6.7 | PASS $2.23 / PASS $4.47 / FAIL $6.7 |
| USDCAD | PASS $0.03 / PASS $0.05 / PASS $0.08 | PASS $2.61 / FAIL $5.23 / FAIL $7.84 | PASS $2.61 / FAIL $5.23 / FAIL $7.84 |
| EURGBP | PASS $0.02 / PASS $0.04 / PASS $0.06 | PASS $1.88 / PASS $3.77 / FAIL $5.65 | PASS $1.88 / PASS $3.77 / FAIL $5.65 |
| GBPJPY | PASS $0.04 / PASS $0.08 / PASS $0.12 | PASS $4.06 / FAIL $8.13 / FAIL $12.19 | PASS $4.06 / FAIL $8.13 / FAIL $12.19 |
| EURJPY | PASS $0.03 / PASS $0.06 / PASS $0.09 | PASS $2.91 / FAIL $5.82 / FAIL $8.73 | PASS $2.91 / FAIL $5.82 / FAIL $8.73 |
| AUDJPY | PASS $0.03 / PASS $0.05 / PASS $0.08 | PASS $2.69 / FAIL $5.38 / FAIL $8.06 | PASS $2.69 / FAIL $5.38 / FAIL $8.06 |
| AUDCAD | PASS $0.02 / PASS $0.04 / PASS $0.06 | PASS $2.1 / PASS $4.2 / FAIL $6.3 | PASS $2.1 / PASS $4.2 / FAIL $6.3 |
| GBPCHF | PASS $0.04 / PASS $0.07 / PASS $0.11 | PASS $3.55 / FAIL $7.1 / FAIL $10.65 | PASS $3.55 / FAIL $7.1 / FAIL $10.65 |
| CHFJPY | PASS $0.03 / PASS $0.07 / PASS $0.1 | PASS $3.4 / FAIL $6.79 / FAIL $10.19 | PASS $3.4 / FAIL $6.79 / FAIL $10.19 |
| NZDJPY | PASS $0.02 / PASS $0.04 / PASS $0.06 | PASS $2.15 / PASS $4.3 / FAIL $6.45 | PASS $2.15 / PASS $4.3 / FAIL $6.45 |
| XAUUSD | PASS $0.45 / PASS $0.9 / PASS $1.35 | FAIL $44.89 / FAIL $89.77 / FAIL $134.66 | FAIL $44.89 / FAIL $89.77 / FAIL $134.66 |
| XAGUSD | PASS $0.32 / PASS $0.65 / PASS $0.97 | FAIL $32.31 / FAIL $64.63 / FAIL $96.94 | FAIL $6.46 / FAIL $12.93 / FAIL $19.39 |
| WTI | PASS $0.14 / PASS $0.28 / PASS $0.42 | FAIL $13.89 / FAIL $27.78 / FAIL $41.67 | FAIL $69.45 / FAIL $138.89 / FAIL $208.34 |
| BRENT | PASS $0.15 / PASS $0.29 / PASS $0.44 | FAIL $14.6 / FAIL $29.21 / FAIL $43.81 | FAIL $73.02 / FAIL $146.04 / FAIL $219.05 |
| NATGAS | n/a / n/a / n/a | FAIL $9.86 / FAIL $19.71 / FAIL $29.57 | FAIL $492.86 / FAIL $985.71 / FAIL $1478.57 |
| BTCUSD | PASS $0.11 / PASS $0.23 / PASS $0.34 | FAIL $11.34 / FAIL $22.69 / FAIL $34.03 | FAIL $11.34 / FAIL $22.69 / FAIL $34.03 |
