# 14 Testing and Validation

## Local checks

```bash
uv sync --locked --python 3.11
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest --cov=src/apex --cov-report=term-missing --cov-fail-under=85

cd research/gate3/harness && uv run --no-sync pytest && cd ../../..
cd research/live && uv run --no-sync pytest && cd ../..
```

Run the research engine checks after `uv sync --locked --extra dev --python 3.11` in each directory.

## CI

[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) runs four jobs on pushes to `main` and `develop` and on pull requests: lint, type-check and test (with coverage of at least 85%); security dependency audit; Gate 3 harness (`apexbt`); Engine 02 live shadow (`apexlive`). A fifth job, **Documentation synchronization gate**, checks documentation ([protocol](../governance/documentation-protocol.md)). It is not a required check yet.

The documentation gate runs:

```bash
uv run --no-sync python scripts/docs_sync_gate.py links
uv run --no-sync python scripts/docs_sync_gate.py examples
```

## Pre-commit

[`.pre-commit-config.yaml`](../../.pre-commit-config.yaml) runs whitespace and file checks, private-key detection, Ruff, mypy and the architecture boundary test.

## Research validation status

- No strategy has passed the cumulative multiple-testing bar (deflated Sharpe ratio at least 0.95). The live shadow set is labelled **SHADOW MODE — exploratory (unvalidated; stages 5–6 not passed)**. See [strategy registry](../../research/registry/strategy_registry.md).
- Shadow verdict checkpoints are planned at about 30, 60 and 90 days of prospective results.
- The scalping walk-forward edge test is pre-registered in [`research/scalping/PREREGISTRATION.md`](../../research/scalping/PREREGISTRATION.md).
- Trade-management evaluation plans are in [`research/trade_management/preregistration/`](../../research/trade_management/preregistration/README.md).
- The follow-up plan for the untested `event_risk` and `time_stop` rules is [`research/trade_management/followup_event_time/PREREGISTRATION.md`](../../research/trade_management/followup_event_time/PREREGISTRATION.md).
- The follow-up results are in [`research/trade_management/followup_event_time/RESULTS.md`](../../research/trade_management/followup_event_time/RESULTS.md): neither `event_risk` nor `time_stop` beat the initial-stop baseline.

Never describe a strategy as profitable without supporting evidence.
