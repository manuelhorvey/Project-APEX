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

## Fixes applied since the PR #91 baseline (`ec5af5e`)

1. **Live demo safety check (PR #92, `8230d26`):** Confirmed `ApexPipeline._update_open_positions` ran in `broker_mode == "demo"` and could delete an open demo position from `_oms._positions` if a closed bar touched stop/target while MT5 still held the position, causing a CRITICAL reconciliation halt. Guarded `_update_open_positions` so it is a strict no-op in `demo` mode. Deployed to the live demo runner.
2. **Next-bar-open simulated fill timing (PR #93, `1c4cc99`):** `LocalSimulatedBrokerAdapter` now supports `defer_fills=True` (enabled by default in `ApexPipeline`). Orders decided on closed bar `t` remain `SUBMITTED` until bar `t+1` arrives and fill at `bar_{t+1}.open` before intrabar stop/target exit checks, eliminating same-bar look-ahead. Demo mode (`DemoExecutionCoordinator` / `Mt5DemoBrokerAdapter`) is unaffected.
3. **2024–2026 metals holiday calendar (PR #95, `23996d0`):** Added the 8 observed 2024–2026 US/CME metals exchange closures (Good Friday 2024/2025/2026, US Thanksgiving Friday early closes 2024/2025, US Independence Day early closes 2025/2026, US Juneteenth early close 2026) to `src/apex/data/broker_holiday_calendar.json`. Genuine missing open-market bars (`BTCUSD H1 2025-08-23 10:00 UTC`; `USDJPY M15 2025-01-03 11:45–12:45 UTC`) intentionally remain fail-closed (`DQ_GAP_OPEN_MARKET`). Deployed to the live demo runner.

## Per-book parity: after fixes (`23996d0`) vs before (`ec5af5e`, PR #91)

PnL is final equity minus 500 USD. Trade counts use each engine's own definition: runtime `closed_position_events`, reference `closed_trades_overlapping_eval_window`.

| Book | Bars | Signal align (before -> after) | Signal mismatches (before -> after) | Pos-mismatch bars (after) | Trades rt / live / bt (after) | Final PnL rt before -> after | Final PnL live / bt | Max \|dEq\| vs live | Remaining divergence cause |
| --- | ---: | --- | --- | ---: | --- | --- | --- | ---: | --- |
| T09_BTC_D1_CENT | 723 | 1.000000 -> 1.000000 | 0 -> 0 | 0 | 20 / 31 / 31 | 61.95 -> -1.06 | 12.96 / 16.20 | 17.78 | Cost/swap & stop-anchor model (0 signal & 0 pos mismatches) |
| T09_BTC_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 0 | 96 / 116 / 116 | 189.83 -> 30.49 | 19.66 / 19.66 | 20.66 | Cost/swap & stop-anchor model (0 signal & 0 pos mismatches) |
| T09_BTC_H1_CENT | 17367 | 0.991766 -> 0.991766 | 143 -> 143 | 123 | 111 / 121 / 121 | 186.27 -> 46.17 | 27.67 / 26.77 | 80.86 | Fail-closed DQ block on genuine missing bar (2025-08-23 10:00) + cost/swap |
| P1_NZDJPY_SQZ_H4_STD | 3190 | 1.000000 -> 1.000000 | 0 -> 0 | 40 | 44 / 48 / 48 | 203.75 -> 65.78 | 17.55 / 32.76 | 49.40 | Cost/swap, stop-anchor & FX/spread model |
| P1_XAUUSD_T09_H4_CENT | 3171 | 0.965941 -> 0.990539 | 108 -> 30 | 347 | 118 / 138 / 139 | 408.23 -> 94.51 | 76.78 / 81.10 | 48.14 | 30 remaining signal mismatches + cost/swap & halt timing (0 vs 19 halts) |
| P2_BTCUSD_ROC_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 4 | 121 / 128 / 128 | 676.95 -> 102.12 | 65.63 / 62.92 | 53.97 | Cost/swap & halt timing (0 vs 27 halts) |
| P3_BTCUSD_VOLEXP_H4_CENT | 4342 | 1.000000 -> 1.000000 | 0 -> 0 | 16 | 42 / 43 / 43 | 114.20 -> 80.49 | 48.96 / 47.75 | 31.53 | Cost/swap & halt timing (0 vs 31 halts) |
| P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20 | 49339 | 0.999858 -> 0.999858 | 7 -> 7 | 1872 | 388 / 371 / 371 | 4720.67 -> 397.94 | 119.24 / 198.73 | 334.12 | Halt-accounting divergence (50 vs 9,897 halts), cost/swap & 2025-01-03 missing M15 bars |
| P3_USDJPY_ORBASIA_M15_STD | 49339 | 0.999899 -> 0.999899 | 5 -> 5 | 764 | 327 / 328 / 328 | 906.49 -> 131.20 | 98.98 / 101.14 | 42.10 | Halt-accounting divergence (4 vs 368 halts), cost/swap & 2025-01-03 missing M15 bars |

Aggregate:
- Status: `divergence` (9 of 9 books still have non-zero equity deltas; ADR-0006 gate 1 not yet met).
- Mean signal alignment: **0.998007** (improved from 0.995274).
- Max equity divergence: **$334.12** on `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` (down from >$4,600 before the fill-timing fix).

## Remaining divergence causes

1. **Cost, rollover swap, and stop-anchor differences:** Even on `T09_BTC_D1_CENT` (0 signal mismatches, 0 position-count mismatch bars over 723 bars) and `T09_BTC_H4_CENT` (0 signal mismatches, 0 position-count mismatch bars over 4,342 bars), max `|dEquity|` is $17.78 and $20.66. `apexlive` accrues daily rollover swaps, uses bar-open spread plus weekend-gap slippage, and anchors SL/TP to `bar_{t+1}.open`; `apex.runtime`'s simulated broker does not accrue swaps, anchors SL/TP to `bar_t.close` (the signed risk-approved intent), and uses `RealisticExecutionSimulator`'s spread/slippage model.
2. **Drawdown-breaker / halt accounting:** `apexlive` updates daily/rolling DD halts at every bar open (`mtm_open`), whereas `apex.runtime` evaluates DD breakers in `IndependentRiskAuthority` on submitted intents. Combined with differing cost/swap equity curves, this drives the largest remaining gap on `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` (50 runtime halts vs 9,897 reference halt bars) and `P3_USDJPY_ORBASIA_M15_STD` (4 vs 368).
3. **Intentional fail-closed DQ blocks on genuine missing bars:** `BTCUSD H1 2025-08-23 10:00 UTC` (143 mismatches on `T09_BTC_H1_CENT`) and `USDJPY M15 2025-01-03 11:45–12:45 UTC` (7 and 5 mismatches on the USDJPY M15 books) are genuine missing open-market bars in the Exness parquet files, not exchange holidays. Keeping `DQ_GAP_OPEN_MARKET` fail-closed is the right live-safety behaviour.
4. **30 remaining signal mismatches on `P1_XAUUSD_T09_H4_CENT`:** Down from 108 after adding the 8 2024–2026 metals holiday closures (78 mismatches eliminated; 0 DQ gaps in 2024–2026 XAUUSD H4 parquet). The remaining 30 mismatches are not from `DQ_GAP_OPEN_MARKET`.
5. **Fill-count accounting difference:** Runtime stop/target exits inside `_update_open_positions` close positions without emitting a `Fill` record, so runtime fill counts are systematically lower than `apexlive` fill counts even when bar-by-bar position counts match 100%.

## Conclusion

The two major parity blockers identified in PR #91 — same-bar look-ahead fill timing and unlisted 2024–2026 metals holiday closures — are fixed and verified. Look-ahead PnL inflation is eliminated, BTC D1 and BTC H4 achieve 100% bar-by-bar signal and position alignment, and XAUUSD H4 signal alignment rose from 0.9659 to 0.9905. However, the aggregate dual-run status remains `divergence` due to swap/cost/stop-anchor differences, DD-breaker halt accounting differences, the 30 residual XAUUSD signal mismatches, and genuine missing bars in the historical parquet data. ADR-0006 gate 1 remains unmet until those remaining differences are either reconciled or explicitly accepted by the owner.
