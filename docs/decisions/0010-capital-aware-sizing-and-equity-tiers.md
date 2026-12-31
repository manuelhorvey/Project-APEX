# ADR-0010: Capital-Aware Position Sizing and Equity-Tier Horizon Policy

- **Status:** Accepted
- **Date:** 2026-12-31
- **Authors:** Project APEX Engineering

## Context

The user requires Project APEX to grow small accounts (e.g., $50–$55 on Exness Pro
demo account `436921728`, currently $54.31 with Exness "unlimited" leverage
`2,000,000,000`) while strictly preserving the 1% per-trade charter risk limit and
unlocking swing horizons (D1/H4) as capital grows.

Live Exness Pro contract specs captured from `Exness-MT5Trial9` on 2026-12-31 show:
- At **$50 ($0.50 risk budget)** on Exness Pro, only **7 / 41** symbols fit a 0.01-lot
  M15 scalping stop (`1.2 * ATR_M15`), and **0 / 41** fit an H4 swing stop (`1.5 * ATR_H4`).
- At **$54.31 ($0.5431 risk budget)** on Exness Pro, **9 / 41** symbols fit M15 scalping
  (`AUDCAD`, `AUDNZD`, `CADCHF`, `CADJPY`, `EURCHF`, `EURGBP`, `NZDCAD`, `NZDCHF`,
  `USDJPY`), and **0 / 41** fit H4 swing.
- At **$250 ($2.50 risk budget)** on Exness Pro, H4 swing becomes feasible on tight FX
  pairs (`EURGBP` $171, `USDJPY` $219, `AUDUSD` $233, `NZDUSD` $239) alongside M15
  scalping on `EURUSD` ($82), `GBPUSD` ($103), `BTCUSD` ($237), and US indices.
- At **$1,000 ($10.00 risk budget)** on Exness Pro, `XAUUSD` M15 scalping ($832) and
  broad FX/index H4 swing books become feasible.
- By contrast, on **Exness Standard Cent** (1/100 lot scale), **$50** makes **41 / 41**
  symbols feasible for M15 scalping and **40 / 41** for H4 swing (recommendation only;
  Pro demo `436921728` remains the active target account).

## Decision

1. **Pure Equity-Based Sizing:** `size_position_from_equity()` computes lot size from
   live equity, stop distance, broker `tick_size`, `tick_value_usd`, `min_lot`,
   `lot_step`, and `AccountType.contract_scale` (1.0 for Standard/Pro; 0.01 for
   Standard Cent). Leverage (including Exness `2,000,000,000` unlimited leverage) and
   free margin are **never** used as a risk cap.
2. **Fail-Closed Min-Lot Feasibility:** If `min_lot` risks more than 1.0% of equity,
   the trade is skipped with `MIN_LOT_EXCEEDS_RISK`. Lots are always rounded DOWN to
   `lot_step`; risk per trade never exceeds 1.0%, with zero martingale or recovery sizing.
3. **Per-Symbol Tradability Filtering:** `filter_tradable_symbols()` and `PulseScanner`
   exclude infeasible symbols before generating setups.
4. **Monotonic Equity-Tier Horizon Policy with Hysteresis:**
   - **Pro / Standard:** `MICRO` (<$250: `SCALPING` + `INTRADAY`), `GROWTH` (promote
     ≥$250 / demote <$200: unlocks `SWING`), `FULL_MULTI_HORIZON` (promote ≥$1,000 /
     demote <$850: full multi-asset multi-horizon).
   - **Standard Cent:** scaled thresholds (`GROWTH` $25/$20, `FULL` $50/$40).

## Consequences

- Small Pro accounts ($50–$54) safely trade only feasible symbols without ever breaching
  the 1% risk limit.
- Hysteresis prevents horizon flapping when equity oscillates around a tier boundary.
