# APEX Scalping Walk-Forward Edge Research

This directory contains the pre-registered walk-forward evaluation of the causal scalping detectors in `src/apex/scalping/scanner.py` (`PulseScanner`) under Exness Pro transaction costs and $54.31 small-account minimum-lot constraints.

## Files
- `PREREGISTRATION.md` — Pre-registered study design, parameter grid, folds, cost model, trial accounting, and mandatory pass criteria (committed and pushed before any evaluation run).
- `run_walkforward.py` — Reproducible walk-forward evaluation harness invoking `src/apex/scalping/scanner.py` and `compute_cost_adjusted_expectancy` directly.
- `results/` — SHA-256 hashed evaluation outputs (`walkforward_results.json`, `summary_table.csv`, `intraday_swing_feasibility.json`, `RESULTS.md`, `SHA256SUMS.txt`).
- `evidence_registry.json` — Versioned, SHA-256-verified evidence registry consumed by `QuantitativeValidationAgent`.
