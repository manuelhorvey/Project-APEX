# Trade-management 162-run harness

This note documents the deterministic runner under `research/trade_management/`.
It does **not** report backtest performance. Empirical progress remains
**0/162** on real Exness data until local parquet is supplied and the study is
executed. `trade_management_enabled` stays default `False`. `ExecutionInterlock`
stays hard-locked.

## Provenance

The programme count **162** is recorded in `HANDOVER.md` (B-162),
`docs/governance/task-registry.json` (PHASE-07 / APEX-TM-162), and
`CHANGELOG.md`. ADR-0007 and `docs/engineering/trade-management.md` define the
subsystem and the empirical evidence gate. They do **not** contain the original
cartesian product. PR #20 cites `design.md`, which was never committed.

This harness is therefore the first committed pre-registration. It does not
invent trading hypotheses or numeric pass/fail thresholds. The frozen grid is:

- **9** pre-registered live-shadow strategy configs from
  `src/apex/strategies/factory.py` / `research/live/src/apexlive/registry.py`
- **18** management variants:
  - `baseline_off` (trade management disabled)
  - the 15 documented `PolicyConfig.rules` types at documented defaults
  - `breakeven_nominal` (`cost_buffered=False`), a documented §3 distinction
  - `swing_trail_structure` (`require_structure_break=True`), a documented §3 option

`9 × 18 = 162`.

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
| `research/trade_management/checkpoint.py` | Per-run JSON checkpoints |
| `research/trade_management/registry.py` | Experiment registry and SHA-256 index |

Run IDs are deterministic: `TM162-{strategy_id}-{variant_id}`.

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
  --resume \
  --max-workers 4
```

`--data-dir` must contain `{CANONICAL}/{CANONICAL}_{TF}.parquet`.
`--resume` skips completed checkpoints whose SHA-256 digests verify.
`--max-workers` parallelises independent runs. Outputs:

- `manifest.json`
- `checkpoints/{run_id}.json`
- `experiment_registry.json`
- `output_hashes.json`

Reading parquet requires `pyarrow` or `pandas`. The root CI environment does
not install those packages; unit and smoke tests therefore use synthetic JSON
bars.

## Safety and claims

- No live or demo orders. `ExecutionInterlock` remains hard-locked.
- `trade_management_enabled` remains default `False`.
- Result payloads set `performance_claim` to `null`.
- Synthetic smoke labels are `synthetic_harness_smoke`.
- Do not treat harness smoke counts as Gate 3 evidence.
