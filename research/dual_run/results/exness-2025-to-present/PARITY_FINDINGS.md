# Dual-run 2025-to-present: parity findings and divergence classification

Research record, updated 2026-12-31 after PR #92 (`8230d26`), PR #93 (`1c4cc99`), and PR #95 (`23996d0`).
Harness: `research/dual_run`. Generated artefacts in this directory: `DUAL_RUN_REPORT.md`,
`dual_run_parity.json`, `dual_run_manifest.json`, `dual_run_checksums.json`.

This record does not authorize a runtime cut-over (ADR-0006), live real-money trading,
or promotion of `develop` to `main`.

## Run

- Command: `PYTHONPATH=research uv run --no-sync python -m dual_run --data-dir /workspace/apex-research/exness-data/parquet --start-date 2025-01-01 --output-dir research/dual_run/results/exness-2025-to-present --max-workers 6`
- Code: `develop` at `23996d0416390c0a9407141346ce71be371f7048` (includes PR #92 demo stop-check guard, PR #93 next-bar-open simulated fill deferral, PR #95 2024–2026 metals holiday closures).
- Window: 2025-01-01 00:00 UTC to 2026-12-25 15:00 UTC. Initial equity 500 USD per book. Nine pre-registered books.
- Engines: `apex.runtime` (shadow, simulated broker), `apexbt`, `apexlive` (unmodified reference engines).
- Wall time: 21 min 36 s with 6 workers.
- Verification rerun: the same command was run again from this branch after merging origin/develop at f65d31c (output outside the repository, finished 2026-12-31 16:10 UTC). Every per-book metric in dual_run_parity.json and the aggregate were identical to the committed rerun; only the recorded SHA, generation time and checksums differ. PR #97 changed research/live/src/apexlive/runner.py only; engine.py, research/dual_run and src/apex are unchanged since 23996d0.

## Fixes applied since the PR #91 baseline (`ec5af5e`)

1. **Live demo safety check (PR #92, `8230d26`):** Confirmed `ApexPipeline._update_open_positions` ran in `broker_mode == "demo"` and could delete an open demo position from `_oms._positions` if a closed bar touched stop/target while MT5 still held the position, causing a CRITICAL reconciliation halt. Guarded `_update_open_positions` so it is a strict no-op in `demo` mode. Deployed to the live demo runner.
2. **Next-bar-open simulated fill timing (PR #93, `1c4cc99`):** `LocalSimulatedBrokerAdapter` now supports `defer_fills=True` (enabled by default in `ApexPipeline`). Orders decided on closed bar `t` remain `SUBMITTED` until bar `t+1` arrives and fill at `bar_{t+1}.open` before intrabar stop/target exit checks, eliminating same-bar look-ahead. Demo mode (`DemoExecutionCoordinator` / `Mt5DemoBrokerAdapter`) is unaffected.
3. **2024–2026 metals holiday calendar (PR #95, `23996d0`):** Added the 8 observed 2024–2026 US/CME metals exchange closures (Good Friday 2024/2025/2026, US Thanksgiving Friday early closes 2024/2025, US Independence Day early closes 2025/2026, US Juneteenth early close 2026) to `src/apex/data/broker_holiday_calendar.json`. Genuine missing open-market bars (`BTCUSD H1 2025-08-23 10:00 UTC`; `USDJPY M15 2025-01-03 11:45–12:45 UTC`) intentionally remain fail-closed (`DQ_GAP_OPEN_MARKET`). Deployed to the live demo runner.

## Per-book parity: after fixes (`23996d0`) vs before (`ec5af5e`, PR #91)

PnL is final equity minus 500 USD. Trade counts use each engine's own definition: runtime `closed_position_events`, reference `closed_trades_overlapping_eval_window`.

| Book | Bars | Signal align (before -> after) | Signal mismatches (before -> after) | Pos-mismatch bars (after) | Trades rt / live / bt (after) | Final PnL rt before -> after | Final PnL live / bt | Max \|dEq\| vs live | Remaining divergence cause |
| --- | ---: | --- | --- | ---: | --- | --- | --- | ---: | --- |
| T09_BTC_D1_CENT | 723 | 1.000000 -> 1.000000 | 0 -> 0 | 0 | 20 / 31 / 31 | 61.95 -> -1.06 | 12.96 / 16.20 | 17.78 | Matched entries; cost/spread and swap differences; runtime equity not marked to market |
| T09_BTC_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 0 | 96 / 116 / 116 | 189.83 -> 30.49 | 19.66 / 19.66 | 20.66 | Matched entries; cost/spread and swap differences; runtime equity not marked to market |
| T09_BTC_H1_CENT | 17367 | 0.991766 -> 0.991766 | 143 -> 143 | 123 | 111 / 121 / 121 | 186.27 -> 46.17 | 27.67 / 26.77 | 80.86 | All 143 mismatches on DQ-blocked cycles after missing BTC H1 bar; stop-anchor exit differences on 3 bars |
| P1_NZDJPY_SQZ_H4_STD | 3190 | 1.000000 -> 1.000000 | 0 -> 0 | 40 | 44 / 48 / 48 | 203.75 -> 65.78 | 17.55 / 32.76 | 49.40 | Stop-anchor exit differences (4 runs, 40 bars); cost/swap; runtime equity not marked to market |
| P1_XAUUSD_T09_H4_CENT | 3171 | 0.965941 -> 0.990539 | 108 -> 30 | 347 | 118 / 138 / 139 | 408.23 -> 94.51 | 76.78 / 81.10 | 48.14 | Fixed 400-bar window disables shadow stop sync (30 mismatches); CURRENCY_EXPOSURE_CAP vetoes; apexlive DD halts |
| P2_BTCUSD_ROC_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 4 | 121 / 128 / 128 | 676.95 -> 102.12 | 65.63 / 62.92 | 53.97 | Stop-anchor exit differences; one runtime CURRENCY_EXPOSURE_CAP veto; cost/swap |
| P3_BTCUSD_VOLEXP_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 16 | 42 / 43 / 43 | 114.20 -> 80.49 | 48.96 / 47.75 | 31.53 | One run (16 bars) where apexlive rolling 5D DD halt blocked an entry runtime took |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | 49339 | 0.999858 -> 0.999858 | 7 -> 7 | 1872 | 388 / 371 / 371 | 4720.67 -> 397.94 | 119.24 / 198.73 | 334.12 | All 7 mismatches on DQ-blocked cycles after the 2025-01-03 gap; apexlive rolling DD halts block entries runtime takes; leverage vetoes; exit timing |
| P3_USDJPY_ORBASIA_M15_STD | 49339 | 0.999899 -> 0.999899 | 5 -> 5 | 764 | 327 / 328 / 328 | 906.49 -> 131.20 | 98.98 / 101.14 | 42.10 | All 5 mismatches on DQ-blocked cycles after the 2025-01-03 gap; apexlive MIN_LOT_EXCEEDS_BUDGET skips; runtime DD vetoes; exit timing |

Aggregate:
- Status: `divergence` (9 of 9 books still have non-zero equity deltas; ADR-0006 gate 1 not yet met).
- Mean signal alignment: **0.998007** (improved from 0.995274).
- Max equity divergence: **$334.12** on `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` (down from >$4,600 before the fill-timing fix).

## Remaining divergence causes

Diagnosed from per-bar traces. The harness does not save per-bar traces, so each book was replayed again with the
same adapters and window (`replay_runtime_book` / `replay_reference_book`) and the cycles were compared bar by bar.
Those diagnostic replays reproduced the committed mismatch counts.

1. **Runtime equity is not marked to market.** While a runtime position is open, runtime `equity_usd` stays constant
   (for example BTC D1 stays at 499.999 from 2025-01-02 to 2025-02-02 while `apexlive` equity moves between about
   499.8 and 501.1). `apexlive` marks open positions to market on every bar. `max |dEquity|` therefore includes
   unrealised PnL that the runtime series does not carry, and it is largest while positions are open. On bars where
   both engines are flat, the largest `|dEquity|` is 2.50 on BTC D1 (max `|dEquity|` 17.78), 10.03 on BTC H4 (20.66)
   and 17.73 on XAUUSD H4 (48.14).
2. **Cost, swap and sizing differences on matched trades.** On BTC D1 and BTC H4 every runtime entry falls on the
   same bar as an `apexlive` entry (32/32 and 117/117), with the same side and lots, but entry prices differ by a few
   USD (spread/slippage models differ) and the realised equity gap on flat bars grows trade by trade.
   `apexlive` accrues daily rollover swaps (`research/live/src/apexlive/engine.py`, rollover swap step);
   `RealisticExecutionSimulator.simulate_overnight_swaps` exists but is not called anywhere in `src/apex`.
   On USDJPY London, matched entries often have different lots (for example 3.20 vs 2.82 on 2025-02-06).
   The swap share of the gap was not measured separately.
3. **Stop/target anchor differences change some exits.** Runtime anchors SL/TP to the signal price used by the
   portfolio constructor (the signal-bar close), while `apexlive` anchors them to the next-bar-open fill price, so the
   stop levels differ slightly. On several bars the price crosses one engine's stop but not the other's:
   BTC H1 2025-02-14 21:00 (low 96659.38; `apexlive` stop 96666.69, runtime stop 96652.17),
   BTC H1 2026-10-11 21:00 (low 83188.73; 83198.24 vs 83177.33),
   BTC ROC H4 2026-03-31 16:00 (short; high 68538.83; `apexlive` stop 68535.75, runtime stop 68549.26),
   NZDJPY H4 2026-04-07 00:00 (low 90.988; 90.989 vs 90.975) and 2026-12-22 04:00 (low 86.565; 86.578 vs 86.564).
   In each case `apexlive` exits and the runtime stays in, or exits later.
4. **XAUUSD H4: 30 residual signal mismatches from a fixed-length runtime window.** None of the 30 falls on a
   `DQ_GAP_OPEN_MARKET` block (0 DQ-blocked runtime cycles on this book). On every one of the 30 bars the runtime
   `XauT09DonchianStrategy` still holds an internal shadow position (`_pos_dir != 0`) in the direction that `apexlive`
   enters or re-enters. The strategy clears that shadow position after an intrabar stop/target hit only when
   `bar_idx > self._entry_bar_idx` (`src/apex/strategies/donchian.py`). The dual-run replay passes a window capped at
   the book's warmup (400 bars), so `bar_idx = len(bars) - 1` stays 399 and equals `_entry_bar_idx` after entry;
   the condition never holds once the window is full. `apexlive` passes the full growing history, so its index
   advances. 19 mismatches are bars where `apexlive` emits an entry and runtime does not; 11 are later runtime
   entries after its shadow position finally exits. The same fixed lookback is the default in the demo loop
   (`run_demo_loop`, `lookback_bars: int = 300`), so this can affect demo XAUUSD signals too; that was not tested.
5. **Runtime risk vetoes that `apexlive` does not apply, and vice versa.** XAUUSD runtime rejects 10 intents with
   `CURRENCY_EXPOSURE_CAP` (for example 2025-03-12 16:00, 2026-02-20 12:00); several XAUUSD position-mismatch runs
   start there. USDJPY Asia: `apexlive` skips entries with `MIN_LOT_EXCEEDS_BUDGET` (55 records) while runtime opens
   0.01 lot (for example 2025-03-07 08:45, 2025-03-11 06:15). USDJPY London: runtime rejects 8 intents with
   `LEVERAGE_EXCEEDED` while `apexlive` holds a position.
6. **Drawdown-halt differences.** `apexlive` flags rolling/daily DD halt bars (London 9,897 halted bars, Asia 368,
   VOLEXP 31, ROC 27, XAUUSD 19); runtime records `ROLLING_20D_DD_HALT` vetoes on 50 London and 4 Asia cycles and no
   halted bars elsewhere. On USDJPY London, 51 of 109 position-mismatch runs start with `apexlive` reporting a
   rolling DD halt while runtime opens a position; runtime opened 56 positions on bars where `apexlive` was halted.
   Because runtime equity is not marked to market (cause 1), the two engines also measure drawdown differently.
7. **Intentional fail-closed DQ blocks on genuine missing bars.** All 143 BTC H1 mismatches fall on runtime cycles
   blocked with `DQ_GAP_OPEN_MARKET` (419 blocked cycles, 2025-08-23 11:00 to 2025-09-09 21:00) after the missing
   BTCUSD H1 bar 2025-08-23 10:00 UTC. All 7 London and 5 Asia USDJPY mismatches fall on DQ-blocked cycles between
   2025-01-06 and 2025-01-14, after the missing USDJPY M15 bars 2025-01-03 11:45-12:45 UTC.
8. **Fill-count accounting difference.** Runtime stop/target exits inside `_update_open_positions` close positions
   without emitting a `Fill` record, so runtime fill counts are lower than `apexlive` fill counts even when
   position counts match.

## Conclusion

The two major parity blockers identified in PR #91, same-bar look-ahead fill timing and unlisted 2024-2026 metals holiday closures, are fixed. Entries on the matched books now fall on the same bars, the look-ahead PnL inflation is gone, and BTC D1 and BTC H4 have 0 signal mismatches and 0 position-count mismatch bars. The aggregate status is still `divergence` on 9 of 9 books. Signal directions still differ on BTC H1 (143), XAUUSD H4 (30) and the two USDJPY M15 books (7 and 5), and equity differs on every book. ADR-0006 gate 1 requires per-bar causal signal directions to match, with any difference in entries, risk vetoes or equity explained and accepted by the owner. It is not met: the XAUUSD mismatches come from a runtime window defect, and the remaining differences have not been accepted by the owner.
