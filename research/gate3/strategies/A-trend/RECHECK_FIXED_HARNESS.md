# Re-check of Specialist A headline results on the fixed harness

**Date:** 2026-12-25 (UTC)
**Scope:** development walk-forward out-of-sample metrics only. Every input series was cut at
2024-12-31 23:59:59 UTC before use, so the locked 2025+ holdout was **not** re-opened.
**Harness:** `research/gate3/harness` after the three fixes (`3f17189` timestamps,
`5d50dee` walk-forward warmup, `b72d5a5` unstopped buy-and-hold).

## Method

- Same pre-declared configurations as `PLAN.md` and the A-trend runners:
  - **T09 BTC Donchian ensemble, Exness Standard Cent:** rolling walk-forward, `is=730/4380/17520`,
    `oos=step=365/2190/8760` for D1/H4/H1, warmup 130/350/400 bars, grids as in `run_t09_btc.py`,
    BTC swap markup 5% p.a., 365/2190/8760 bars per year.
  - **T01 baseline, D1, Exness Standard Cent:** 20 Cent symbols, data from 2009-01-01, development
    folds from 2011-01-01, `is=756`, `oos=step=252`, warmup 260 bars, `lookback=252`,
    `rebalance=21`, grid `stop_atr_mult=[1.5, 2.5]`.
- The fold schedule, in-sample selection (including Specialist A's rule that an in-sample
  configuration with zero trades scores -1e9) and the compounded stitching of OOS folds replicate
  `common.run_warmup_walk_forward`. Each window is run with the fixed harness warmup code
  (`apexbt.validation._run_window_with_warmup`), with the explicit warmup lengths above.
- Specialist A's workaround did not call T01 during warmup (`call_during_warmup=False`), while it
  did call T09 (`call_during_warmup=True`). The fixed harness always calls the strategy during
  warmup (signals discarded). T01 was therefore also re-run with the strategy not called during
  warmup, to separate that semantic difference from the bug fixes.

## Results (development walk-forward OOS, Exness Standard Cent)

| Run | Metric | Original (A-trend report) | Fixed harness | Match |
| --- | --- | ---: | ---: | --- |
| T09 D1 | Sharpe | 0.882 | 0.882 | yes |
| T09 D1 | Total return % / CAGR % | 22.24 / 4.10 | 22.24 / 4.10 | yes |
| T09 D1 | Max DD % / trades | 4.74 / 54 | 4.74 / 54 | yes |
| T09 H4 | Sharpe | 0.796 | 0.796 | yes |
| T09 H4 | Total return % / CAGR % | 24.50 / 4.48 | 24.50 / 4.48 | yes |
| T09 H4 | Max DD % / trades | 7.44 / 206 | 7.44 / 206 | yes |
| T09 H1 | Sharpe | 1.123 | 1.123 | yes |
| T09 H1 | Total return % / CAGR % | 59.95 / 9.85 | 59.95 / 9.85 | yes |
| T09 H1 | Max DD % / trades | 12.17 / 306 | 12.17 / 306 | yes |
| T01 D1 (harness default warmup) | Sharpe | 0.140 | 0.031 | no |
| T01 D1 (harness default warmup) | Total return % / CAGR % | 17.69 / 0.74 | -0.08 / 0.00 | no |
| T01 D1 (harness default warmup) | Max DD % / trades | 23.02 / 257 | 19.21 / 223 | no |
| T01 D1 (strategy not called during warmup) | Sharpe | 0.140 | 0.140 | yes |
| T01 D1 (strategy not called during warmup) | Total return % / CAGR % | 17.69 / 0.74 | 17.69 / 0.74 | yes |
| T01 D1 (strategy not called during warmup) | Max DD % / trades | 23.02 / 257 | 23.02 / 257 | yes |

For T09, all fold-level selected parameters, OOS trade counts and OOS Sharpes are identical to
`results/t09_btc.json` on all three timeframes.

## Interpretation

- **T09 BTC Donchian (Cent) is unchanged.** The headline development OOS results reproduce exactly
  on the fixed harness, which is expected: Specialist A had already normalised timestamps and
  supplied warmup, and T09 was called during warmup in the original runs. The verdict
  (MARGINAL on Cent) is unaffected. The holdout was not re-evaluated.
- **T01 D1 baseline changes only through the warmup semantics, not through a remaining bug.** With
  the original convention (strategy not called during warmup) the fixed harness reproduces the
  reported numbers exactly. With the harness default, the strategy is called on the 260 warmup
  bars, which shifts the phase of T01's 21-bar rebalance counter, and the in-sample selection of
  the stop multiplier changes in several folds. The result is still a weak baseline
  (Sharpe 0.031 vs 0.140), so the T01 verdict (FAIL, baseline only) is unaffected.
- Anyone comparing future runs with the Specialist A T01/T02 numbers should note this difference:
  the fixed harness warms stateful counters, the original T01/T02 workaround did not.

## Reproduction

The re-check driver lives outside the repository (scratch) and imports the committed A-trend
helpers; it writes no trials to the committed ledgers. Run it with the harness environment and
`APEX_DATA_ROOT` pointing at the Gate 3 data.
