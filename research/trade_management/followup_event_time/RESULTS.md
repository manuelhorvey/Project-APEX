# Trade-management follow-up: `event_risk` and `time_stop` results

Research record, 2026-12-31. Plan: `PREREGISTRATION.md` (merged in PR #86
before this results PR). Nothing here enables trade management.
`trade_management_enabled` stays default `False`. No orders were sent.

## Verdict

**Neither rule beats the plain initial-stop baseline on any of the 9 books
under the pre-registered adoption screen. 0 of 63 configurations are adopted.**
Trade management stays off.

- The baseline reproduced the canonical PR #61 values exactly on all 9 books
  (for example VOLEXP +11.355, London ORB +3.237, BTC D1 +2.253 USD per
  position).
- Every configuration fails criterion 6: the highest DSR at the cumulative
  count N=43,450 is below 0.95 (the cumulative DSR rounds to 0.000 for every
  configuration). Every configuration also fails criterion 5: no paired
  bootstrap 95% CI of the Sharpe difference lies above zero.
- Closest case: `time_stop` N=60 on `P1_XAUUSD_T09_H4_CENT`. Sharpe 0.389 to
  0.428, net expectancy +0.423 to +0.495 USD per position, max DD 19.79% to
  18.83%, 4/4 folds better, and the neighbour N=30 also beats the baseline
  Sharpe. It still fails: the paired CI is [-0.02, +0.10] and the cumulative
  DSR is 0.000. Not adopted.
- `time_stop` mostly lowers net expectancy per position. Closing a position
  frees the book to re-enter, so the number of positions rises while the
  profit per position falls. On VOLEXP H4, London ORB and Asian ORB the
  longest N never triggers, because those strategies already exit earlier
  (VOLEXP has its own 120-bar time stop; the ORB books are flat by 17:00).
- `event_risk` exit cuts positions short before high-impact releases and
  lowers expectancy on every book. On XAUUSD and both USDJPY ORB books it
  turns expectancy to about zero or negative. The break-even variant is
  milder but never improves expectancy over the baseline.
- Some variants raise Sharpe while lowering expectancy (BTC D1 event exits,
  BTC H1 break-even). The screen requires both, so they are rejected.

## Calendar coverage used for `event_risk`

Source: Hugging Face `Ehsanrs2/Forex_Factory_Calendar`, `forex_factory_cache.csv`
(MIT), SHA-256 `f4e92bca4168cfe6e4598d3d2a69ac933dfd6c7c94550e056498a418e3efaf5e`,
local dates 2007-01-01 to 2025-04-07. Built by `build_calendar.py` into
`calendar/historical_high_impact_calendar.csv` (SHA-256
`8baa19b33ffc4a75d3b381a0f5013651805b6f9d9f94e88df47313aec39f6488`) with the
repairs declared in the preregistration: date-only midnight rows get a time
from a timed sibling release, the modal clock of the same event, or a
documented standard release time; timed rows stamped `+04:30` from 2023 on
are shifted one hour later. Unresolved rows are dropped.

High-impact rows inside the development period:

| Currency | Window | High-impact rows | Unresolved (dropped) | Share unresolved |
|---|---|---:|---:|---:|
| USD | 2011-06-17 to 2024-12-31 | 4,258 | 63 | 1.5% |
| JPY | 2013-01-01 to 2024-12-31 | 387 | 67 | 17.3% |
| NZD | 2013-01-01 to 2024-12-31 | 784 | 5 | 0.6% |

The unresolved JPY rows are mostly date-only BOJ policy decisions (Monetary
Policy Statement, Overnight Call Rate, BOJ Policy Rate), whose release minute
is not fixed. The unresolved USD rows are mostly speeches and the Philly Fed
index.

Cross-check against ALFRED (St. Louis Fed) release dates: every ForexFactory
date for US Non-Farm Employment Change, CPI m/m, PPI m/m and Retail Sales m/m
from 2007 to 2025-04-07 is an ALFRED release date. The ALFRED dates missing
from ForexFactory are extra dates (for example annual revision or benchmark
releases), not missing monthly releases.

**`event_risk` is partially tested.** USD and NZD coverage is near complete.
JPY coverage misses about 17% of high-impact rows, which affects USDJPY and
NZDJPY. The source ends on 2025-04-07, so the 2025+ consistency window has no
events after that date. Decisions use development data only, so this affects
only the consistency check.

## Trial accounting

| Item | Count |
|---|---:|
| New trials (27 time_stop + 36 event_risk book-configurations) | 63 |
| Simulations (baseline + 7 configurations, 9 books, 4 runs each) | 288 |
| TM family after this follow-up (324 + 63) | 387 |
| Cumulative APEX trials before this follow-up (43,063 through scalping round 3 + 324 canonical TM) | 43,387 |
| **Cumulative APEX trials after this follow-up** | **43,450** |

## Output hashes (SHA-256)

See `results/output_hashes.json`.

## Summary: baseline vs best variant of each rule (by OOS Sharpe)

| Book | Baseline exp. USD / R | Baseline PF | Baseline Sharpe | Baseline DD % | Best time_stop | exp. USD / R | PF | Sharpe | DD % | Best event_risk | exp. USD / R | PF | Sharpe | DD % | PBO | Adopted |
|---|---|---:|---:|---:|---|---|---:|---:|---:|---|---|---:|---:|---:|---:|---|
| T09_BTC_D1_CENT | +2.253 / +1.519 | 2.75 | +0.930 | 4.71 | time_stop_n10 | +0.665 / +0.214 | 1.61 | +1.015 | 5.75 | event_risk_1bar+60m_exit | +0.274 / +0.081 | 1.48 | +1.076 | 3.50 | 0.575 | none |
| T09_BTC_H4_CENT | +0.787 / +0.321 | 1.82 | +1.027 | 5.22 | time_stop_n60 | +0.577 / +0.132 | 1.48 | +0.885 | 6.78 | event_risk_1bar+60m_be | +0.598 / +0.224 | 1.84 | +1.030 | 5.53 | 0.496 | none |
| T09_BTC_H1_CENT | +1.932 / +0.666 | 2.11 | +1.284 | 11.45 | time_stop_n96 | +1.213 / +0.219 | 1.53 | +1.161 | 13.32 | event_risk_1bar_be | +1.886 / +0.486 | 2.29 | +1.350 | 11.87 | 0.210 | none |
| P1_NZDJPY_SQZ_H4_STD | +0.546 / +0.136 | 1.23 | +0.383 | 10.87 | time_stop_n60 | +0.552 / +0.139 | 1.24 | +0.389 | 10.87 | event_risk_1bar+60m_exit | +0.461 / +0.103 | 1.25 | +0.393 | 6.88 | 0.960 | none |
| P1_XAUUSD_T09_H4_CENT | +0.423 / +0.086 | 1.15 | +0.389 | 19.79 | time_stop_n60 | +0.495 / +0.095 | 1.16 | +0.428 | 18.83 | event_risk_1bar+60m_be | +0.400 / +0.086 | 1.25 | +0.450 | 29.57 | 0.560 | none |
| P2_BTCUSD_ROC_H4_CENT | +2.461 / +0.298 | 1.76 | +1.239 | 13.12 | time_stop_n120 | +2.349 / +0.286 | 1.74 | +1.239 | 13.12 | event_risk_1bar+60m_exit | +1.003 / +0.146 | 1.51 | +1.261 | 11.34 | 0.810 | none |
| P3_BTCUSD_VOLEXP_H4_CENT | +11.355 / +1.337 | 2.77 | +1.639 | 13.05 | time_stop_n120 | +11.355 / +1.337 | 2.77 | +1.639 | 13.05 | event_risk_1bar_be | +6.342 / +0.796 | 2.67 | +1.525 | 12.74 | 0.270 | none |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | +3.237 / +0.246 | 1.61 | +1.520 | 18.44 | time_stop_n64 | +3.237 / +0.246 | 1.61 | +1.520 | 18.44 | event_risk_1bar_be | +2.734 / +0.205 | 1.57 | +1.425 | 16.04 | 0.429 | none |
| P3_USDJPY_ORBASIA_M15_STD | +0.286 / +0.069 | 1.11 | +0.510 | 13.93 | time_stop_n64 | +0.286 / +0.069 | 1.11 | +0.510 | 13.93 | event_risk_1bar_be | +0.281 / +0.064 | 1.12 | +0.511 | 15.90 | 0.722 | none |

## Criteria failed per configuration

| Book | Configuration | Failed criteria |
|---|---|---|
| T09_BTC_D1_CENT | time_stop_n10 | c2_expectancy_gt_base, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | time_stop_n20 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | time_stop_n40 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | event_risk_1bar_exit | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | event_risk_1bar_be | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | event_risk_1bar+60m_exit | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_D1_CENT | event_risk_1bar+60m_be | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | time_stop_n30 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | time_stop_n60 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | time_stop_n120 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H4_CENT | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | time_stop_n48 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | time_stop_n96 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | time_stop_n192 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | event_risk_1bar_be | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| T09_BTC_H1_CENT | event_risk_1bar+60m_be | c2_expectancy_gt_base, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | time_stop_n30 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | time_stop_n60 | c1_sharpe_ge_base_plus_002, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | time_stop_n120 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_NZDJPY_SQZ_H4_STD | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | time_stop_n30 | c2_expectancy_gt_base, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | time_stop_n60 | c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | time_stop_n120 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P1_XAUUSD_T09_H4_CENT | event_risk_1bar+60m_be | c2_expectancy_gt_base, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | time_stop_n30 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | time_stop_n60 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | time_stop_n120 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | event_risk_1bar+60m_exit | c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P2_BTCUSD_ROC_H4_CENT | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | time_stop_n30 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | time_stop_n60 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | time_stop_n120 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_BTCUSD_VOLEXP_H4_CENT | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | time_stop_n16 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | time_stop_n32 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | time_stop_n64 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | time_stop_n16 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | time_stop_n32 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | time_stop_n64 | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | event_risk_1bar_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | event_risk_1bar_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | event_risk_1bar+60m_exit | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c7_neighbour_beats_baseline, c6_dsr_cumulative_ge_095 |
| P3_USDJPY_ORBASIA_M15_STD | event_risk_1bar+60m_be | c1_sharpe_ge_base_plus_002, c2_expectancy_gt_base, c3_cost_1_5x, c4_dd_guardrail, c5_paired_ci_above_zero, c6_dsr_cumulative_ge_095 |

## Per-book detail

### T09_BTC_D1_CENT (BTCUSD D1, exness-standard-cent)

Development OOS window 2019-08-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.575.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 64 | +2.253 | +1.519 | 2.75 | +0.930 | 4.71 | +0.924 | +0.915 | baseline |  | 0.340 | 0.136 | 0.000 | +0.445 | 0 | BASELINE |
| time_stop_n10 | 203 | +0.665 | +0.214 | 1.61 | +1.015 | 5.75 | +1.002 | +0.919 | +0.085 [-0.461, +0.589] | 2/4 | 0.417 | 0.186 | 0.000 | +0.559 | 163 | REJECTED |
| time_stop_n20 | 133 | +0.693 | +0.284 | 1.51 | +0.710 | 5.34 | +0.711 | +0.694 | -0.220 [-0.771, +0.359] | 2/4 | 0.176 | 0.054 | 0.000 | +0.435 | 70 | REJECTED |
| time_stop_n40 | 87 | +1.467 | +0.640 | 2.05 | +0.919 | 4.30 | +0.888 | +0.883 | -0.010 [-0.352, +0.340] | 2/4 | 0.330 | 0.131 | 0.000 | +0.583 | 25 | REJECTED |
| event_risk_1bar_exit | 477 | +0.265 | +0.079 | 1.47 | +1.042 | 3.49 | +0.955 | +0.908 | +0.112 [-0.553, +0.786] | 2/4 | 0.442 | 0.201 | 0.000 | +0.478 | 548 | REJECTED |
| event_risk_1bar_be | 113 | +1.365 | +0.868 | 2.95 | +0.978 | 4.69 | +0.941 | +0.934 | +0.048 [-0.106, +0.206] | 3/4 | 0.382 | 0.162 | 0.000 | +0.495 | 103 | REJECTED |
| event_risk_1bar+60m_exit | 478 | +0.274 | +0.081 | 1.48 | +1.076 | 3.50 | +0.987 | +0.926 | +0.147 [-0.528, +0.809] | 2/4 | 0.475 | 0.225 | 0.000 | +0.465 | 549 | REJECTED |
| event_risk_1bar+60m_be | 113 | +1.365 | +0.868 | 2.95 | +0.978 | 4.69 | +0.941 | +0.934 | +0.048 [-0.106, +0.206] | 3/4 | 0.382 | 0.162 | 0.000 | +0.495 | 103 | REJECTED |

### T09_BTC_H4_CENT (BTCUSD H4, exness-standard-cent)

Development OOS window 2019-08-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.496.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 255 | +0.787 | +0.321 | 1.82 | +1.027 | 5.22 | +1.000 | +0.952 | baseline |  | 0.429 | 0.195 | 0.000 | +0.840 | 0 | BASELINE |
| time_stop_n30 | 495 | +0.189 | +0.074 | 1.14 | +0.438 | 7.24 | +0.346 | +0.263 | -0.589 [-1.030, -0.141] | 0/4 | 0.059 | 0.013 | 0.000 | +0.582 | 292 | REJECTED |
| time_stop_n60 | 344 | +0.577 | +0.132 | 1.48 | +0.885 | 6.78 | +0.828 | +0.769 | -0.142 [-0.519, +0.252] | 1/4 | 0.305 | 0.120 | 0.000 | +1.028 | 108 | REJECTED |
| time_stop_n120 | 281 | +0.554 | +0.251 | 1.53 | +0.828 | 7.70 | +0.759 | +0.712 | -0.199 [-0.432, +0.018] | 0/4 | 0.260 | 0.095 | 0.000 | +0.842 | 29 | REJECTED |
| event_risk_1bar_exit | 901 | +0.213 | +0.050 | 1.24 | +0.818 | 6.31 | +0.681 | +0.528 | -0.209 [-0.725, +0.389] | 1/4 | 0.246 | 0.084 | 0.000 | +0.879 | 881 | REJECTED |
| event_risk_1bar_be | 341 | +0.616 | +0.230 | 1.83 | +1.019 | 5.53 | +0.955 | +0.885 | -0.008 [-0.205, +0.234] | 1/4 | 0.422 | 0.192 | 0.000 | +0.849 | 235 | REJECTED |
| event_risk_1bar+60m_exit | 938 | +0.196 | +0.054 | 1.23 | +0.817 | 6.78 | +0.665 | +0.494 | -0.210 [-0.711, +0.386] | 2/4 | 0.245 | 0.084 | 0.000 | +0.898 | 932 | REJECTED |
| event_risk_1bar+60m_be | 357 | +0.598 | +0.224 | 1.84 | +1.030 | 5.53 | +0.947 | +0.887 | +0.003 [-0.202, +0.256] | 2/4 | 0.432 | 0.199 | 0.000 | +0.843 | 255 | REJECTED |

### T09_BTC_H1_CENT (BTCUSD H1, exness-standard-cent)

Development OOS window 2019-08-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.210.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 271 | +1.932 | +0.666 | 2.11 | +1.284 | 11.45 | +1.196 | +1.133 | baseline |  | 0.668 | 0.402 | 0.000 | +0.422 | 0 | BASELINE |
| time_stop_n48 | 815 | +0.512 | +0.097 | 1.27 | +0.970 | 14.03 | +0.784 | +0.644 | -0.314 [-0.787, +0.232] | 0/4 | 0.372 | 0.151 | 0.000 | +0.207 | 462 | REJECTED |
| time_stop_n96 | 546 | +1.213 | +0.219 | 1.53 | +1.161 | 13.32 | +1.003 | +0.896 | -0.123 [-0.681, +0.439] | 2/4 | 0.563 | 0.271 | 0.000 | -0.466 | 207 | REJECTED |
| time_stop_n192 | 384 | +0.741 | +0.313 | 1.35 | +0.819 | 13.29 | +0.734 | +0.629 | -0.465 [-0.802, -0.129] | 0/4 | 0.253 | 0.091 | 0.000 | +0.310 | 82 | REJECTED |
| event_risk_1bar_exit | 916 | +0.471 | +0.073 | 1.30 | +1.015 | 16.26 | +0.789 | +0.618 | -0.269 [-0.749, +0.310] | 0/4 | 0.415 | 0.180 | 0.000 | +0.512 | 695 | REJECTED |
| event_risk_1bar_be | 336 | +1.886 | +0.486 | 2.29 | +1.350 | 11.87 | +1.279 | +1.208 | +0.066 [-0.121, +0.274] | 3/4 | 0.728 | 0.463 | 0.000 | +0.409 | 157 | REJECTED |
| event_risk_1bar+60m_exit | 968 | +0.422 | +0.053 | 1.25 | +0.901 | 19.83 | +0.714 | +0.532 | -0.383 [-0.835, +0.168] | 0/4 | 0.313 | 0.120 | 0.000 | +0.393 | 725 | REJECTED |
| event_risk_1bar+60m_be | 346 | +1.780 | +0.459 | 2.27 | +1.331 | 11.94 | +1.275 | +1.200 | +0.048 [-0.152, +0.266] | 2/4 | 0.713 | 0.445 | 0.000 | +0.412 | 172 | REJECTED |

### P1_NZDJPY_SQZ_H4_STD (NZDJPY H4, exness-standard)

Development OOS window 2013-01-01 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.960.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 242 | +0.546 | +0.136 | 1.23 | +0.383 | 10.87 | +0.381 | +0.203 | baseline |  | 0.019 | 0.001 | 0.000 | +0.375 | 0 | BASELINE |
| time_stop_n30 | 245 | +0.429 | +0.116 | 1.19 | +0.314 | 14.00 | +0.381 | +0.141 | -0.069 [-0.225, +0.084] | 1/4 | 0.010 | 0.001 | 0.000 | +0.474 | 20 | REJECTED |
| time_stop_n60 | 243 | +0.552 | +0.139 | 1.24 | +0.389 | 10.87 | +0.441 | +0.227 | +0.006 [-0.047, +0.065] | 1/4 | 0.020 | 0.001 | 0.000 | +0.335 | 1 | REJECTED |
| time_stop_n120 | 242 | +0.546 | +0.136 | 1.23 | +0.383 | 10.87 | +0.381 | +0.203 | +0.000 [+0.000, +0.000] | 0/4 | 0.019 | 0.001 | 0.000 | +0.375 | 0 | REJECTED |
| event_risk_1bar_exit | 250 | +0.417 | +0.098 | 1.22 | +0.361 | 6.77 | +0.260 | +0.060 | -0.021 [-0.313, +0.292] | 2/4 | 0.015 | 0.001 | 0.000 | +0.423 | 88 | REJECTED |
| event_risk_1bar_be | 247 | +0.467 | +0.115 | 1.23 | +0.364 | 8.42 | +0.268 | +0.148 | -0.019 [-0.261, +0.188] | 2/4 | 0.015 | 0.001 | 0.000 | +0.261 | 69 | REJECTED |
| event_risk_1bar+60m_exit | 249 | +0.461 | +0.103 | 1.25 | +0.393 | 6.88 | +0.255 | +0.065 | +0.010 [-0.284, +0.324] | 2/4 | 0.020 | 0.001 | 0.000 | +0.378 | 89 | REJECTED |
| event_risk_1bar+60m_be | 248 | +0.460 | +0.114 | 1.23 | +0.361 | 8.51 | +0.274 | +0.155 | -0.022 [-0.262, +0.183] | 2/4 | 0.015 | 0.001 | 0.000 | +0.261 | 70 | REJECTED |

### P1_XAUUSD_T09_H4_CENT (XAUUSD H4, exness-standard-cent)

Development OOS window 2011-06-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.560.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 876 | +0.423 | +0.086 | 1.15 | +0.389 | 19.79 | +0.318 | +0.262 | baseline |  | 0.015 | 0.001 | 0.000 | +0.618 | 0 | BASELINE |
| time_stop_n30 | 879 | +0.386 | +0.082 | 1.15 | +0.419 | 24.30 | +0.341 | +0.273 | +0.031 [-0.160, +0.239] | 3/4 | 0.019 | 0.001 | 0.000 | +0.649 | 198 | REJECTED |
| time_stop_n60 | 876 | +0.495 | +0.095 | 1.16 | +0.428 | 18.83 | +0.358 | +0.300 | +0.039 [-0.017, +0.104] | 4/4 | 0.021 | 0.001 | 0.000 | +0.441 | 23 | REJECTED |
| time_stop_n120 | 876 | +0.423 | +0.086 | 1.15 | +0.389 | 19.79 | +0.318 | +0.262 | +0.000 [+0.000, +0.000] | 0/4 | 0.015 | 0.001 | 0.000 | +0.618 | 0 | REJECTED |
| event_risk_1bar_exit | 883 | -0.008 | +0.002 | 0.99 | +0.011 | 32.41 | -0.114 | -0.215 | -0.377 [-0.826, +0.092] | 1/4 | 0.000 | 0.000 | 0.000 | +0.702 | 782 | REJECTED |
| event_risk_1bar_be | 880 | +0.347 | +0.077 | 1.21 | +0.396 | 30.21 | +0.314 | +0.246 | +0.007 [-0.246, +0.231] | 2/4 | 0.015 | 0.001 | 0.000 | +0.671 | 595 | REJECTED |
| event_risk_1bar+60m_exit | 884 | -0.008 | +0.001 | 0.99 | +0.010 | 32.00 | -0.122 | -0.234 | -0.379 [-0.820, +0.093] | 1/4 | 0.000 | 0.000 | 0.000 | +0.659 | 795 | REJECTED |
| event_risk_1bar+60m_be | 880 | +0.400 | +0.086 | 1.25 | +0.450 | 29.57 | +0.369 | +0.294 | +0.061 [-0.192, +0.276] | 3/4 | 0.026 | 0.002 | 0.000 | +0.651 | 613 | REJECTED |

### P2_BTCUSD_ROC_H4_CENT (BTCUSD H4, exness-standard-cent)

Development OOS window 2019-08-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.810.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 319 | +2.461 | +0.298 | 1.76 | +1.239 | 13.12 | +1.140 | +1.053 | baseline |  | 0.637 | 0.351 | 0.000 | +0.874 | 0 | BASELINE |
| time_stop_n30 | 376 | +1.222 | +0.176 | 1.46 | +1.015 | 12.45 | +0.893 | +0.775 | -0.224 [-0.494, +0.012] | 1/4 | 0.412 | 0.172 | 0.000 | +1.037 | 70 | REJECTED |
| time_stop_n60 | 334 | +1.860 | +0.247 | 1.65 | +1.163 | 11.20 | +1.056 | +0.954 | -0.076 [-0.316, +0.116] | 3/4 | 0.563 | 0.279 | 0.000 | +0.866 | 15 | REJECTED |
| time_stop_n120 | 321 | +2.349 | +0.286 | 1.74 | +1.239 | 13.12 | +1.136 | +1.048 | +0.000 [-0.132, +0.145] | 2/4 | 0.638 | 0.351 | 0.000 | +0.872 | 2 | REJECTED |
| event_risk_1bar_exit | 513 | +0.943 | +0.140 | 1.48 | +1.175 | 11.89 | +1.019 | +0.874 | -0.064 [-0.322, +0.216] | 3/4 | 0.573 | 0.295 | 0.000 | +0.911 | 268 | REJECTED |
| event_risk_1bar_be | 346 | +2.053 | +0.262 | 1.77 | +1.221 | 12.96 | +1.117 | +0.993 | -0.018 [-0.125, +0.089] | 2/4 | 0.621 | 0.334 | 0.000 | +0.837 | 117 | REJECTED |
| event_risk_1bar+60m_exit | 533 | +1.003 | +0.146 | 1.51 | +1.261 | 11.34 | +1.100 | +0.946 | +0.022 [-0.249, +0.301] | 2/4 | 0.657 | 0.374 | 0.000 | +0.910 | 289 | REJECTED |
| event_risk_1bar+60m_be | 355 | +1.965 | +0.255 | 1.78 | +1.215 | 13.63 | +1.114 | +1.004 | -0.024 [-0.138, +0.091] | 2/4 | 0.614 | 0.328 | 0.000 | +0.833 | 130 | REJECTED |

### P3_BTCUSD_VOLEXP_H4_CENT (BTCUSD H4, exness-standard-cent)

Development OOS window 2019-08-17 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.270.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 78 | +11.355 | +1.337 | 2.77 | +1.639 | 13.05 | +1.621 | +1.583 | baseline |  | 0.919 | 0.744 | 0.000 | +0.477 | 0 | BASELINE |
| time_stop_n30 | 229 | +2.646 | +0.363 | 1.63 | +1.393 | 16.54 | +1.342 | +1.252 | -0.245 [-0.523, +0.057] | 0/4 | 0.769 | 0.506 | 0.000 | +0.398 | 131 | REJECTED |
| time_stop_n60 | 150 | +4.549 | +0.619 | 1.84 | +1.441 | 16.65 | +1.375 | +1.292 | -0.198 [-0.438, +0.041] | 0/4 | 0.819 | 0.557 | 0.000 | +0.482 | 51 | REJECTED |
| time_stop_n120 | 78 | +11.355 | +1.337 | 2.77 | +1.639 | 13.05 | +1.621 | +1.583 | +0.000 [+0.000, +0.000] | 0/4 | 0.919 | 0.744 | 0.000 | +0.477 | 0 | REJECTED |
| event_risk_1bar_exit | 391 | +1.248 | +0.197 | 1.57 | +1.425 | 13.34 | +1.326 | +1.165 | -0.213 [-0.525, +0.171] | 1/4 | 0.795 | 0.539 | 0.000 | +0.465 | 386 | REJECTED |
| event_risk_1bar_be | 128 | +6.342 | +0.796 | 2.67 | +1.525 | 12.74 | +1.510 | +1.429 | -0.114 [-0.240, +0.011] | 2/4 | 0.872 | 0.644 | 0.000 | +0.354 | 113 | REJECTED |
| event_risk_1bar+60m_exit | 416 | +1.157 | +0.188 | 1.51 | +1.427 | 12.89 | +1.319 | +1.169 | -0.212 [-0.553, +0.140] | 1/4 | 0.798 | 0.540 | 0.000 | +0.509 | 403 | REJECTED |
| event_risk_1bar+60m_be | 133 | +5.940 | +0.754 | 2.56 | +1.495 | 13.65 | +1.479 | +1.409 | -0.144 [-0.270, -0.016] | 2/4 | 0.853 | 0.613 | 0.000 | +0.353 | 116 | REJECTED |

### P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 (USDJPY M15, exness-standard-cent)

Development OOS window 2021-12-10 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.429.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 557 | +3.237 | +0.246 | 1.61 | +1.520 | 18.44 | +1.485 | +1.297 | baseline |  | 0.920 | 0.804 | 0.000 | +0.784 | 0 | BASELINE |
| time_stop_n16 | 651 | +0.915 | +0.126 | 1.31 | +1.178 | 15.69 | +0.909 | +0.640 | -0.342 [-1.042, +0.360] | 2/4 | 0.718 | 0.522 | 0.000 | +0.281 | 625 | REJECTED |
| time_stop_n32 | 555 | +2.541 | +0.231 | 1.58 | +1.449 | 18.34 | +1.422 | +1.233 | -0.071 [-0.161, +0.009] | 0/4 | 0.891 | 0.753 | 0.000 | +0.784 | 247 | REJECTED |
| time_stop_n64 | 557 | +3.237 | +0.246 | 1.61 | +1.520 | 18.44 | +1.485 | +1.297 | +0.000 [+0.000, +0.000] | 0/4 | 0.920 | 0.804 | 0.000 | +0.784 | 0 | REJECTED |
| event_risk_1bar_exit | 627 | +0.594 | +0.074 | 1.18 | +0.772 | 19.56 | +0.421 | +0.045 | -0.748 [-1.509, +0.106] | 1/4 | 0.384 | 0.218 | 0.000 | +0.840 | 329 | REJECTED |
| event_risk_1bar_be | 574 | +2.734 | +0.205 | 1.57 | +1.425 | 16.04 | +1.228 | +0.997 | -0.095 [-0.599, +0.316] | 3/4 | 0.881 | 0.736 | 0.000 | +0.701 | 222 | REJECTED |
| event_risk_1bar+60m_exit | 639 | +0.430 | +0.058 | 1.15 | +0.647 | 20.81 | +0.426 | -0.021 | -0.873 [-1.725, +0.006] | 1/4 | 0.292 | 0.152 | 0.000 | +0.745 | 394 | REJECTED |
| event_risk_1bar+60m_be | 597 | +1.750 | +0.166 | 1.49 | +1.268 | 15.83 | +1.085 | +0.834 | -0.251 [-0.847, +0.274] | 0/4 | 0.791 | 0.605 | 0.000 | +0.629 | 298 | REJECTED |

### P3_USDJPY_ORBASIA_M15_STD (USDJPY M15, exness-standard)

Development OOS window 2021-12-10 to 2024-12-31, 4 folds. CSCV PBO across baseline + 7 configurations: 0.722.

| Variant | Positions | Net exp. USD/pos | Net exp. R/pos | PF | Sharpe | Max DD % | Sharpe 1.5x | Sharpe 2.0x | dSharpe vs baseline [95% CI] | Folds better | DSR N=63 | DSR N=387 | DSR N=43,450 | 2025+ Sharpe | TM actions applied | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|
| baseline_off | 539 | +0.286 | +0.069 | 1.11 | +0.510 | 13.93 | +0.501 | +0.496 | baseline |  | 0.205 | 0.096 | 0.000 | +0.611 | 0 | BASELINE |
| time_stop_n16 | 473 | +0.096 | +0.022 | 1.08 | +0.368 | 14.59 | +0.198 | +0.142 | -0.142 [-0.941, +0.638] | 1/4 | 0.139 | 0.060 | 0.000 | -0.220 | 709 | REJECTED |
| time_stop_n32 | 512 | +0.182 | +0.046 | 1.08 | +0.393 | 12.52 | +0.203 | +0.116 | -0.117 [-0.509, +0.237] | 1/4 | 0.147 | 0.063 | 0.000 | +0.737 | 445 | REJECTED |
| time_stop_n64 | 539 | +0.286 | +0.069 | 1.11 | +0.510 | 13.93 | +0.501 | +0.496 | +0.000 [+0.000, +0.000] | 0/4 | 0.205 | 0.096 | 0.000 | +0.611 | 0 | REJECTED |
| event_risk_1bar_exit | 509 | -0.017 | +0.000 | 0.99 | -0.002 | 20.24 | -0.058 | -0.222 | -0.512 [-1.296, +0.141] | 1/4 | 0.037 | 0.012 | 0.000 | +1.013 | 324 | REJECTED |
| event_risk_1bar_be | 539 | +0.281 | +0.064 | 1.12 | +0.511 | 15.90 | +0.587 | +0.523 | +0.001 [-0.256, +0.241] | 2/4 | 0.204 | 0.095 | 0.000 | +0.630 | 198 | REJECTED |
| event_risk_1bar+60m_exit | 518 | -0.072 | +0.003 | 0.96 | -0.155 | 21.35 | -0.159 | -0.103 | -0.666 [-1.582, +0.085] | 1/4 | 0.019 | 0.006 | 0.000 | +0.999 | 368 | REJECTED |
| event_risk_1bar+60m_be | 532 | +0.112 | +0.042 | 1.06 | +0.275 | 22.09 | +0.119 | +0.339 | -0.235 [-0.881, +0.310] | 1/4 | 0.102 | 0.041 | 0.000 | +0.880 | 264 | REJECTED |

