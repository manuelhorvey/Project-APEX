# APEX Scalping Walk-Forward Edge Research

This directory contains the pre-registered walk-forward evaluation of the causal scalping detectors in `src/apex/scalping/scanner.py` (`PulseScanner`) under Exness Pro transaction costs and $54.31 small-account minimum-lot constraints.

## Files
- `PREREGISTRATION.md` — Round 1 pre-registered study design (Exness Pro, $54.31, 5 `PulseScanner` detectors on M15/M5).
- `PREREGISTRATION_R2.md` — Round 2 pre-registered multi-account edge search (Exness Standard, Pro, Raw Spread, Zero; $504.31; Round-1 M15 re-evaluation + 6 new causal detectors, 210 new trials, 42,975 cumulative).
- `PREREGISTRATION_R3.md` — Round 3 pre-registered leader-focused edge search (H4 causal regime/bias, peak-liquidity + spread/vol gates, genuine M5 from local M1, cross-symbol pooling; Exness Pro & Zero; 88 new trials, 43,063 cumulative) plus Round-2 Standard-anomaly diagnosis.
- `run_walkforward.py` — Round 1 walk-forward evaluation harness invoking `src/apex/scalping/scanner.py` and `compute_cost_adjusted_expectancy` directly.
- `run_walkforward_r2.py` — Round 2 multi-account walk-forward harness (Exness Standard, Pro, Raw Spread, Zero) covering Round-1 M15 re-evaluation plus 6 new pre-registered causal M15 detectors.
- `run_walkforward_r3.py` — Round 3 leader-focused walk-forward harness (H4 causal regime/bias, peak-liquidity + spread/vol gates, genuine M5 from M1, cross-symbol pooling; Exness Pro & Zero).
- `results/` — Round 1 SHA-256 hashed evaluation outputs (`walkforward_results.json`, `summary_table.csv`, `intraday_swing_feasibility.json`, `RESULTS.md`, `SHA256SUMS.txt`).
- `results_r2/` — Round 2 SHA-256 hashed multi-account evaluation outputs (`walkforward_r2_results.json`, `summary_r2_table.csv`, `RESULTS_R2.md`, `SHA256SUMS.txt`).
- `results_r3/` — Round 3 SHA-256 hashed evaluation outputs (`walkforward_r3_results.json`, `summary_r3_table.csv`, `RESULTS_R3.md`, `SHA256SUMS.txt`).
- `evidence_registry.json` — Versioned, SHA-256-verified evidence registry consumed by `QuantitativeValidationAgent`.

## Latest Evaluation Verdict (2026-12-31 — Round 3 Leader-Focused)

- **Round 3 Verdict:** **NO TRADE** — `0 / 44` evaluations passed across Exness `pro` and `zero` (`88` new trials, `43,063` cumulative APEX trials; reference balance `$504.31`).
- **Best Round 3 result (OOS trades ≥ 30):** `R3_POOL_TREND_LEADERS_M15` (`XAUUSD` + `BTCUSD` H4-regime-filtered EMA pullback + breakout-retest) on Exness `pro`: `3,972` OOS trades, `+0.0667R`, PF `1.09`, Sharpe `+1.45`, study DSR `0.4999`, cumulative DSR `0.0398`, PBO `0.59`, `55.4%` feasible. Best single-pair H1 improvement: `R3_HTF_EMA_PB_M15` on `XAUUSD` (Pro: `971` trades, `+0.1151R`, Sharpe `+1.16`, PBO `0.17`) and `R3_HTF_VWAP_REV_M15` on `EURUSD` (Zero: `205` trades, `+0.2304R`, PF `1.34`, PBO `0.06`, `100%` feasible).
- **Approved pairs in `evidence_registry.json`:** `0` (unchanged, SHA-256 verified).

### Round 2 Verdict (2026-12-31 — Multi-Account)

- **Round 2 Verdict:** **NO TRADE** — `0 / 320` `(strategy, symbol, account_type)` evaluations passed across Exness `standard`, `pro`, `raw_spread`, and `zero` (45 Round-1 M15 pairs + 35 new Round-2 causal M15 pairs × 4 accounts; `210` new alpha trials, `42,975` cumulative APEX trials; reference balance `$504.31`).
- **Best Round 2 candidate (OOS trades ≥ 30):** `SCALP_VWAP_REVERSION_M15` on `EURUSD` under Exness `zero` (`370` OOS trades, `+0.1863R`, PF `1.27`, Sharpe `+1.19`, study DSR `0.2209`, cumulative DSR `0.0123`, PBO `0.00`, `100.0%` feasible at `$504.31` — still far below the `0.95` DSR bar).
- **Account-type conclusion:** Switching from Exness Pro to Raw Spread or Zero does **not** make any tested scalping strategy viable. Mean net expectancy remains negative on all four account types (`-0.074R` to `-0.121R`).
- **Approved pairs in `evidence_registry.json`:** `0` (SHA-256 verified).

### Round 1 Verdict (2026-12-31)

- **Verdict:** **NO TRADE** — `0 / 85` strategy×symbol pairs passed the pre-registered criteria across 4 anchored expanding-window OOS folds (765 study trials; 42,765 cumulative APEX trials).
- **Approved pairs in `evidence_registry.json`:** `0` (SHA-256 verified).
- **Small-account ($54.31 Exness Pro) finding:** Minimum-lot (0.01) feasibility at 1% risk ($0.5431) is `0.0%–6.5%` across filtered scalping setups and `0.0%–0.9%` across existing intraday H1 and swing H4/D1 books, vs `91.3%–100.0%` on Exness Standard Cent.

## Live Forward Paper-Tracking (Read-Only, No Orders)

- `paper_tracker_config.json` — Frozen parameters for the 10 leading Round 2/3 `(strategy_id, symbol)` pairs committed before forward tracking starts.
- `paper_tracker.py` & `scalp_paper_tracker.sh` — Strictly read-only daemon polling `127.0.0.1:18812`, simulating fills at live bid/ask + spread + 2 pt/side slippage with 1:2.5 minimum net R:R, logging to `/workspace/apex-scalp-paper/paper_ledger.jsonl` (SHA-256 hash-chained), and printing running expectancy, PF, and DSR via `bash research/scalping/scalp_paper_tracker.sh status`.

## Runtime Enforcement

`QuantitativeValidationAgent.from_registry_file("research/scalping/evidence_registry.json")` verifies `schema_version` and `registry_sha256` at load time, admits only pairs passing every pre-registered criterion, and fails closed if the file is missing, malformed, or tampered.
