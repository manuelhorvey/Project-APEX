# Gate 3B — FX Majors instrument-specific discovery: report

Folder: `research/gate3b/fx-majors/`. Protocol: `../BRIEF.md`; pre-registration: `PLAN.md`.
Completed 2026-12-25 (GMT). Research only: no broker connection, no orders, no repo changes.

## Scope and what was verified

- 7 majors (EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD) × 2 profiles (Exness Standard, Exness Standard Cent, $500 each) × 4 timeframes (D1, H4 swing; H1, M15 intraday) × 11 strategy families (Gate 3: T01, T02, T09, R09, carry tilt; REOPENED: London/NY/Asian opening-range breakouts, volatility squeeze/NR7, MA crossover, ROC-with-trend-filter). M15 used the focused spec set in `code/runner_m15.py` (13 specs: T09, R09, ORBs, squeezes).
- Development 2009/2015/2019 → 2024-12-31 with walk-forward; locked holdout 2025-01-01 → 2026-11-13.
- The previous run had finished all development walk-forward runs **and** the one-shot holdout (39 holdout records, no duplicates, ≤ 2 per pair × profile × horizon) plus the DSR recompute, but stopped before charts and report. I did **not** re-run development or the holdout.
- Checks done now:
  - All 28 per-pair × TF dev result files parse and contain both profiles' `top_candidates_oos`, walk-forward and benchmark blocks.
  - `code/test_causality.py`: all 11 families pass the future-perturbation no-look-ahead check.
  - Nominations recomputed from the dev files with the documented rule (rank by dev-OOS 1.0x Sharpe, ≥10 trades preferred; second nomination only if a different family with positive OOS Sharpe): **0 mismatches** across all 28 cells.
  - Holdout contamination labels match the brief: T01/T09/R09/carry = partially contaminated; MA_CROSS, VOL_SQUEEZE, ORB_*, ROC_TREND = clean.
  - Ledger: 4,529 development/walk-forward/cost-stress trials + 39 holdout trials = **4,568 trials**.

## Headline

**No FX major earns ADMIT-CANDIDATE.** Two pairs reach WATCHLIST, five are NO TRADE.

| Pair | Pair verdict | Best cell | Why |
|---|---|---|---|
| EURUSD | **NO TRADE** | swing Standard H4 MA cross: OOS +0.31, holdout −0.25 | weak OOS, negative holdout, DSR 0 |
| GBPUSD | **WATCHLIST** | swing Cent D1 z-score reversion (R09 z2.5, 2.5R): OOS +0.38, holdout +0.40 (10 trades) | positive and cost-robust, but OOS < 0.40, DSR 0, walk-forward selection ≈ 0, only 10 holdout trades, partially contaminated |
| USDJPY | **WATCHLIST** | intraday M15 London ORB (07–08 UTC range, flat 17:00) [REOPENED]: Cent OOS +1.28, holdout +0.43; Standard OOS +1.27, holdout +0.20 | strongest result, clean holdout positive, but DSR 0.0004, OOS max DD 35–39%, holdout DD 24–26%, and it does not beat buy-and-hold |
| USDCHF | **NO TRADE** | swing Standard D1 R09: OOS +0.18 but 92.5% of signals blocked by min lot | weak/negative everywhere; intraday strongly negative |
| AUDUSD | **NO TRADE** | swing Cent D1 carry tilt: OOS +0.34, holdout −1.37 | holdout collapse |
| NZDUSD | **NO TRADE** | swing Cent D1 MA cross: OOS +0.29, holdout −1.22 | holdout collapse; intraday −0.67 to −0.79 OOS |
| USDCAD | **NO TRADE** | swing Cent D1 R09: OOS +0.20, holdout −1.39 | OOS below 0.20 threshold; holdout collapse |

**DSR (full ledger):** 4,568 trials; cross-trial variance of annualised Sharpe 0.734; expected maximum Sharpe under the null ≈ 3.14 annualised. Best observed dev-OOS Sharpe is +1.28 (USDJPY M15 London ORB), so the highest DSR in the study is **0.0004**; every other nominated config has DSR 0.0000. Nothing survives the multiple-testing correction.

## Top 3 findings

1. **USDJPY M15 session breakouts are the only FX-major result that is positive both out of sample and in a clean holdout, but they are not yet credible.** London ORB (07:00–08:00 UTC range, entries to 12:00, time exit 17:00 UTC): dev-OOS Sharpe +1.28 Cent / +1.27 Standard over 2021-12 → 2024-12, still +0.65 / +0.45 at 2.0x costs; the honest walk-forward selection (which picked this spec as modal in its folds) gives +1.15 / +1.26. Clean holdout: +0.43 Cent (+15.5%) / +0.20 Standard (+3.9%). Against that: DSR 0.0004; OOS max drawdown 38.8% / 35.3% and holdout drawdown 25.5% / 24.0% (above the 20% admit limit); rolling 20-day DD 11–13.5% OOS, far beyond the 2.5% daily halt, which never stops such grinds. Buy-and-hold USDJPY over the same OOS span had Sharpe ≈ 1.62, and the T03 benchmark ≈ 1.22, so part of the result is USDJPY's 2021–2024 uptrend. The second nomination, the Asian-range breakout (00–06 UTC range, entries 07–11 UTC), is weaker OOS (+0.48 Cent / +0.71 Standard) but held up better in the holdout (+0.58 / +0.79, holdout DD 16.9% / 12.4%); on Standard it skipped 119 of ~583 signals for min lot. Both stay WATCHLIST, suitable at most for shadow observation.
2. **Swing results that looked good in development mostly broke in 2025–2026.** AUDUSD, NZDUSD and USDCAD swing candidates with dev-OOS Sharpe +0.20 to +0.34 posted holdout Sharpe −1.2 to −1.7. USDJPY H4 carry-tilt Donchian had the best swing OOS (+0.69 Cent, +0.77 Standard, robust to 2x costs) but lost in the holdout (−0.22 / −0.57). The exceptions are mean-reversion: GBPUSD D1 z-score reversion (Cent) stayed positive in the holdout (+0.40) with low drawdown (3.9%), but on only 10 trades, and its walk-forward selection Sharpe is +0.01, i.e. choosing the strategy fold by fold earned nothing. USDJPY D1 z-score reversion (Cent) was +0.46 OOS but −0.10 in holdout and did not beat T03 (+0.49).
3. **Costs, account size and horizon dominate.** Intraday H1/M15 is negative on 6 of 7 majors (on M15, mean-reversion, Donchian and squeeze dev-screen Sharpe range from about −2.6 to −6.4 on Cent). Standard cannot trade D1 on majors at $500: 230 of 266 Standard D1 dev screens made zero trades (min lot exceeds the 1% risk budget), and Standard swing nominations routinely skip 40–320 signals for `MIN_LOT_EXCEEDS_BUDGET`. Cent is the only profile where swing majors are tradable at all. Rolling 5-day drawdowns of 2–6% and 20-day drawdowns of 3–14% occur while the 2.5% daily halt is in force, confirming Gate 3's finding that a rolling multi-day circuit breaker is needed.

## Method notes and caveats

- **Nomination pool is pre-filtered on the full development sample.** In `runner_dev.py`/`runner_m15.py`, the families that get dev-OOS cost-stress evaluation (`top_candidates_oos`, top 3 per timeframe) are chosen by full-development-period Sharpe, which includes the OOS span. Nomination then ranks those by dev-OOS Sharpe. This does not touch the holdout, but it makes the dev-OOS numbers of nominated fixed specs optimistic. The walk-forward selection OOS Sharpe (column "WF-selection OOS Sharpe") is the more honest development estimate. Across swing cells it is at most +0.18, except USDJPY Standard D1 (+0.48, but only 33 trades, and 168 of its signals were skipped for min lot). Only USDJPY M15 intraday is strongly positive (+1.15 / +1.26).
- **Cell verdict rule favours the better verdict among the (max 2) nominations.** For USDJPY swing Cent the higher-OOS nomination (H4 carry tilt, +0.69) is NO TRADE because of its holdout, so the cell reports the second nomination (D1 R09, WATCHLIST). Both are shown in the full nomination table.
- **Holdout cost stress:** the one-shot holdout was run at 1.0x costs only. I did not re-run it at 1.5x/2.0x, because the holdout is one-shot. Cost sensitivity at 1.0x/1.5x/2.0x is reported on the development OOS span.
- **`sharpe_per_bar` is stored as 0.0 in every ledger record** (the sliced-metrics path never filled it). The original holdout script's DSR used that field; `recompute_dsr_verdicts.py` recomputed DSR from annualised Sharpe, which is what is reported here.
- **Regime breakdown Sharpe values are not usable as stated.** `compute_regime_breakdown` reports per-quadrant annualised Sharpe with implausible magnitudes (e.g. +15 / −20 on M15) and signs that sometimes disagree with the quadrant's trade PnL, because bar returns are bucketed by the regime at each bar while trades span regimes. Regime notes below therefore use trade counts and net PnL per quadrant, which are consistent.
- Holdout for Gate 3 families is partially contaminated (seen once at Gate 3); REOPENED families are clean.
- Prices are HistData bid series with a retail spread floor, not Exness's own prices.

## Per-cell suitability table (reported candidate per pair × horizon × profile)

| Pair | Horizon | Profile | Cell verdict | Reported config | Dev-OOS Sharpe 1x / 1.5x / 2x | OOS return | OOS max DD | OOS roll 5d / 20d DD | OOS trades | WF-selection OOS Sharpe | DSR | Holdout Sharpe | Holdout return | Holdout max DD | Holdout trades | Holdout label |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD | swing | Cent | **NO TRADE** | D1 T01_lb120_fixed_2.5R | +0.22 / +0.22 / +0.21 | +11.7% | 14.4% | 2.6% / 3.1% | 105 | -0.19 | 0.0000 | -0.84 | -7.5% | 10.3% | 19 | partially contaminated |
| EURUSD | swing | Standard | **NO TRADE** | H4 MAC_10_30_atr_trail† | +0.31 / +0.10 / +0.08 | +18.2% | 15.4% | 3.1% / 5.7% | 339 | -0.35 | 0.0000 | -0.25 | -4.7% | 16.1% | 90 | clean |
| EURUSD | intraday | Cent | **NO TRADE** | H1 VSQ_bb_squeeze_fixed_2.5R† | -0.21 / -0.58 / -0.90 | -32.6% | 52.9% | 6.1% / 10.9% | 1005 | -0.46 | 0.0000 | -0.26 | -9.9% | 27.3% | 220 | clean |
| EURUSD | intraday | Standard | **NO TRADE** | H1 VSQ_bb_squeeze_fixed_2.5R† | -0.22 / -0.64 / -0.85 | -25.9% | 44.1% | 5.0% / 9.3% | 993 | -0.37 | 0.0000 | -0.22 | -6.7% | 23.6% | 219 | clean |
| GBPUSD | swing | Cent | **WATCHLIST** | D1 R09_z2.5_fixed_2.5R | +0.38 / +0.38 / +0.37 | +16.2% | 8.5% | 2.9% / 4.0% | 64 | +0.01 | 0.0000 | +0.40 | +2.9% | 3.9% | 10 | partially contaminated |
| GBPUSD | swing | Standard | **NO TRADE** | H4 MAC_20_50_atr_trail† | +0.19 / +0.17 / +0.19 | +7.5% | 9.7% | 2.2% / 4.2% | 89 | -0.28 | 0.0000 | -0.45 | -5.1% | 8.9% | 40 | clean |
| GBPUSD | intraday | Cent | **NO TRADE** | H1 ORBLON_6_7_time_stop† | -0.17 / -0.54 / -0.92 | -50.8% | 71.6% | 3.9% / 14.1% | 1996 | -0.49 | 0.0000 | +0.29 | +8.5% | 30.1% | 463 | clean |
| GBPUSD | intraday | Standard | **NO TRADE** | H1 ORBLON_6_7_time_stop† | -0.12 / -0.44 / -0.79 | -35.9% | 63.5% | 3.5% / 12.9% | 1962 | -0.32 | 0.0000 | +0.27 | +7.2% | 25.3% | 460 | clean |
| USDJPY | swing | Cent | **WATCHLIST** | D1 R09_z2.5_time_stop | +0.46 / +0.45 / +0.44 | +23.4% | 8.0% | 2.7% / 3.3% | 72 | -0.12 | 0.0000 | -0.10 | -1.1% | 5.1% | 15 | partially contaminated |
| USDJPY | swing | Standard | **NO TRADE** | H4 CARRY_n20_fixed_2.5R | +0.77 / +0.81 / +0.64 | +51.8% | 16.2% | 2.7% / 3.6% | 268 | -0.09 | 0.0000 | -0.57 | -8.0% | 15.3% | 63 | partially contaminated |
| USDJPY | intraday | Cent | **WATCHLIST** | M15 ORBLON_7_8_time_stop† | +1.28 / +0.93 / +0.65 | +158.3% | 38.8% | 5.3% / 13.5% | 724 | +1.15 | 0.0004 | +0.43 | +15.5% | 25.5% | 443 | clean |
| USDJPY | intraday | Standard | **WATCHLIST** | M15 ORBLON_7_8_time_stop† | +1.27 / +1.00 / +0.45 | +126.5% | 35.3% | 3.7% / 11.4% | 711 | +1.26 | 0.0004 | +0.20 | +3.9% | 24.0% | 434 | clean |
| USDCHF | swing | Cent | **NO TRADE** | H4 MAC_20_50_atr_trail† | +0.01 / -0.11 / -0.20 | -2.2% | 22.0% | 3.3% / 6.6% | 257 | -0.84 | 0.0000 | -0.38 | -7.1% | 16.0% | 65 | clean |
| USDCHF | swing | Standard | **NO TRADE** | D1 R09_z2.0_fixed_2.5R | +0.18 / -0.04 / -0.25 | +2.4% | 3.8% | 1.9% / 2.4% | 14 | +0.18 | 0.0000 | +0.00 | +0.0% | 0.0% | 0 | partially contaminated |
| USDCHF | intraday | Cent | **NO TRADE** | H1 T09_n55_channel_exit | -0.43 / -0.69 / -0.92 | -64.8% | 70.0% | 6.6% / 12.1% | 836 | -0.52 | 0.0000 | -0.53 | -25.7% | 43.3% | 193 | partially contaminated |
| USDCHF | intraday | Standard | **NO TRADE** | H1 T09_n55_channel_exit | -0.34 / -0.39 / -0.44 | -44.4% | 55.0% | 4.6% / 9.4% | 717 | -0.61 | 0.0000 | -0.67 | -23.5% | 34.2% | 189 | partially contaminated |
| AUDUSD | swing | Cent | **NO TRADE** | D1 CARRY_n20_fixed_2.5R | +0.34 / +0.33 / +0.33 | +13.6% | 9.9% | 1.9% / 2.9% | 59 | +0.13 | 0.0000 | -1.37 | -6.4% | 7.9% | 10 | partially contaminated |
| AUDUSD | swing | Standard | **NO TRADE** | H4 MAC_20_50_fixed_2.5R† | +0.24 / +0.05 / -0.06 | +10.6% | 13.9% | 3.0% / 4.9% | 235 | -0.24 | 0.0000 | -1.67 | -15.8% | 16.7% | 54 | clean |
| AUDUSD | intraday | Cent | **NO TRADE** | M15 ORBASIA_0_6_time_stop† | -0.63 / -1.05 / -1.56 | -25.6% | 35.9% | 3.9% / 8.8% | 594 | -1.34 | 0.0000 | -1.09 | -24.8% | 31.1% | 352 | clean |
| AUDUSD | intraday | Standard | **NO TRADE** | M15 ORBASIA_0_6_time_stop† | -0.28 / -0.68 / -1.10 | -10.2% | 21.4% | 2.9% / 7.4% | 521 | -1.25 | 0.0000 | -1.08 | -18.9% | 24.1% | 325 | clean |
| NZDUSD | swing | Cent | **NO TRADE** | D1 MAC_20_50_fixed_2.5R† | +0.29 / +0.20 / +0.19 | +11.3% | 9.7% | 1.6% / 3.0% | 61 | -0.16 | 0.0000 | -1.22 | -7.5% | 9.5% | 12 | clean |
| NZDUSD | swing | Standard | **NO TRADE** | H4 VSQ_nr7_breakout_fixed_2.5R† | -0.01 / -0.18 / -0.45 | -3.7% | 15.5% | 3.1% / 6.6% | 706 | +0.11 | 0.0000 | -1.59 | -24.1% | 28.8% | 169 | clean |
| NZDUSD | intraday | Cent | **NO TRADE** | H1 T09_n55_channel_exit | -0.79 / -1.09 / -1.41 | -79.8% | 82.3% | 6.5% / 13.1% | 839 | -1.12 | 0.0000 | -1.29 | -40.6% | 42.9% | 197 | partially contaminated |
| NZDUSD | intraday | Standard | **NO TRADE** | H1 MAC_20_50_atr_trail† | -0.67 / -0.97 / -1.59 | -48.1% | 49.3% | 4.4% / 9.8% | 914 | -1.72 | 0.0000 | -2.16 | -35.3% | 39.8% | 222 | clean |
| USDCAD | swing | Cent | **NO TRADE** | D1 R09_z2.5_fixed_2.5R | +0.20 / +0.11 / +0.10 | +7.1% | 10.6% | 2.2% / 3.1% | 46 | -0.21 | 0.0000 | -1.39 | -9.6% | 10.5% | 8 | partially contaminated |
| USDCAD | swing | Standard | **NO TRADE** | H4 T09_n55_atr_trail | +0.02 / -0.16 / -0.23 | -0.4% | 18.6% | 2.9% / 4.4% | 259 | -0.53 | 0.0000 | +0.73 | +9.6% | 9.1% | 61 | partially contaminated |
| USDCAD | intraday | Cent | **NO TRADE** | H1 T09_n55_channel_exit | -0.43 / -0.56 / -0.73 | -65.5% | 77.5% | 6.5% / 13.3% | 808 | -0.55 | 0.0000 | -0.29 | -16.4% | 39.1% | 199 | partially contaminated |
| USDCAD | intraday | Standard | **NO TRADE** | H1 T09_n55_channel_exit | -0.38 / -0.49 / -0.62 | -53.5% | 68.7% | 6.2% / 11.2% | 806 | -0.91 | 0.0000 | -0.14 | -8.1% | 31.4% | 195 | partially contaminated |


† = REOPENED family (clean holdout). Others are Gate 3 families (partially contaminated holdout).

## Per-pair suitability notes

Metrics are development OOS (walk-forward span) at 1.0x costs unless stated; holdout = 2025-01-01 → 2026-11-13, one shot, 1.0x costs.

### EURUSD — NO TRADE
- Swing Cent: D1 T01 TSMOM (120, 2.5R) OOS +0.22, +11.7%, DD 14.4%, rolling 5d/20d 2.6%/3.1%; holdout −0.84 (−7.5%). Second nomination H4 MA cross +0.22 OOS, −0.28 holdout.
- Swing Standard: H4 MA cross (10/30, ATR trail) [REOPENED] OOS +0.31 but +0.10 at 1.5x; 80 min-lot skips; holdout −0.25.
- Intraday: H1 BB-squeeze [REOPENED] OOS −0.21 Cent / −0.22 Standard, worse at higher costs; holdout −0.26 / −0.22, DD 24–27%.
- Disable: all EURUSD cells. Nothing positive in both OOS and holdout.

### GBPUSD — WATCHLIST (Cent swing only)
- **Watchlist:** Cent D1 z-score reversion R09 (window 20, z 2.5, fixed 2.5R target). OOS 2013-11 → 2024-12: Sharpe +0.38, +16.2%, max DD 8.5%, rolling 5d/20d 2.9%/4.0%, 64 trades, profit factor 1.35, no skips. Cost-robust: +0.38 at 1.5x, +0.37 at 2.0x. Beats T03 (+0.13), T01 (−0.06), buy-and-hold (−0.17). Holdout (partially contaminated): +0.40, +2.9%, DD 3.9%, 10 trades.
- Why not admit: OOS Sharpe 0.379 < 0.40; DSR 0; walk-forward selection Sharpe +0.01 (fold-by-fold choice earned nothing); parameter-sensitive (z 2.0 variants have dev Sharpe −0.08 / +0.04 vs +0.21 for z 2.5); only 10 holdout trades.
- Regime (trade PnL): profits come from RANGE quadrants (OOS +8.1 and +31.8 USD); TREND_LOW_VOL loses (−1.9 USD). Consistent with a reversion mechanism.
- Standard swing: H4 MA cross +0.19 OOS, holdout −0.45; 157 min-lot skips. NO TRADE.
- Intraday: H1 London ORB OOS −0.17 / −0.12 with DD 64–72%; holdout positive (+0.29 / +0.27) but DD 25–30% and OOS deeply negative. NO TRADE.
- Disable conditions for the watchlist item: rolling 20-day DD above ~5% (OOS max 4.0%), holdout-like trade count staying under ~5 per year, or live Sharpe negative after ~30 trades.

### USDJPY — WATCHLIST (intraday both profiles; Cent swing weak)
- **Watchlist, intraday Cent:** M15 London ORB 07–08 UTC, time exit 17:00 [REOPENED, clean holdout]. OOS 2021-12 → 2024-12: Sharpe +1.28, +158.3%, max DD 38.8%, rolling 5d/20d 5.3%/13.5%, 724 trades. Costs: +0.93 at 1.5x, +0.65 at 2.0x. Walk-forward selection +1.15. Holdout +0.43, +15.5%, DD 25.5%, 443 trades, rolling 20d 11.8%.
- **Watchlist, intraday Standard:** same spec. OOS +1.27, +126.5%, DD 35.3%; +1.00 at 1.5x, +0.45 at 2.0x; 13 min-lot skips. Holdout +0.20, +3.9%, DD 24.0%.
- Second nomination, Asian-range ORB M15 [REOPENED]: Cent OOS +0.48 (+0.24 at 1.5x, +0.04 at 2.0x), holdout +0.58, DD 16.9%; Standard OOS +0.71, holdout +0.79, DD 12.4%, but 119 min-lot skips OOS. Does not beat T03 (≈ +1.22).
- Why not admit: DSR 0.0004; OOS and holdout max DD above 20% for the London ORB; buy-and-hold Sharpe ≈ 1.62 over the OOS span; parameter/exit sensitivity (same range with 2.5R exit dev Sharpe +0.35, ATR trail −0.77, 06–07 range −0.35).
- Regime (trade PnL): London ORB earns in TREND_HIGH_VOL (+395 USD OOS) and RANGE_HIGH_VOL (+305 USD), loses in RANGE_LOW_VOL (−42 USD OOS, −117 USD holdout).
- Swing Cent: reported D1 R09 z2.5 time stop OOS +0.46 but does not beat T03 (+0.49), WF −0.12, holdout −0.10 → WATCHLIST at best, weak. H4 carry-tilt Donchian OOS +0.69, holdout −0.22 → NO TRADE.
- Swing Standard: H4 carry tilt OOS +0.77 (cost-robust), holdout −0.57; ROC +0.54 OOS fails 1.5x costs and holdout −1.06 → NO TRADE.
- Disable conditions: rolling 20-day DD above ~12–14%, realised spread above ~1.5x assumed, or the strategy underperforming flat over a 6-month shadow window.

### USDCHF — NO TRADE
- Swing Cent H4 MA cross OOS +0.01, holdout −0.38. Swing Standard D1 R09 OOS +0.18 on 14 trades, 172 min-lot skips (92.5%), holdout 0 trades.
- Intraday H1 Donchian channel exit OOS −0.43 / −0.34, holdout −0.53 / −0.67, DD 34–43%.

### AUDUSD — NO TRADE
- Swing Cent D1 carry tilt OOS +0.34, holdout −1.37 (10 trades). H4 T01 +0.27 OOS, holdout −1.70, DD 29.6%.
- Swing Standard H4 MA cross +0.24 OOS, +0.05 at 1.5x, holdout −1.67.
- Intraday M15 Asian ORB OOS −0.63 / −0.28, holdout −1.09 / −1.08.

### NZDUSD — NO TRADE
- Swing Cent D1 MA cross +0.29 OOS, holdout −1.22. Swing Standard H4 NR7 squeeze −0.01 OOS, holdout −1.59.
- Intraday H1 Donchian −0.79 Cent, H1 MA cross −0.67 Standard; holdout −1.29 / −2.16; DD 40–43%.

### USDCAD — NO TRADE
- Swing Cent D1 R09 +0.20 OOS, holdout −1.39. Second nomination D1 BB squeeze +0.18 OOS but holdout +1.31 on only 6 trades: too few trades and OOS below 0.20 to count.
- Swing Standard H4 Donchian +0.02 OOS, holdout +0.73 (61 trades) — positive holdout but no development edge, so NO TRADE.
- Intraday H1 Donchian −0.43 / −0.38 OOS, holdout −0.29 / −0.14.

## Charts

- `charts/cell_oos_vs_holdout.png`: reported candidate per cell, dev-OOS vs holdout Sharpe.
- `charts/nominated_oos_vs_holdout_scatter.png`: all 39 nominated configs, dev-OOS vs holdout Sharpe.
- `charts/cost_sensitivity.png`: dev-OOS Sharpe at 1.0x / 1.5x / 2.0x costs for the reported candidate per cell.

## Files

- `results/<PAIR>.json`: per-pair nominations, OOS metrics, cost stress, regimes, benchmarks, holdout, DSR, verdicts.
- `results/summary.json`: 28 cell rows. `results/tables.md`: the tables used in this report. `trials_ledger.jsonl`: 4,568 trials.
- `code/make_charts.py`, `code/make_tables.py`: post-processing only (no backtests).

## Appendix: all nominated configs


| Pair | Horizon | Profile | Nominated config | Verdict | Dev-OOS Sharpe 1x / 1.5x / 2x | OOS max DD | OOS roll 5d / 20d | OOS trades | OOS skips | Holdout Sharpe | Holdout return | Holdout DD | Holdout roll 5d / 20d | Holdout trades | Holdout skips | DSR |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD | swing | Cent | D1 T01_lb120_fixed_2.5R | NO TRADE | +0.22 / +0.22 / +0.21 | 14.4% | 2.6% / 3.1% | 105 | none | -0.84 | -7.5% | 10.3% | 2.1% / 2.7% | 19 | none | 0.0000 |
| EURUSD | swing | Cent | H4 MAC_10_30_atr_trail† | NO TRADE | +0.22 / +0.08 / -0.03 | 22.2% | 4.2% / 8.1% | 419 | none | -0.28 | -7.5% | 19.4% | 4.6% / 9.2% | 108 | none | 0.0000 |
| EURUSD | swing | Standard | H4 MAC_10_30_atr_trail† | NO TRADE | +0.31 / +0.10 / +0.08 | 15.4% | 3.1% / 5.7% | 339 | MIN_LOT_EXCEEDS_BUDGET=80 | -0.25 | -4.7% | 16.1% | 3.2% / 6.2% | 90 | MIN_LOT_EXCEEDS_BUDGET=18 | 0.0000 |
| EURUSD | intraday | Cent | H1 VSQ_bb_squeeze_fixed_2.5R† | NO TRADE | -0.21 / -0.58 / -0.90 | 52.9% | 6.1% / 10.9% | 1005 | none | -0.26 | -9.9% | 27.3% | 5.0% / 8.9% | 220 | none | 0.0000 |
| EURUSD | intraday | Standard | H1 VSQ_bb_squeeze_fixed_2.5R† | NO TRADE | -0.22 / -0.64 / -0.85 | 44.1% | 5.0% / 9.3% | 993 | MIN_LOT_EXCEEDS_BUDGET=12 | -0.22 | -6.7% | 23.6% | 4.2% / 7.5% | 219 | MIN_LOT_EXCEEDS_BUDGET=1 | 0.0000 |
| GBPUSD | swing | Cent | D1 R09_z2.5_fixed_2.5R | WATCHLIST | +0.38 / +0.38 / +0.37 | 8.5% | 2.9% / 4.0% | 64 | none | +0.40 | +2.9% | 3.9% | 2.1% / 3.0% | 10 | none | 0.0000 |
| GBPUSD | swing | Cent | H4 MAC_10_30_fixed_2.5R† | NO TRADE | +0.06 / -0.00 / -0.05 | 27.6% | 4.5% / 9.8% | 450 | DAILY_DD_HALT=1 | -0.23 | -5.6% | 16.9% | 4.1% / 6.6% | 108 | none | 0.0000 |
| GBPUSD | swing | Standard | H4 MAC_20_50_atr_trail† | NO TRADE | +0.19 / +0.17 / +0.19 | 9.7% | 2.2% / 4.2% | 89 | MIN_LOT_EXCEEDS_BUDGET=157 | -0.45 | -5.1% | 8.9% | 2.9% / 4.3% | 40 | MIN_LOT_EXCEEDS_BUDGET=43 | 0.0000 |
| GBPUSD | swing | Standard | H4 T09_n20_atr_trail | NO TRADE | +0.18 / +0.16 / +0.15 | 21.9% | 2.6% / 4.0% | 188 | MIN_LOT_EXCEEDS_BUDGET=321 | -1.59 | -18.5% | 20.5% | 2.5% / 4.8% | 58 | MIN_LOT_EXCEEDS_BUDGET=71 | 0.0000 |
| GBPUSD | intraday | Cent | H1 ORBLON_6_7_time_stop† | NO TRADE | -0.17 / -0.54 / -0.92 | 71.6% | 3.9% / 14.1% | 1996 | none | +0.29 | +8.5% | 30.1% | 3.8% / 13.1% | 463 | none | 0.0000 |
| GBPUSD | intraday | Standard | H1 ORBLON_6_7_time_stop† | NO TRADE | -0.12 / -0.44 / -0.79 | 63.5% | 3.5% / 12.9% | 1962 | MIN_LOT_EXCEEDS_BUDGET=34 | +0.27 | +7.2% | 25.3% | 3.5% / 10.5% | 460 | MIN_LOT_EXCEEDS_BUDGET=3 | 0.0000 |
| USDJPY | swing | Cent | H4 CARRY_n20_fixed_2.5R | NO TRADE | +0.69 / +0.71 / +0.62 | 24.0% | 3.0% / 5.8% | 311 | none | -0.22 | -5.1% | 14.9% | 3.5% / 5.8% | 82 | none | 0.0000 |
| USDJPY | swing | Cent | D1 R09_z2.5_time_stop | WATCHLIST | +0.46 / +0.45 / +0.44 | 8.0% | 2.7% / 3.3% | 72 | none | -0.10 | -1.1% | 5.1% | 4.1% / 4.5% | 15 | none | 0.0000 |
| USDJPY | swing | Standard | H4 CARRY_n20_fixed_2.5R | NO TRADE | +0.77 / +0.81 / +0.64 | 16.2% | 2.7% / 3.6% | 268 | MIN_LOT_EXCEEDS_BUDGET=43 | -0.57 | -8.0% | 15.3% | 3.3% / 5.0% | 63 | MIN_LOT_EXCEEDS_BUDGET=19 | 0.0000 |
| USDJPY | swing | Standard | H4 ROC_n10_fixed_2.5R† | NO TRADE | +0.54 / -0.07 / -0.06 | 22.9% | 3.3% / 6.5% | 547 | MIN_LOT_EXCEEDS_BUDGET=159 | -1.06 | -15.7% | 17.7% | 2.8% / 5.2% | 91 | MIN_LOT_EXCEEDS_BUDGET=76 | 0.0000 |
| USDJPY | intraday | Cent | M15 ORBLON_7_8_time_stop† | WATCHLIST | +1.28 / +0.93 / +0.65 | 38.8% | 5.3% / 13.5% | 724 | none | +0.43 | +15.5% | 25.5% | 3.8% / 11.8% | 443 | none | 0.0004 |
| USDJPY | intraday | Cent | M15 ORBASIA_0_6_time_stop† | WATCHLIST | +0.48 / +0.24 / +0.04 | 18.5% | 4.2% / 7.5% | 583 | none | +0.58 | +14.9% | 16.9% | 3.8% / 8.6% | 363 | none | 0.0000 |
| USDJPY | intraday | Standard | M15 ORBLON_7_8_time_stop† | WATCHLIST | +1.27 / +1.00 / +0.45 | 35.3% | 3.7% / 11.4% | 711 | MIN_LOT_EXCEEDS_BUDGET=13 | +0.20 | +3.9% | 24.0% | 3.5% / 11.1% | 434 | MIN_LOT_EXCEEDS_BUDGET=9 | 0.0004 |
| USDJPY | intraday | Standard | M15 ORBASIA_0_6_time_stop† | WATCHLIST | +0.71 / +0.60 / +0.50 | 12.5% | 3.7% / 5.8% | 464 | MIN_LOT_EXCEEDS_BUDGET=119 | +0.79 | +16.4% | 12.4% | 3.0% / 6.7% | 315 | MIN_LOT_EXCEEDS_BUDGET=48 | 0.0000 |
| USDCHF | swing | Cent | H4 MAC_20_50_atr_trail† | NO TRADE | +0.01 / -0.11 / -0.20 | 22.0% | 3.3% / 6.6% | 257 | none | -0.38 | -7.1% | 16.0% | 3.2% / 5.6% | 65 | none | 0.0000 |
| USDCHF | swing | Standard | D1 R09_z2.0_fixed_2.5R | NO TRADE | +0.18 / -0.04 / -0.25 | 3.8% | 1.9% / 2.4% | 14 | MIN_LOT_EXCEEDS_BUDGET=172 | +0.00 | +0.0% | 0.0% | 0.0% / 0.0% | 0 | MIN_LOT_EXCEEDS_BUDGET=33 | 0.0000 |
| USDCHF | swing | Standard | H4 CARRY_n20_atr_trail | NO TRADE | +0.10 / -0.05 / -0.14 | 11.6% | 1.8% / 2.9% | 186 | MIN_LOT_EXCEEDS_BUDGET=47 | -0.40 | -5.5% | 8.2% | 2.0% / 3.4% | 49 | MIN_LOT_EXCEEDS_BUDGET=10 | 0.0000 |
| USDCHF | intraday | Cent | H1 T09_n55_channel_exit | NO TRADE | -0.43 / -0.69 / -0.92 | 70.0% | 6.6% / 12.1% | 836 | DAILY_DD_HALT=10 | -0.53 | -25.7% | 43.3% | 5.7% / 11.5% | 193 | DAILY_DD_HALT=2 | 0.0000 |
| USDCHF | intraday | Standard | H1 T09_n55_channel_exit | NO TRADE | -0.34 / -0.39 / -0.44 | 55.0% | 4.6% / 9.4% | 717 | DAILY_DD_HALT=3, MIN_LOT_EXCEEDS_BUDGET=129 | -0.67 | -23.5% | 34.2% | 4.7% / 10.2% | 189 | MIN_LOT_EXCEEDS_BUDGET=5, DAILY_DD_HALT=1 | 0.0000 |
| AUDUSD | swing | Cent | D1 CARRY_n20_fixed_2.5R | NO TRADE | +0.34 / +0.33 / +0.33 | 9.9% | 1.9% / 2.9% | 59 | none | -1.37 | -6.4% | 7.9% | 1.4% / 2.3% | 10 | none | 0.0000 |
| AUDUSD | swing | Cent | H4 T01_lb120_fixed_2.5R | NO TRADE | +0.27 / +0.22 / +0.09 | 34.0% | 3.6% / 5.7% | 381 | none | -1.70 | -29.2% | 29.6% | 2.9% / 6.2% | 88 | none | 0.0000 |
| AUDUSD | swing | Standard | H4 MAC_20_50_fixed_2.5R† | NO TRADE | +0.24 / +0.05 / -0.06 | 13.9% | 3.0% / 4.9% | 235 | MIN_LOT_EXCEEDS_BUDGET=18 | -1.67 | -15.8% | 16.7% | 2.6% / 5.3% | 54 | MIN_LOT_EXCEEDS_BUDGET=8 | 0.0000 |
| AUDUSD | intraday | Cent | M15 ORBASIA_0_6_time_stop† | NO TRADE | -0.63 / -1.05 / -1.56 | 35.9% | 3.9% / 8.8% | 594 | none | -1.09 | -24.8% | 31.1% | 2.9% / 9.4% | 352 | none | 0.0000 |
| AUDUSD | intraday | Standard | M15 ORBASIA_0_6_time_stop† | NO TRADE | -0.28 / -0.68 / -1.10 | 21.4% | 2.9% / 7.4% | 521 | MIN_LOT_EXCEEDS_BUDGET=73 | -1.08 | -18.9% | 24.1% | 2.5% / 7.4% | 325 | MIN_LOT_EXCEEDS_BUDGET=27 | 0.0000 |
| NZDUSD | swing | Cent | D1 MAC_20_50_fixed_2.5R† | NO TRADE | +0.29 / +0.20 / +0.19 | 9.7% | 1.6% / 3.0% | 61 | none | -1.22 | -7.5% | 9.5% | 2.1% / 3.6% | 12 | none | 0.0000 |
| NZDUSD | swing | Cent | D1 VSQ_nr7_breakout_fixed_2.5R† | NO TRADE | +0.11 / +0.03 / +0.00 | 10.1% | 1.9% / 3.7% | 189 | none | -0.93 | -8.1% | 9.7% | 2.2% / 3.8% | 24 | none | 0.0000 |
| NZDUSD | swing | Standard | H4 VSQ_nr7_breakout_fixed_2.5R† | NO TRADE | -0.01 / -0.18 / -0.45 | 15.5% | 3.1% / 6.6% | 706 | MIN_LOT_EXCEEDS_BUDGET=91 | -1.59 | -24.1% | 28.8% | 2.9% / 6.2% | 169 | MIN_LOT_EXCEEDS_BUDGET=25 | 0.0000 |
| NZDUSD | intraday | Cent | H1 T09_n55_channel_exit | NO TRADE | -0.79 / -1.09 / -1.41 | 82.3% | 6.5% / 13.1% | 839 | DAILY_DD_HALT=9 | -1.29 | -40.6% | 42.9% | 5.2% / 10.3% | 197 | DAILY_DD_HALT=1 | 0.0000 |
| NZDUSD | intraday | Standard | H1 MAC_20_50_atr_trail† | NO TRADE | -0.67 / -0.97 / -1.59 | 49.3% | 4.4% / 9.8% | 914 | MIN_LOT_EXCEEDS_BUDGET=45, DAILY_DD_HALT=1 | -2.16 | -35.3% | 39.8% | 3.9% / 6.9% | 222 | MIN_LOT_EXCEEDS_BUDGET=2 | 0.0000 |
| USDCAD | swing | Cent | D1 R09_z2.5_fixed_2.5R | NO TRADE | +0.20 / +0.11 / +0.10 | 10.6% | 2.2% / 3.1% | 46 | none | -1.39 | -9.6% | 10.5% | 3.6% / 4.1% | 8 | none | 0.0000 |
| USDCAD | swing | Cent | D1 VSQ_bb_squeeze_fixed_2.5R† | NO TRADE | +0.18 / +0.17 / +0.16 | 9.8% | 2.0% / 2.9% | 51 | none | +1.31 | +7.7% | 2.7% | 1.7% / 2.7% | 6 | none | 0.0000 |
| USDCAD | swing | Standard | H4 T09_n55_atr_trail | NO TRADE | +0.02 / -0.16 / -0.23 | 18.6% | 2.9% / 4.4% | 259 | MIN_LOT_EXCEEDS_BUDGET=38 | +0.73 | +9.6% | 9.1% | 2.0% / 2.5% | 61 | MIN_LOT_EXCEEDS_BUDGET=3 | 0.0000 |
| USDCAD | intraday | Cent | H1 T09_n55_channel_exit | NO TRADE | -0.43 / -0.56 / -0.73 | 77.5% | 6.5% / 13.3% | 808 | DAILY_DD_HALT=15 | -0.29 | -16.4% | 39.1% | 5.3% / 9.6% | 199 | DAILY_DD_HALT=1 | 0.0000 |
| USDCAD | intraday | Standard | H1 T09_n55_channel_exit | NO TRADE | -0.38 / -0.49 / -0.62 | 68.7% | 6.2% / 11.2% | 806 | DAILY_DD_HALT=8, MIN_LOT_EXCEEDS_BUDGET=9 | -0.14 | -8.1% | 31.4% | 4.1% / 8.0% | 195 | MIN_LOT_EXCEEDS_BUDGET=4, DAILY_DD_HALT=1 | 0.0000 |
