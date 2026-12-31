# APEX Scalping Walk-Forward Edge Research

This directory contains the pre-registered walk-forward evaluation of the causal scalping detectors in `src/apex/scalping/scanner.py` (`PulseScanner`) under Exness Pro transaction costs and $54.31 small-account minimum-lot constraints.

## Files
- `PREREGISTRATION.md` — Round 1 pre-registered study design (Exness Pro, $54.31, 5 `PulseScanner` detectors on M15/M5).
- `PREREGISTRATION_R2.md` — Round 2 pre-registered multi-account edge search (Exness Standard, Pro, Raw Spread, Zero; $504.31; Round-1 M15 re-evaluation + 6 new causal detectors, 210 new trials, 42,975 cumulative).
- `run_walkforward.py` — Round 1 walk-forward evaluation harness invoking `src/apex/scalping/scanner.py` and `compute_cost_adjusted_expectancy` directly.
- `run_walkforward_r2.py` — Round 2 multi-account walk-forward harness (Exness Standard, Pro, Raw Spread, Zero) covering Round-1 M15 re-evaluation plus 6 new pre-registered causal M15 detectors.
- `results/` — SHA-256 hashed evaluation outputs (`walkforward_results.json`, `summary_table.csv`, `intraday_swing_feasibility.json`, `RESULTS.md`, `SHA256SUMS.txt`).
- `evidence_registry.json` — Versioned, SHA-256-verified evidence registry consumed by `QuantitativeValidationAgent`.

## Latest Evaluation Verdict (2026-12-31)

- **Verdict:** **NO TRADE** — `0 / 85` strategy×symbol pairs passed the pre-registered criteria across 4 anchored expanding-window OOS folds (765 study trials; 42,765 cumulative APEX trials).
- **Approved pairs in `evidence_registry.json`:** `0` (SHA-256 verified).
- **Small-account ($54.31 Exness Pro) finding:** Minimum-lot (0.01) feasibility at 1% risk ($0.5431) is `0.0%–6.5%` across filtered scalping setups and `0.0%–0.9%` across existing intraday H1 and swing H4/D1 books, vs `91.3%–100.0%` on Exness Standard Cent.

## Runtime Enforcement

`QuantitativeValidationAgent.from_registry_file("research/scalping/evidence_registry.json")` verifies `schema_version` and `registry_sha256` at load time, admits only pairs passing every pre-registered criterion, and fails closed if the file is missing, malformed, or tampered.
