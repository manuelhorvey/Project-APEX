# Dual-run 2025-to-present: parity findings and divergence classification

Research record, 2026-12-31. Harness: `research/dual_run`. Generated artefacts in this
directory: `DUAL_RUN_REPORT.md`, `dual_run_parity.json`, `dual_run_manifest.json`,
`dual_run_checksums.json`.

This record does not authorize a runtime cut-over (ADR-0006), demo or live order
placement, or promotion of `develop` to `main`. `src/apex` is unchanged by this change.

## Run

- Command: `PYTHONPATH=research uv run --no-sync python -m dual_run --data-dir /workspace/apex-research/exness-data/parquet --start-date 2025-01-01 --output-dir research/dual_run/results/exness-2025-to-present --max-workers 6` (needs the `parquet` extra for pyarrow).
- Code: branch `research/dual-run-2025-parity` after merging `origin/develop` at `bf4477d`; manifest `git_sha` `ec5af5e`.
- Window: 2025-01-01 00:00 UTC to 2026-12-25 15:00 UTC. Initial equity 500 USD per book. Nine pre-registered books.
- Engines: `apex.runtime` (shadow, simulated broker), `apexbt`, `apexlive` (unmodified reference engines).
- Run finished in 18 min 47 s wall time with 6 workers. A run on `00c4fea` before the develop merge produced identical per-book metrics; only the recorded SHA, generation time and checksums differ.

## Harness changes used for this run

These change only `research/dual_run`; `src/apex` is identical to `origin/develop`.

1. **Economic calendar off in replay.** The runtime calendar gate reads the live snapshot and treats historical timestamps as an active event (fail safe), so the first run produced 0 runtime trades. The reference engines use no economic calendar. The adapter now builds the replay pipeline with `CalendarRuntimeConfig(enabled=False)`, so both sides see no calendar.
2. **Strategy warmup seeding.** Stateful strategies (T09 Donchian ensemble) were evaluated from a zero state because the replay never fed the warmup bars, while `apexlive` warms state through `warmup_bar`. The replay now calls the strategy on the warmup bars without trading. This removed the BTC D1 start-of-window mismatches (14 before) and the BTC H4 mismatches (7 before).
3. **Ledger fast path inside the harness.** `research/dual_run/ledger_fastpath.py` patches ledger instances created by one replay so appends do not re-verify the whole chain each time. It falls back to full verification if the file size differs from this instance's last write, and every ledger chain is verified in full at the end of the replay.
4. **`--max-workers`.** Per-book replays run in a process pool.

## Per-book parity (runtime vs apexlive)

PnL is final equity minus 500 USD. Trade counts use each engine's own definition: runtime `closed_position_events`, reference `closed_trades_overlapping_eval_window`.

| Book | Bars | Signal alignment | Signal mismatches | Trades runtime / apexlive / apexbt | Final PnL runtime | Final PnL apexlive | Final PnL apexbt | Main divergence cause |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| T09_BTC_D1_CENT | 723 | 1.000000 | 0 | 16 / 31 / 31 | 61.95 | 12.96 | 16.20 | Fill timing (runtime bug) |
| T09_BTC_H4_CENT | 4342 | 1.000000 | 0 | 81 / 116 / 116 | 189.83 | 19.66 | 19.66 | Fill timing (runtime bug) |
| T09_BTC_H1_CENT | 17367 | 0.991766 | 143 | 91 / 121 / 121 | 186.27 | 27.67 | 26.77 | Fill timing (runtime bug) + DQ gap (missing BTC H1 bar) |
| P1_NZDJPY_SQZ_H4_STD | 3190 | 1.000000 | 0 | 42 / 48 / 48 | 203.75 | 17.55 | 32.76 | Fill timing (runtime bug) |
| P1_XAUUSD_T09_H4_CENT | 3171 | 0.965941 | 108 | 32 / 138 / 139 | 408.23 | 76.78 | 81.10 | DQ gaps (unlisted gold holiday closures), 101 of 108 mismatches; 7 mismatches not on DQ-blocked cycles; fill timing |
| P2_BTCUSD_ROC_H4_CENT | 4342 | 1.000000 | 0 | 120 / 128 / 128 | 676.95 | 65.63 | 62.92 | Fill timing (runtime bug) |
| P3_BTCUSD_VOLEXP_H4_CENT | 4342 | 1.000000 | 0 | 21 / 43 / 43 | 114.20 | 48.96 | 47.75 | Fill timing (runtime bug); position resize vs exit/re-entry |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | 49339 | 0.999858 | 7 | 433 / 371 / 371 | 4720.67 | 119.24 | 198.73 | Fill timing (runtime bug); 7 signal mismatches in 6-10 Jan 2025 near the 2025-01-03 M15 gap |
| P3_USDJPY_ORBASIA_M15_STD | 49339 | 0.999899 | 5 | 352 / 328 / 328 | 906.49 | 98.98 | 101.14 | Fill timing (runtime bug); 5 signal mismatches in 6-13 Jan 2025 near the 2025-01-03 M15 gap |

Aggregate: status `divergence`; mean signal alignment 0.995274 against both reference engines; 9 of 9 books diverged.

## Divergence classification

### 1. Fill timing: runtime bug (replay / simulated broker path)

On every book, runtime entry fills are stamped one bar earlier than the matching `apexlive` entry:

| Book | Runtime fill records | Matching an apexlive entry at the same bar | Matching an apexlive entry one bar later |
| --- | ---: | ---: | ---: |
| T09_BTC_D1_CENT | 57 | 0 | 43 |
| T09_BTC_H4_CENT | 209 | 3 | 137 |
| T09_BTC_H1_CENT | 187 | 3 | 112 |
| P1_NZDJPY_SQZ_H4_STD | 49 | 0 | 49 |
| P1_XAUUSD_T09_H4_CENT | 62 | 2 | 35 |
| P2_BTCUSD_ROC_H4_CENT | 233 | 35 | 126 |
| P3_BTCUSD_VOLEXP_H4_CENT | 59 | 0 | 40 |

Open-position counts agree better when the runtime series is compared with `apexlive` one bar later. For example BTC ROC H4: 4109/4342 bars agree on the same bar, 4318/4341 agree at +1; BTC D1: 688/723 same bar, 716/722 at +1; BTC H4: 4173/4342 same bar, 4317/4341 at +1.

Example, NZDJPY H4: runtime opens SHORT at the 2025-01-10 12:00 bar; `apexlive` opens SHORT at 2025-01-10 16:00. Example, BTC VOLEXP H4: runtime opens LONG at 2025-01-17 12:00; `apexlive` opens LONG at 2025-01-17 16:00.

Code path:

- The replay passes a causal window that includes the bar stamped `as_of` (`research/dual_run/runtime_adapter.py`, `_causal_window`, bars with timestamp `<= as_of`; bar timestamps are open times). The strategy therefore decides on the completed bar `t`.
- `ApexPipeline.step` gives the simulated broker only that latest bar: `self._broker.set_market_bars(sym, [bars[-1]])` (`src/apex/runtime/pipeline.py`, around lines 1094-1102).
- A market order fills at that bar's open: `RealisticExecutionSimulator._order_trigger_price` returns `bar.open` for `OrderType.MARKET` (`src/apex/simulation/simulator.py`, lines 357 and 362).
- `apexlive` instead queues the order and executes pending orders from the previous bar at the current bar open (`research/live/src/apexlive/engine.py` line 311: "Execute pending orders from previous bar at CURRENT bar open").

So the runtime replay fills a signal computed from bar `t` at the open of bar `t`, before that signal could exist. That is look-ahead relative to the backtest semantics (signal on bar `t`, fill at the open of bar `t+1`). It inflates runtime PnL on every book. Classification: runtime bug in the replay / simulated-broker fill timing. It blocks ADR-0006 gate 1. Not fixed in this change.

### 2. Does the fill timing affect the live demo runner?

No for order placement and fill price. Evidence from the code on `develop` (`bf4477d`, identical `src/apex`):

- The demo runner (`apex run-demo`, `run_demo_loop` in `src/apex/runtime/replay.py`) feeds `ApexPipeline.step` with bars from the MT5 feed. `MT5MarketDataFeed.fetch_bars` drops any bar whose close time is after the current clock (`src/apex/data/mt5_feed.py` line 317), so decisions use closed bars, as in the replay.
- With `broker_mode: demo` (the live demo config), an approved entry goes to `DemoExecutionCoordinator.submit_entry` (`src/apex/runtime/pipeline.py` line 1567; `src/apex/runtime/demo_execution.py` line 197), not to the simulated broker.
- `Mt5DemoBrokerAdapter._build_order_request` prices a MARKET order from the current broker quote, `bridge.symbol_info_tick(order.symbol)` (ask for long, bid for short) (`src/apex/execution/mt5_demo_adapter.py` lines 1070-1081). Entries are MARKET orders (`src/apex/portfolio/constructor.py` lines 383 and 625). The order is sent after the signal bar has closed, at the prevailing market price, which corresponds to the next bar, not the signal bar's open.
- Fills recorded for demo orders are read from the demo adapter, not the simulator (`active_adapter = self._demo_adapter ...`, `src/apex/runtime/pipeline.py` line 1584).

The simulator still receives `[bars[-1]]` in demo mode for marks, but demo entry orders are not filled by it. One related caveat: the simulated stop/target exit check `_update_open_positions` (`src/apex/runtime/pipeline.py` line 1135) runs on the latest closed bar in every mode. Whether it changes demo position state was not tested here; broker-side stops remain on the MT5 position.

### 3. DQ gaps: runtime behaviour / data issue

The runtime data-quality gate flags `DQ_GAP_OPEN_MARKET` when the causal window contains a gap that is not a recognised closure (`src/apex/data/quality.py` line 245) and blocks decisions for that book while the gap stays inside the window (window length = book warmup bars).

Open-market gaps found in the input data:

| Series | Gaps | Detail |
| --- | ---: | --- |
| XAUUSD H4 | 7 | 2024-11-29 16:00 to 2024-12-01 20:00; 2025-04-17 20:00 to 2025-04-20 20:00; 2025-07-04 16:00 to 2025-07-06 20:00; 2025-11-28 16:00 to 2025-11-30 20:00; 2026-04-02 20:00 to 2026-04-05 20:00; 2026-06-19 16:00 to 2026-06-21 20:00; 2026-07-03 16:00 to 2026-07-05 20:00. These are US Thanksgiving, Good Friday, July 4 and Juneteenth closures. |
| BTCUSD H1 | 1 | Missing bar 2025-08-23 10:00 (between 09:00 and 11:00). |
| USDJPY M15 | 1 | 2025-01-03 11:45 to 12:45, 3 missing bars. |

`src/apex/data/broker_holiday_calendar.json` (after PR #84) lists only the 2026 Thanksgiving gold early close, Christmas 2026 and New Year 2026 closures, so the earlier holiday closures above are treated as open-market gaps.

Attribution of signal mismatches:

- BTC H1: 419 cycles blocked with `DQ_GAP_OPEN_MARKET`; all 143 mismatches fall on blocked cycles. Runtime emits no signal (direction 0) where `apexlive` holds a direction. Mismatches start 2025-08-23 11:00.
- XAUUSD H4: 2206 cycles blocked with `DQ_GAP_OPEN_MARKET`; 101 of 108 mismatches fall on blocked cycles. The other 7 do not (2025-03-04, 2025-03-11 twice, 2025-10-05, 2026-10-29, 2026-11-25, 2026-11-26) and are not explained here.
- USDJPY M15 books: 7 and 5 mismatches, all between 2025-01-06 and 2025-01-13, shortly after the 2025-01-03 gap. Per-cycle DQ attribution was not completed for these two books.

Classification: runtime behaviour combined with an incomplete broker holiday calendar and missing source bars. Not a harness artefact. Not fixed in this change. It blocks ADR-0006 gate 1 for the affected books.

### 4. Harness artefacts, fixed in the harness

- Live calendar gate in historical replay (runtime 0 trades). Fixed by disabling the calendar in the replay adapter.
- Missing strategy warmup state (BTC D1 start, BTC H4). Fixed by warmup seeding.

### 5. Trade-count and position handling differences

Trade counts are not directly comparable: runtime counts closed-position events, the reference counts closed trades overlapping the window. On BTC VOLEXP H4, runtime position opens/closes are 21/21 while `apexlive` has 42/42: on 2025-01-19 20:00 runtime records a new LONG fill of 0.12 lots while staying in one position, where `apexlive` exits at 20:00 and re-enters at 2025-01-20 00:00. This contributes to trade-count deltas on top of fill timing.

## Conclusion

The 2025-to-present dual-run is committed and shows divergence on all 9 books. ADR-0006 gate 1 (parity, with differences explained and accepted by the owner) is not met. Two runtime issues need a decision and a fix outside this change: simulated fill timing (look-ahead) and DQ suppression after unlisted holiday closures or missing bars.
