# ADR-0012: Minimum-Lot Risk Exception (Hard 3.5% Cap, Max 1 Concurrent)

- **Status:** Accepted (Owner Ruling, 2026-12-31 09:22 GMT)
- **Date:** 2026-12-31
- **Amends:** [Project Charter](../project-charter.md), [ADR-0008](0008-restore-hard-rolling-drawdown-halts.md), [ADR-0010](0010-capital-aware-sizing-and-equity-tiers.md)

## Context

On the live Exness Pro demo account (`436921728`, raised to **USD 504.31** on 2026-12-31 at 09:18 GMT), the standard 1% per-trade risk budget is **USD 5.04**. At broker minimum lot (`0.01`), 30 of 41 symbols fit an H4 swing stop within 1%, while certain larger-contract swing setups (notably `XAUUSD` H4 at ~3.4% of equity) slightly exceed 1% at `0.01` lots and others (such as oil D1 at ~4.6%–5.2%) materially exceed it.

On **2026-12-31 at 09:22 GMT**, the project owner explicitly approved a bounded **minimum-lot risk exception** (confirmed "Sure") so a single swing/intraday minimum-lot trade can be admitted when its stop risk lies between 1.0% and 3.5% of equity, without weakening hard drawdown halts or enabling scalping.

## Decision

1. **Per-trade minimum-lot exception cap:** A non-scalping trade may be sized at **exactly the broker `min_lot`** even when that risks more than 1.0% of equity, strictly capped at **`risk.min_lot_exception_max_risk_pct = 3.5`** (hard charter ceiling; configuration may tighten or set `0.0` to disable, never loosen above `3.5`). If the minimum lot risks more than 3.5% of equity, the trade is skipped (`MIN_LOT_EXCEEDS_BUDGET` in `IndependentRiskAuthority` / `MIN_LOT_EXCEEDS_RISK` in `size_position_from_equity`).
2. **Account-wide concurrency cap of 1:** At most **one** minimum-lot exception position (`risk.min_lot_exception_max_concurrent = 1`, hard ceiling `1`, `0` disables) may be open at a time across the entire account. Open exception positions are counted statelessly from live broker/portfolio positions whose stop-loss risk exceeds `max_risk_per_trade_pct`. Any second exception intent while one is open is rejected with `MIN_LOT_EXCEPTION_LIMIT_REACHED`.
3. **Aggregate open risk rule:**
   - The exception trade counts **fully** toward aggregate open risk.
   - Standard trades (`<= 1.0%`) remain subject to the standard **2.0%** aggregate open risk cap (`max_aggregate_risk_pct`). Because an open exception trade (e.g. 3.4%) counts fully toward open risk, it blocks additional standard trades while total open risk is `>= 2.0%`.
   - To admit that single exception trade alongside at most 1.0% of normal open risk, the aggregate check for admitting the exception trade itself uses `max(max_aggregate_risk_pct, min_lot_exception_max_risk_pct + max_risk_per_trade_pct)` — i.e., **`max(2.0%, exception_risk + other_open_risk <= 4.5%)`**.
   - For that single approved exception trade only, the per-currency and per-correlation-group exposure checks use `max(configured_cap, min_lot_exception_max_risk_pct)` so a standalone 3.4% exception trade is not falsely rejected by the 1.5% currency/group default while still capping combined same-currency/group exposure at 3.5%.
4. **Unchanged limits & scalping exclusion:**
   - Every other trade remains capped at **1.0%** of equity.
   - Hard drawdown halts are **unchanged**: daily **2.5%**, rolling 5-day **4.0%**, rolling 20-day **6.0%** (`rolling_drawdown_action = "hard"`).
   - The exception **never applies to scalping**: `IndependentRiskAuthority` rejects exception use for `horizon:SCALPING` / `SCALP_*` intents, `charter_risk_limits()` sets `min_lot_exception_max_risk_pct=0.0` and `min_lot_exception_max_concurrent=0`, and `size_position_from_equity()` defaults `allow_min_lot_exception=False`. Scalping also remains vetoed by the evidence registry (0/85 pairs approved, PR #57).

## Verification Examples (USD 504.31 Exness Pro)

- `XAUUSD` H4 setup with `0.01` lot risk ≈ **3.4%** (USD 17.15): **APPROVED** (`APPROVED_MIN_LOT_EXCEPTION`, `0.01` lots).
- Oil (`USOIL` / `UKOIL`) D1 setup with `0.01` lot risk ≈ **4.6%–5.2%** (USD 23.20–26.22): **REJECTED** (`MIN_LOT_EXCEEDS_BUDGET` / `MIN_LOT_EXCEEDS_RISK`).
- Second exception intent while `XAUUSD` H4 exception is open: **REJECTED** (`MIN_LOT_EXCEPTION_LIMIT_REACHED`).
