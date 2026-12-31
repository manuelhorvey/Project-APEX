# Dual-run comparison harness

The dual-run harness replays **identical historical bars** through
`apex.runtime` and the unmodified research engines `apexbt` and `apexlive`,
then writes a hashed comparison of signals, equity, fills, and related
cycle metrics.

This document describes the harness. The 2025-to-present Exness dual-run
results are committed under
[`research/dual_run/results/exness-2025-to-present/`](../../research/dual_run/results/exness-2025-to-present/PARITY_FINDINGS.md);
the result is `divergence`. Local Exness parquet is gitignored and is not
present in CI. Do not treat a synthetic fixture run as a 2025 Exness
performance claim.

## Replay behaviour

- The runtime replay builds `ApexPipeline` with `CalendarRuntimeConfig(enabled=False)`.
  The runtime calendar gate reads the live snapshot and fails safe for historical
  timestamps, while the reference engines use no economic calendar.
- Before the first evaluation bar, the replay feeds the book strategy the warmup
  bars through `generate_signal` without calling `pipeline.step`, so stateful
  strategies start with the same state as after `apexlive` `warmup_bar`.
- `research/dual_run/ledger_fastpath.py` speeds up ledger appends for the isolated
  replay state directory only. It falls back to full verification when the ledger
  file size differs from the instance's last write, and the replay verifies every
  ledger chain in full at the end. `src/apex` is not modified.
- Known runtime divergences found by the committed run (simulated fill at the
  signal bar open, and `DQ_GAP_OPEN_MARKET` blocks after unlisted holiday
  closures or missing bars) are described in the findings record linked above.

Engine 02 already published
`research/live/reports/shadow_p1_p3_replay_parity.json`. That file compares
Engine 02 (`apexlive`) replay against its own backtest path. It is a
different comparison and is **not reused** as the `apex.runtime` dual-run.

## Purpose

- Prove `apex.runtime` can consume the same bars as the reference engines.
- Record per-book and aggregate parity metrics without mutating inputs.
- Keep the comparison read-only and simulated.

The pre-registered books live in `research/dual_run/books.py`. Package
imports resolve after `<repo>/research` is on `sys.path`:

```python
import dual_run
```

## Safety

Live and demo broker order execution remain hard-locked.

- `dual_run.safety.assert_simulated_only` requires default
  `ExecutionInterlock` mode `SIMULATED`.
- `ApexPipeline` refuses `LIVE_BROKER` / `live_broker_enabled=True`.
- The harness never places MT5 orders and never writes into `--data-dir`.
- Input files are SHA-256 hashed before and after load. A digest change
  fails the run.

## CLI

Required flags: `--data-dir`, `--output-dir`.

| Flag | Default | Meaning |
| --- | --- | --- |
| `--data-dir` | required | Historical dataset root |
| `--start-date` | `2025-01-01` | Inclusive UTC evaluation start (`YYYY-MM-DD`) |
| `--end-date` | last available bar | Inclusive UTC evaluation end |
| `--output-dir` | required | Artefact directory |
| `--books` | all pre-registered books | Comma-separated book ids |
| `--max-workers` | `1` | Worker processes for per-book replay |
| `--warmup-bars` | per-book catalog value | Optional warmup override |

Missing data directories or required series fail closed (non-zero exit).

```bash
PYTHONPATH=research uv run --no-sync python -m dual_run --data-dir ... --start-date 2025-01-01 --end-date ... --output-dir ...
```

## Data layout

`--data-dir` is resolved in this order for each `SYMBOL` / `TF`:

1. `{data-dir}/{SYMBOL}/{SYMBOL}_{TF}.parquet|.csv|.jsonl`
2. `{data-dir}/{SYMBOL}_{TF}.parquet|.csv|.jsonl`
3. `{data-dir}/parquet/{SYMBOL}/{SYMBOL}_{TF}.parquet`

CSV columns expected by the loader: `ts,open,high,low,close,volume,spread`.
Timestamps must be timezone-aware UTC.

The local Exness export documented in
`research/brokers/exness-history-export.md` writes
`parquet/{CANONICAL}/{CANONICAL}_{TF}.parquet`. Point `--data-dir` at that
export root (for example `/workspace/apex-research/exness-data`) once the
files are restored. Do not commit parquet.

Books that need an auxiliary series (for example `USDJPY` for
`P1_NZDJPY_SQZ_H4_STD`) require that series in the same layout.

Synthetic tests write CSV under a temporary directory. Parquet is
gitignored and `pyarrow` is not in the root environment.

## Artefacts

`dual_run.artefacts.write_artefacts` writes:

| File | Role |
| --- | --- |
| `dual_run_manifest.json` | Git SHA, date range, engines, input file hashes, safety flags |
| `dual_run_parity.json` | Per-book and aggregate comparison payload |
| `DUAL_RUN_REPORT.md` | Human-readable summary |
| `dual_run_checksums.json` | SHA-256 of the three primary artefacts |

`dual_run.hashes.sha256_file` hashes raw file bytes. Manifest input records
store path, SHA-256, symbol, timeframe, row count, and byte size.

Reports state that figures come from the supplied data directory and are
not fabricated 2025 Exness results.

## Metrics

`dual_run.metrics.compare_book_traces(runtime, apexbt, apexlive)` aligns
cycles by UTC timestamp and returns pair metrics for
`runtime_vs_apexlive` and `runtime_vs_apexbt`, including:

- `signal_alignment_rate` and `signal_mismatch_count`
- equity divergence (`equity_max_abs_divergence`, `final_equity_delta`)
- `fill_count_delta` and `trade_count_delta`
- `first_divergence_timestamp`
- `diverged`

`dual_run.metrics.aggregate_parity(book_results)` rolls those book dicts
into harness-level `status` (`parity` or `divergence`), mean alignment,
and total count deltas. Matching traces produce alignment `1.0` and zero
mismatch counts. A changed signal direction, equity point, or fill count
sets divergence and `first_divergence_timestamp`.

Equity and PnL comparisons use the absolute tolerances in
`research/dual_run/types.py` (`EQUITY_ABS_TOL`, `PNL_ABS_TOL`).

## How to run once local Exness parquet is supplied

1. Restore the Exness parquet tree locally. Do not add it to Git.
2. Ensure `research/live/.venv` exists (`apexbt` / `apexlive` run in that
   interpreter).
3. Run the harness from the repository root:

```bash
PYTHONPATH=research uv run --no-sync python -m dual_run --data-dir ... --start-date 2025-01-01 --end-date ... --output-dir ...
```

Replace the ellipsis paths with the restored data root, an optional end
date, and a writable output directory. Review `dual_run_parity.json` and
`DUAL_RUN_REPORT.md`. Those outputs are evidence for a later dual-run
commit; they are not produced by this harness-only change.

## Verification

Harness tests (synthetic CSV, no committed Exness PnL assertions):

```bash
uv run --no-sync pytest tests/unit/test_dual_run_harness.py -q
```

If `research/live/.venv` is absent, the full three-engine dual-run is
skipped; runtime-only replay and metrics tests still run.

Related quality checks:

```bash
uv run --no-sync ruff check tests/unit/test_dual_run_harness.py research/dual_run/fixtures.py
uv run --no-sync ruff format --check tests/unit/test_dual_run_harness.py research/dual_run/fixtures.py
uv run --no-sync mypy tests/unit/test_dual_run_harness.py
```
