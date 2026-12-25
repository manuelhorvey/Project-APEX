# Holdout nomination rule (written 2026-12-25 ~13:45 UTC, BEFORE any holdout evaluation in this folder)

Continuation of PLAN.md. Development walk-forward results (15% financing) only are used.

1. Unit of nomination: profile x horizon, horizon = swing {D1, H4} or intraday {H1, M15}. Max 2 nominations per unit.
2. Eligible family x timeframe cells: stitched OOS Sharpe > 0.3, net return > 0, >= 10 trades.
   Skip rate = skipped / (skipped + trades). Cells with skip rate >= 50% are NOT eligible for nomination
   (the account cannot implement them; PLAN admit rule requires skip rate < 50%), but are reported.
3. Rank eligible cells by stitched OOS Sharpe; take the top 2.
4. Fixed config for a nominated family = the modal in-sample-selected config across the 5 development folds
   (tie -> the one selected in the latest fold among the tied). This is the config the walk-forward would carry forward.
5. Each nominated fixed config is run on the holdout 2025-01-01 -> end ONCE at 1.0x costs, plus the pre-declared
   cost stress 1.5x / 2.0x and financing 5% / 25% (stress variants of the same single evaluation, not re-selection).
6. Verdicts follow PLAN.md rules. Skip rate >= 50% => NO TRADE (not implementable on that account).
