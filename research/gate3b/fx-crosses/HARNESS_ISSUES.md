# Project APEX Gate 3B — Harness Issues & Local Workarounds (FX Crosses: APEX-G3B-FXX)

Per `BRIEF.md`, no files inside `research/gate3/harness/` were modified. All handling lives locally inside `research/gate3b/fx-crosses/`.

---

## 1. `MISSING_FX_RATE` Skips for FX Crosses (Resolved Locally via Causal Conversion-Pair Loading)
- **Context:** In Gate 3 (Specialist D `HARNESS_ISSUES.md`, Issue #3), running FX crosses (e.g., `AUDCAD`) without their quote/profit-currency USD conversion pair in the loaded `data` dict caused `BrokerProfile.value_per_price_unit_per_lot_usd()` to raise `BrokerSpecError("Missing FX conversion rate from <CCY> to USD")` and skip orders with `SkipReason.MISSING_FX_RATE`.
- **Root Cause:** `BacktestEngine.run()` populates `fx_open` from the symbols present in `data`. For single-instrument FX cross backtests, passing only `{cross_sym: df_cross}` leaves `GBPUSD`, `USDJPY`, `USDCAD`, or `USDCHF` absent from `fx_open`.
- **Local Fix (`strategies.py` & `runner.py`):**
  1. Every single-cross backtest loads `{cross_sym: df_cross, conv_sym: df_conv}` into `BacktestEngine.run()` where `conv_sym` is the exact USD conversion pair for the cross's profit currency (`EURGBP→GBPUSD`, `*JPY→USDJPY`, `AUDCAD→USDCAD`, `GBPCHF→USDCHF`).
  2. `WarmupGatedStrategy` restricts the `history` dict passed to the inner strategy strictly to `{cross_sym: history[cross_sym]}`, ensuring the conversion pair is **never traded** while supplying causal bar-by-bar `fx_open` rates to the engine.
  3. **Verification:** Confirmed **0 `MISSING_FX_RATE` skips** across all 8 crosses, both Exness profiles, and all 4 timeframes (`D1, H4, H1, M15`), and verified bit-for-bit zero look-ahead via `apexbt.verify_no_lookahead()` across all 11 strategy variants.

---

## 2. Absence of Tick-Spread Sidecars for FX Crosses
- **Observation:** All 8 FX cross Parquet files have `spread = NaN` (`sp_nonnull = 0`), and both public Exness broker profiles have `spread_typical = None`.
- **Engine Behavior:** `apexbt.costs.effective_spread_price()` falls back to `CostConfig.default_spread_price_units` (the Gate 2 Specialist E spread table: 1.2–2.5 pips across the 8 crosses) plus `default_slippage_spread_frac = 0.15` per side.
- **Mitigation:** Per task mandate, every nominated candidate is stressed across **`1.0x`, `1.5x`, `2.0x`, and `2.5x`** spread multipliers (on both OOS and locked holdout) to guard against wider real-world spreads on Exness Standard Cent or during volatile sessions.

---

## 3. `AUDJPY` 2012 Data Gap
- **Observation:** `AUDJPY` contains ~4,407 D1 bars from 2009–2026 vs ~4,645 for other crosses (~238 D1 bars missing in 2012, documented in `data/QUALITY.md`).
- **Impact:** The 2012 gap sits inside the first IS warmup/training fold (`2009–2013`) and does **not** corrupt the 2013–2024 OOS folds or the 2025–2026 locked holdout. All causal indicators operate on bar counts without forward-filling synthetic prices.

---

## 4. `CARRY_3M_DIFF` Holdout Staleness for EUR/GBP Crosses
- **Observation:** In `CARRY_3M_DIFF.parquet`, FRED OECD 3M interbank rate series for EUR and GBP end `2026-01-01`, whereas JPY/AUD/NZD/CAD/CHF extend through `2026-11-01`.
- **Handling:** `FxxCarryTiltStrategy` enforces a strict 1-calendar-month lag (`date <= first_of_month(ts) - 1 month`) and forward-fills the last available lagged observation during `2026-02..2026-11` holdout months for `EURGBP`, `EURJPY`, `GBPJPY`, and `GBPCHF`.
