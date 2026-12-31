# Trade-management evaluation: reconciliation of Study A and Study B

Status: research record, 2026-12-31. Nothing here enables trade management.
`trade_management_enabled` stays default `False` and `ExecutionInterlock` stays
hard-locked.

## 1. The two studies

| | Study A (committed, PRs #27 and #30) | Study B (local, never committed) |
|---|---|---|
| Location | `research/trade_management/`, `docs/research/trade-management-162-runner.md` | `/workspace/apex-tm/eval/` (plan, code, partial cache) |
| Pre-registration | Reconstructed on 2026-12-25 ~21:20 GMT from documented artefacts, because `design.md` was believed missing | `PLAN.md`, marked "PRE-REGISTERED BEFORE EXECUTION", file time 2026-12-25 17:57:43 GMT; now committed verbatim under `../preregistration/` together with `design.md` (17:50:39 GMT) |
| Candidates | The same 9 shadow candidates | The same 9 shadow candidates |
| Variants | 18: `baseline_off`, the 15 production `PolicyConfig.rules` types at documented defaults, `breakeven_nominal`, `swing_trail_structure` | 18: baseline, parameter grids for break-even, ATR trail, partial close, dynamic TP, and combinations (BE+trail, BE+partial, BE+trail+partial+time stop), plus one regime-aware policy |
| Rule implementation | Production `apex.trade_management` rules | Separate research engine `tm_engine.py` (not the production rules) |
| Simulator | Own bar-by-bar simulator in `research/trade_management/engine.py`; mid-style half-spread fills; fixed 0.10 lots; swap per calendar day held without weekday triple-swap | `apexbt.BacktestEngine` subclass with WP-07 corrected costs (bid basis for HistData, seven-day swap fix), 1% risk sizing on $500 |
| Validation | One split: in-sample before 2025-01-01, out-of-sample 2025+ (or 80/20). The 2025+ period had already been viewed in earlier phases | Development data only (<= 2024-12-31); 4 contiguous walk-forward OOS folds; 1.5x and 2.0x cost stress; 2025+ only as a consistency check |
| Multiple testing | DSR with `n_trials=18` per strategy; Bonferroni/BH across 17 variants | DSR at `N_tm=162` and at project total `42,014 + N_tm`; CSCV PBO |
| Real-data results | None found. PR #27 states real Exness progress 0/162; only synthetic smoke outputs exist on the box | Partial: 7 of 9 candidates cached (126 of 162 primary trials); `T09_BTC_H1_CENT` and `P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20` never finished; no final report written |

The two studies share the count 162 = 9 x 18 but are different experiments.
They are not interchangeable.

## 2. Which study is canonical, and why

**Canonical: the production rules of Study A, evaluated with the validation
protocol of Study B, on the corrected `apexbt` cost model.**

Reasons:

1. **The rules that could be enabled are the production rules.** Only Study A
   tests the implemented `apex.trade_management` rules. Study B's engine is a
   separate implementation, so its verdicts would not transfer directly to the
   code that would run.
2. **Study B's protocol is the stronger and the original one.** It matches
   `design.md` section 11: development data only, walk-forward with several
   folds, in-sample-only selection, cost stress, and 2025+ treated as
   contaminated. Study A's single split puts its out-of-sample block entirely
   in the already-viewed 2025+ period, so it is not independent evidence.
3. **Corrected costs.** Study B uses the WP-07 corrected cost model. Study A's
   simulator uses mid-style fills and simplified swaps. The canonical run uses
   `apexbt` with the production `ApexBtTradeManagementHook`, WP-07 corrections,
   and observed spreads where they exist.
4. **Fixed defaults need no selection.** Study A variants are single default
   configurations, so the 4 folds measure stability across periods rather than
   parameter selection. Study B's grid selection is not repeated here; its
   cached partial results are reported as supporting evidence only.

## 3. Trial accounting

| Item | Count |
|---|---:|
| Study A pre-registered cells | 162 |
| Study A real-data cells executed (found) | 0 |
| Study B pre-registered primary cells | 162 |
| Study B primary cells executed (cached, 7 candidates x 18) | 126 |
| Canonical primary cells (development, 1.0x costs) | 162 |
| Canonical cost-stress cells (development, 1.5x and 2.0x) | 324 |
| Canonical full-series cells (includes 2025+ consistency window) | 162 |
| Canonical simulations, gate3 prices | 648 |
| Canonical simulations, Exness prices (robustness) | see `results/exness/` |

Every canonical simulation is listed in the trial ledgers.

For the deflated Sharpe ratio the honest count treats both 162-run designs in
full, whether or not every cell was executed: **N = 324** trade-management
trials. A stricter figure adds the prior project ledger
(`research/gate3b/Z-audit/audit_btc.json`, `total_trials_all_incl_fixes` =
42,014): **N = 42,338**. Both are reported. Study A's `n_trials=18` is reported
for reference only and is not used for decisions.

The DSR variance of Sharpe across trials is the empirical variance across the
162 canonical development 1.0x cells (N=324 case). The project-wide case uses
the audited annualised cross-trial variance 1.7548 converted to daily units.

## 4. Canonical method (as run)

- Engine: `apexbt.BacktestEngine.run(..., trade_management_hook=...)` with
  `apex.trade_management.apexbt_adapter.ApexBtTradeManagementHook`, which runs
  the production rules and `ModificationRiskGate`. With the hook absent the
  engine path is unchanged, so `baseline_off` is the strategy with its initial
  stop only.
- Strategies, profiles, swaps and risk settings: the live shadow registry
  definitions used by Study B (1% risk per trade on $500).
- Costs: WP-07 bid basis for HistData symbols, Binance BTCUSD on mid/last-trade
  basis, seven-day swap fix. Spreads: HistData tick sidecar median where
  available (USDJPY M15; XAUUSD H1 aggregated to H4, 2015 to 2020-10), otherwise
  Exness recorded per-bar spread where positive (leading placeholder prefixes
  excluded), otherwise the documented `apexbt` default. Per-series provenance is
  stored in `results.json`. The Exness export comes from a Pro demo, whose
  spreads are tighter than Standard/Cent for gold, USDJPY and BTC.
- `fixed_trail` uses the Study A resolution: distance = 1.0 x the trade's
  initial stop distance (the builder default of 0.0 would be a no-op).
- Windows: development data < 2025-01-01. Metrics on each candidate's
  development OOS window (from its pre-registered OOS start) and on 4
  contiguous folds of that window. 2025+ is a consistency check only.
- Metrics: positions (partial-close legs merged by position id), net
  expectancy per position in USD and R, annualised Sharpe of daily equity
  returns, max drawdown, paired stationary-bootstrap 95% CI of the Sharpe
  difference vs baseline (1,000 resamples), CSCV PBO (10 blocks), DSR.
- Adoption screen: Study B PLAN.md section 6 criteria 1-4 (Sharpe >= baseline
  + 0.02; net expectancy > baseline; 1.5x-cost Sharpe above baseline's and
  above 0; max DD within max(1.10 x baseline, baseline + 0.50 pp)). Criterion 5
  (grid neighbours) does not apply to fixed defaults. In addition the paired
  CI must exclude zero and DSR at N=324 must be >= 0.95.

## 5. Results

See `RESULTS.md`.
