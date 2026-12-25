# Project APEX — Broker-agnostic feasibility method (draft, Gate 2)

Research specification only. Implemented reproducibly by `scripts/feasibility.py`.

## 1. Inputs (all from the broker profile + market data)

| Symbol | Meaning | Source |
|---|---|---|
| `E` | equity in the account **display** currency | MT5 `ACCOUNT_EQUITY` (USC on cent accounts) |
| `r` | risk fraction per trade (owner rule 0.01) | APEX config |
| `B = r × E` | risk budget, display currency | computed |
| `ATR` | volatility measure in price units (here D1 ATR14) | market data |
| `k` | stop multiple (0.5, 1.0, 1.5 tested) | strategy |
| `d = k × ATR` | stop distance in price units | computed |
| `tick_size` | `SYMBOL_TRADE_TICK_SIZE` | profile |
| `tick_value` | `SYMBOL_TRADE_TICK_VALUE_LOSS` (deposit/display currency) per lot | profile |
| `contract_size` | `SYMBOL_TRADE_CONTRACT_SIZE` | profile |
| `Vmin, Vstep, Vmax` | `SYMBOL_VOLUME_MIN/STEP/MAX` | profile |
| `conv` | profit currency → display currency | live tick value already includes it; offline from FX rates |
| `stops_level` | `SYMBOL_TRADE_STOPS_LEVEL` in points; `point = 10^-digits` | profile |

## 2. Minimum risk at the minimum lot

Tick form (preferred, broker-agnostic, handles cent accounts automatically):

```
risk_min(d) = (d / tick_size) × tick_value_loss × Vmin
```

Contract form (equivalent when tick_value = tick_size × contract_size × conv; used offline because public pages do not publish tick values):

```
risk_min(d) = d × contract_size × Vmin × conv
```

Round-trip costs at the minimum lot, display currency:

```
cost_min = spread_price × (tick_value / tick_size) × Vmin + commission_round_trip_per_lot × Vmin
         (+ expected slippage; swap if the holding period crosses rollover)
```

## 3. Feasibility rule

```
tradeable(instrument, d) =
      offered
  AND risk_min(d) + cost_min ≤ B
  AND d ≥ stops_level × point
```

If `stops_level` or `digits` is unknown, the stops check is reported as UNKNOWN rather than passed silently.

## 4. Position sizing

```
loss_per_lot = d × (tick_value_loss / tick_size) + cost_per_lot
V_raw  = B / loss_per_lot
V      = floor(V_raw / Vstep) × Vstep          # always round DOWN
V      = min(V, Vmax)
if V < Vmin: SKIP the trade (never round up to Vmin)
```

Rounding down guarantees realised risk ≤ B. The feasibility rule in section 3 is exactly the condition "V ≥ Vmin".

## 5. Cent accounts

Run everything in display currency. On Exness Standard Cent, $500 appears as 50,000 USC, so B = 500 USC. Cent symbols have contract sizes 1/100 of standard (Exness), so `risk_min` in USC equals the standard-account dollar risk; divided by 100 it is 1/100 of the standard dollar risk. Because budget and risk share the unit, the pass/fail result is unit-invariant. The failure mode to guard against is mixing units (e.g. reading 50,000 USC as $50,000).

## 6. Worked examples (D1 ATR14, $500 account, B = $5)

Data: Yahoo daily bars, ATR14 = mean of last 14 true ranges (see feasibility.md for dates).

**A. Exness Standard, EURUSD (EURUSDm), k = 1.0**
- ATR = 0.006731; d = 0.006731
- contract 100,000; Vmin 0.01; conv = 1 (USD profit, USD account)
- risk_min = 0.006731 × 100,000 × 0.01 = **$6.73** > $5 → **NOT tradeable**
- k = 0.5: d = 0.0033655 → $3.37 ≤ $5 → tradeable (gross)
- sizing at k = 1: V_raw = 5 / (0.006731 × 100,000) = 0.00743 → below 0.01 → SKIP

**B. Exness Standard, USDJPY (USDJPYm), k = 1.0**
- ATR = 0.68936 JPY; conv = 1/161.8 = 0.0061805 USD per JPY
- risk_min = 0.68936 × 100,000 × 0.01 × 0.0061805 = **$4.26** ≤ $5 → tradeable (gross)
- V_raw = 5 / 426.06 = 0.01174 → rounds down to 0.01 if step is 0.01

**C. Exness Standard Cent, XAUUSD (XAUUSDc), k = 1.5**
- ATR = 89.771 USD; d = 134.657
- cent contract 1 oz per cent lot (secondary source, consistent with 0.01 × 100 oz); Vmin 0.01 → 0.01 oz at minimum
- display currency USC: risk_min = 134.657 × 1 × 0.01 × 100 = 134.66 USC = **$1.35**
- B = 1% × 50,000 USC = 500 USC = $5 → **tradeable**
- V_raw = 500 / (134.657 × 1 × 100) = 0.0371 cent lots → 0.03 if step 0.01

**D. IC Markets Standard, WTI (XTIUSD), k = 1.0**
- ATR = 2.77786; contract 100 bbl; Vmin 0.5 → 50 bbl minimum
- risk_min = 2.77786 × 100 × 0.5 = **$138.89** → NOT tradeable
- with published average spread 0.034: +0.034 × 50 = $1.70 → $140.59

**E. Exness Standard, WTI (USOILm), k = 1.0**
- contract 1,000 BBL; Vmin 0.01 → 10 bbl minimum
- risk_min = 2.77786 × 1,000 × 0.01 = **$27.78** → NOT tradeable (better than IC, still far above $5)

## 7. Caveats

- ATR is a point-in-time value; feasibility changes with volatility (see sensitivity in feasibility.md).
- Stops can be exceeded by gaps and slippage; passing the test does not bound realised loss.
- Metals and energy ATRs come from futures proxies (GC, SI, CL, BZ, NG), not broker CFD prices.
- Public-documentation profiles are planning snapshots; live SymbolInfo must confirm them.
