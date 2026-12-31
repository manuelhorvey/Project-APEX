# Trade-management 162-run harness

This note documents the deterministic runner under `research/trade_management/`.
It does **not** authorise enabling trade management. Empirical gate labels are
`PASS`, `FAIL`, or `INSUFFICIENT_TRADES`. `performance_claim` remains `null`.
`trade_management_enabled` stays default `False`. `ExecutionInterlock` stays
hard-locked.

## Provenance

The programme count **162** is recorded in `HANDOVER.md` (B-162),
`docs/governance/task-registry.json` (PHASE-07 / APEX-TM-162), and
`CHANGELOG.md`. ADR-0007 and `docs/engineering/trade-management.md` define the
subsystem and the empirical evidence gate. They do **not** contain the original
cartesian product. PR #20 cites `design.md`, which was not in Git when this
harness was written. `design.md` and the pre-registered evaluation plan
`PLAN.md` existed locally and were committed verbatim on 2026-12-31 under
`research/trade_management/preregistration/` (PR #44).

This harness was therefore the first committed pre-registration. It does not
invent trading hypotheses. The frozen grid is:

- **9** pre-registered live-shadow strategy configs from
  `src/apex/strategies/factory.py` / `research/live/src/apexlive/registry.py`
- **18** management variants:
  - `baseline_off` (trade management disabled)
  - the 15 documented `PolicyConfig.rules` types at documented defaults
  - `breakeven_nominal` (`cost_buffered=False`), a documented §3 distinction
  - `swing_trail_structure` (`require_structure_break=True`), a documented §3 option

`9 × 18 = 162`. Run IDs remain `TM162-{strategy_id}-{variant_id}`.

Harness `1.1.0` keeps those IDs and evaluates every cell as a full multi-trade
walk-forward study.

Study question (quoted from `docs/engineering/trade-management.md` §5):

> Implementing a rule does not imply it improves net risk-adjusted return.
> Every mechanism must pass Phase 3 quantitative evaluation (walk-forward,
> realistic costs, multiple-testing controls) before enabling on any shadow
> or paper strategy.

## Layout

| Path | Role |
| --- | --- |
| `research/trade_management/spec.py` | Frozen strategies, variants, criteria, provenance |
| `research/trade_management/manifest.py` | Manifest generator and validator |
| `research/trade_management/preregistered_manifest.json` | Committed 162-run manifest |
| `research/trade_management/runner.py` | Checkpointed resumable runner |
| `research/trade_management/run_162_study.py` | CLI |
| `research/trade_management/engine.py` | Multi-trade bar-by-bar simulator |
| `research/trade_management/checkpoint.py` | Per-run JSON checkpoints |
| `research/trade_management/registry.py` | Experiment registry and SHA-256 index |
| `research/trade_management/summary.py` | `STUDY_SUMMARY.md` and `study_summary.json` |

## CLI

```bash
# Write and validate the pre-registered manifest only
uv run --no-sync python research/trade_management/run_162_study.py \
  --output-dir /tmp/tm162 --manifest-only

# Smoke / CI path: synthetic fixture bars, no parquet required
uv run --no-sync python research/trade_management/run_162_study.py \
  --output-dir /tmp/tm162-smoke --mode synthetic --max-workers 2

# Full study once local Exness parquet is available
uv run --no-sync python research/trade_management/run_162_study.py \
  --data-dir /path/to/exness/parquet \
  --output-dir /path/to/tm162-output \
  --start-date 2021-07-01 \
  --end-date 2026-12-24 \
  --trim-to-true-resolution \
  --contract-specs /path/to/contract_specs.json \
  --cost-profile realistic \
  --resume \
  --max-workers 4
```

`--data-dir` must contain `{CANONICAL}/{CANONICAL}_{TF}.parquet`. When a
strategy declares `aux_symbol` (currently `USDJPY` for `P1_NZDJPY_SQZ_H4_STD`),
the harness loads `{AUX}/{AUX}_{TF}.parquet` from the same root when the file
is present and uses that series for JPY quote conversion.

`--resume` skips completed checkpoints whose SHA-256 digests verify and whose
`study_config_sha256` matches the current CLI configuration.

`--max-workers` parallelises independent runs.

`--start-date` / `--end-date` keep bars inside the inclusive UTC window.

`--trim-to-true-resolution` defaults to true. On H4/H1/M15 files the loader
detects a daily-bar-only prefix (modal step near 86,400 seconds) and drops it
before simulation. Each checkpoint records `effective_start_ts`,
`effective_end_ts`, `trimmed_bars`, and `resolution_trim_applied`.

`--contract-specs` accepts an Exness-style JSON map. Built-in fallbacks are
5-digit FX `tick_size=0.00001` / `digits=5`, 3-digit JPY FX `0.001` / `3`, and
2-digit `XAUUSD`/`BTCUSD` `0.01` / `2`.

`--cost-profile` defaults to `realistic`. Use `zero` only for isolated
accounting tests, or pass a JSON path. The resolved profile is written to
`execution_manifest.json` and to every checkpoint.

Outputs:

- `manifest.json` (frozen 162-run pre-registration)
- `execution_manifest.json` (CLI window, costs, contract-spec path)
- `checkpoints/{run_id}.json`
- `experiment_registry.json`
- `output_hashes.json`
- `study_summary.json`
- `STUDY_SUMMARY.md`

Reading parquet requires `pyarrow` or `pandas`. The root CI environment does
not install those packages; unit and smoke tests therefore use synthetic JSON
bars.

## Simulation

Each run rebuilds a fresh strategy instance and walks the filtered series:

1. A non-zero signal on bar close *t* enters at bar *t+1* open.
2. Protective stop and target are checked intra-bar; a gap through the stop
   fills at the open. If stop and target both trade, the stop is assumed first.
3. Trade-management proposals decided on a close are applied on the next bar,
   except partial closes, which realise at the decision close.
4. Partial-close lots are included in realised gross/net R.
5. After the book is flat the strategy may re-enter on a later signal.
6. Strategy `direction=0` or an opposite signal queues a flatten at the next
   open.

`fixed_trail` keeps variant id `fixed_trail`. The policy-builder
`distance_price=0.0` placeholder is replaced at entry with
`distance_stop_mult=1.0` times that trade's initial stop distance, floored at
one tick, so the variant is no longer a no-op.

## Cost model

The default `realistic` profile charges:

- half the bar spread (or a documented fallback spread) plus one tick of
  slippage on every entry, partial, and exit fill
- round-trip commission of `0.0` USD per lot, matching Standard/Cent
- overnight swap in USD per lot per holding day, using the documented
  research swap signs for NZDJPY, USDJPY, XAUUSD, and BTCUSD

Costs are converted into R using the trade's initial stop distance and the
symbol contract size. JPY-quoted PnL is converted with the auxiliary USDJPY
close when that series is loaded.

## Metrics and walk-forward

Each checkpoint records `trade_count`, `net_return_pct`, `gross_r_total`,
`net_r_total`, `expectancy_r`, `win_rate`, `profit_factor`, `sharpe_ratio`,
`sortino_ratio`, `max_drawdown_pct`, `avg_holding_bars`, and `total_cost_r`.

Walk-forward uses a calendar split when the filtered series starts before
2025-01-01 and ends on or after that date: in-sample trades enter before
2025-01-01, out-of-sample trades enter on or after it. Otherwise the harness
uses a chronological 80/20 split. Both blocks carry the same metric set.

Equity metrics compound a 1% risk fraction per trade from a 10,000 notional.

## Multiple-testing gate

`STUDY_SUMMARY.md` compares each variant with that strategy's `baseline_off`
cell and labels the variant:

- `BASELINE` for `baseline_off`
- `INSUFFICIENT_TRADES` when OOS `trade_count` is below 30
- `PASS` only when OOS net R and Sharpe both beat baseline, the deflated
  Sharpe ratio is at least 0.95 with `n_trials=18`, and the OOS trade-mean
  test survives Bonferroni or Benjamini-Hochberg at α=0.05 across the 17
  treatment variants
- `FAIL` otherwise

The gate never lowers those standards. Synthetic smoke runs are expected to
land in `INSUFFICIENT_TRADES`.

## Safety and claims

- No live or demo orders. `ExecutionInterlock` remains hard-locked.
- `trade_management_enabled` remains default `False`.
- Result payloads set `performance_claim` to `null`.
- Synthetic smoke labels are `synthetic_harness_smoke`.
- Do not treat harness smoke counts as Gate 3 evidence.

## Reconciliation with the original plan (2026-12-31)

The original pre-registered plan (`research/trade_management/preregistration/PLAN.md`,
2026-12-25 17:57 GMT) defines a different 18-variant grid: parameter grids,
combined rules, regime-aware management, development data only, 4 walk-forward
folds and cost stress. This harness tests the production rules at documented
defaults with one split whose out-of-sample block is 2025+, a period already
viewed earlier. The reconciliation
(`research/trade_management/reconciliation/RECONCILIATION.md`) makes the
production rules of this harness, evaluated with the original plan's
walk-forward protocol and corrected costs, the canonical study. Results:
`research/trade_management/reconciliation/RESULTS.md`. No rule beat the
initial-stop baseline under the adoption screen, so trade management stays
default `False`.
