# Pre-registration: trade-management follow-up, `event_risk` and `time_stop`

**Status:** PRE-REGISTERED BEFORE EXECUTION.
**Date:** 2026-12-31 (GMT, Africa/Accra).
**Scope:** the two production trade-management rules that the canonical
evaluation (PR #61, `research/trade_management/reconciliation/RESULTS.md`)
left untested. `time_stop` ran with no `max_bars`/`stale_bars`, and
`event_risk` ran with no calendar attached to the `apexbt` hook, so both were
no-ops there. Nothing here enables trade management.
`trade_management_enabled` stays default `False`. Research only; no orders.

## 1. Baseline and harness

- Harness: the canonical one, `research/trade_management/reconciliation/canonical_eval.py`.
  It runs the Gate 3 `apexbt.BacktestEngine` with the production
  `ApexBtTradeManagementHook` (production rules plus `ModificationRiskGate`),
  WP-07 corrected costs (bid basis for HistData symbols, seven-day swap fix)
  and observed spreads where available, on gate3 prices.
- Books: the same 9 candidates, with the same development OOS windows and the
  same 4 contiguous folds: `T09_BTC_D1_CENT`, `T09_BTC_H4_CENT`,
  `T09_BTC_H1_CENT`, `P1_XAUUSD_T09_H4_CENT`, `P1_NZDJPY_SQZ_H4_STD`,
  `P2_BTCUSD_ROC_H4_CENT`, `P3_BTCUSD_VOLEXP_H4_CENT`,
  `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20`, and `P3_USDJPY_ORBASIA_M15_STD`
  (negative control).
- Baseline: `baseline_off`, meaning the strategy with its initial stop and its
  own exits only. The canonical baseline net expectancy per position (USD):
  VOLEXP +11.355, London ORB +3.237, BTC ROC +2.461, BTC D1 +2.253,
  BTC H1 +1.932, BTC H4 +0.787, NZDJPY +0.546, XAU +0.423, Asian ORB +0.286.
  The baseline is re-simulated here and must reproduce these values.
- Windows: development data < 2025-01-01 for decisions. 2025+ is a
  contaminated consistency check only.
- Cost stress: 1.0x, 1.5x and 2.0x spread and slippage.

## 2. Hypotheses

- **H-TS (time_stop):** positions that have not resolved after N bars tie up
  risk without edge. Closing them at the next bar open raises net expectancy
  and/or Sharpe versus the baseline.
- **H-ER (event_risk):** high-impact scheduled macro releases cause adverse
  jumps. Closing the position, or tightening its stop to cost-buffered
  break-even, before the release reduces losses more than it forfeits gains.

## 3. Timing (applies to both rules)

`apexbt` calls the hook at bar *t* with `ts_dt` equal to the **open** time of
bar *t*, and applies queued proposals at the open of bar *t+1*. The production
`EventRiskRule` queries the calendar at `ctx.now`. With bar-open `now`, a
30-minute pre-event window is essentially never seen before the release. The
follow-up therefore evaluates event windows at the **close** of bar *t*
(open of bar *t+1*, the moment the action executes). It does this with a
research-only wrapper around the production rules. Production code is not
modified. `time_stop` uses `bars_held` exactly as the production rule counts it.

## 4. Parameter grids (fixed in advance; no expansion after results)

### 4.1 `time_stop`: production `TimeStopRule(max_bars=N)`

Close the full position at the next bar open once `bars_held >= N`.

| Timeframe | N (bars) |
|---|---|
| D1 | 10, 20, 40 |
| H4 | 30, 60, 120 |
| H1 | 48, 96, 192 |
| M15 | 16, 32, 64 |

3 configurations per book, 27 book-configurations.

### 4.2 `event_risk`: production `EventRiskRule` with a historical calendar

At the close of bar *t*, the rule acts if a relevant high-impact event is
scheduled in `[close_t, close_t + W)`. The action executes at the open of bar
*t+1*, which is at or before the event when W is at least one bar.

| Parameter | Values |
|---|---|
| Window W | `1bar` = one bar of the book (M15 15 min, H1 1 h, H4 4 h, D1 24 h); `1bar+60m` = one bar + 60 min |
| Action | `exit`: `close_on_event=True`, close the full position. `be`: move the stop to cost-buffered break-even (entry +/- accrued cost, the production `BreakEvenRule` formula), with no activation gate. The `ModificationRiskGate` keeps it monotonic and on the protective side; if break-even is not a valid protective stop, nothing changes |

Relevant events are high-impact events for the currencies of the book:
USD for BTCUSD and XAUUSD; USD and JPY for USDJPY; NZD and JPY for NZDJPY.
Medium and low impact events and holidays are excluded. Post-event windows are
not used, because the action is meant to happen before the release.

4 configurations per book, 36 book-configurations.

## 5. Historical calendar for `event_risk`

The live ForexFactory weekly snapshot covers only the current week. The
historical source is the public Hugging Face dataset
`Ehsanrs2/Forex_Factory_Calendar` (`forex_factory_cache.csv`, MIT licence,
snapshot 2007-01-01 to 2025-04-07, scraped from ForexFactory). Its timestamps
carry explicit offsets.

Known defects of that file, found by inspection before this preregistration,
and the deterministic repairs:

1. Many rows are stored at local midnight (00:00), which is a date-only
   placeholder and not a release time. For these rows the clock time is taken
   from, in order: (a) a timed sibling release of the same report on the same
   date (for example Unemployment Rate with Non-Farm Employment Change, CPI
   m/m with Core CPI m/m, Retail Sales m/m with Core Retail Sales m/m, NZD
   Unemployment Rate with Employment Change q/q, RBNZ statements with Official
   Cash Rate); (b) the modal clock time of timed rows of the same
   (currency, event) in the same UTC-offset regime, if there are at least 3
   such rows and the mode covers at least 60%; (c) a documented standard
   release time (US 08:30 ET data, FOMC statement 14:00 ET from 2013-03-20 and
   the timed sibling otherwise, and so on, listed in the results). Rows that
   remain unresolved are dropped and counted.
2. From 2023 onward, rows stamped `+04:30` are one hour early. Iran abolished
   DST in 2022, yet the file still stamps summer rows `+04:30` while writing
   the `+03:30` wall clock. On fixed-time US releases these rows land exactly
   one hour early. Repair: add one hour to timed rows with offset `+04:30`
   dated 2023-01-01 or later.

Cross-check: ForexFactory dates for US Non-Farm Employment Change, CPI, PPI and
Retail Sales are compared with ALFRED (St. Louis Fed) release dates. Dates are
verified; ALFRED has no clock times.

Coverage ends 2025-04-07, so the 2025+ consistency check for `event_risk` is
only partial. If the repairs leave material gaps, `event_risk` is reported as
**partially tested**. No event is invented.

## 6. Metrics

Per book and configuration, on the development OOS window: positions, net
expectancy per position (USD and R), profit factor, Sharpe, max drawdown (%),
Sharpe at 1.5x and 2.0x costs, paired stationary-bootstrap 95% CI of the
Sharpe difference versus baseline (1,000 resamples), folds better than
baseline (of 4), applied TM actions, DSR, CSCV PBO (10 blocks) across the
baseline plus the 7 configurations of the book, and the 2025+ consistency
Sharpe.

## 7. Pass criteria (canonical adoption screen, unchanged)

A configuration is **ADOPTED** for a book only if all hold on development
walk-forward OOS:

1. Sharpe >= baseline Sharpe + 0.02
2. Net expectancy (USD per position) > baseline
3. 1.5x-cost Sharpe > baseline 1.5x-cost Sharpe and > 0
4. Max DD <= max(1.10 x baseline max DD, baseline max DD + 0.50 pp)
5. Paired bootstrap 95% CI of the Sharpe difference above zero
6. DSR >= 0.95 at the honest cumulative trial count (section 8)
7. Non-fragility: at least one neighbouring grid value of the same rule and
   action (for `event_risk`, the other window with the same action; for
   `time_stop`, an adjacent N) also has Sharpe > baseline Sharpe

A rule passes for a book if any of its configurations is adopted. Otherwise it
is rejected and the baseline is kept. Even if a rule passes, it is **not**
enabled in any live or demo configuration; it is only recommended.

## 8. Trial accounting

| Item | Count |
|---|---:|
| `time_stop` book-configurations | 27 |
| `event_risk` book-configurations | 36 |
| New trials in this follow-up | 63 |
| Canonical TM trials (both 162-run designs) | 324 |
| TM family after this follow-up | 387 |
| Prior cumulative APEX trials through scalping round 3 (`research/scalping/README.md`) | 43,063 |
| Canonical TM trials not included in that scalping chain (the chain starts from 42,000 and never adds the 324) | 324 |
| Cumulative before this follow-up | 43,387 |
| **Cumulative after this follow-up** | **43,450** |

DSR is reported at N=63 (this follow-up), N=387 (TM family) and N=43,450
(cumulative). The adoption decision uses N=43,450. Simulations: each
book-configuration plus the baseline is run at 1.0x, 1.5x and 2.0x on
development data and once on the full series, as in the canonical study.
SHA-256 of PREREGISTRATION.md: `e1b919a4406a9371c64eb116138900fdd132b8b0f59a08da8d4c683aa3e4da74`
