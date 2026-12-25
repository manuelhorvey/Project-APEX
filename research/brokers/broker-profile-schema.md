# Project APEX — Broker Profile Schema (draft, Gate 2 research)

Status: research specification only. Proposed input for a future ADR (see `architecture-proposal.md`).

## 1. Purpose

The owner decided APEX must be **broker-agnostic**: it must work with any MT5 broker. Instrument rules therefore come from a **broker profile**, ideally populated live from MT5, and every risk-sizing and feasibility decision is computed from that profile. Nothing in the strategy, risk or execution layers may hard-code a contract size, minimum lot, suffix or cost.

A profile has two layers:

1. **Account layer** — who the broker is, what account type, what currency the balance is displayed in, leverage and margin rules, commission model, symbol naming convention.
2. **Symbol layer** — one record per broker symbol, keyed by APEX's **canonical** instrument name, holding the MT5 `SymbolInfo*` fields needed for sizing, cost and session checks.

Two origins are allowed:

| `profile_origin` | Meaning | Trust |
|---|---|---|
| `mt5_live_snapshot` | Read from the connected terminal (`account_info()`, `symbol_info()`, `symbols_get()`) | Authoritative for sizing |
| `public_documentation_snapshot` | Typed from broker web pages (the three examples here) | Planning only; must be replaced or confirmed by a live snapshot before any order |

## 2. Account-level fields

| Field | Type | MT5 source | Notes |
|---|---|---|---|
| `broker` | string | `ACCOUNT_COMPANY` | e.g. "Exness" |
| `entity` | string/null | not in MT5; manual | Legal entity / regulator; changes leverage caps and instrument availability |
| `server` | string | `ACCOUNT_SERVER` | Distinguishes cent servers etc. |
| `account_type` | string | manual / inferred from suffix | standard, standard cent, raw, zero, pro … |
| `platform` | string | — | MT5 |
| `account_currency` | string | `ACCOUNT_CURRENCY` | May be a cent code: USC, EUC, GBC … |
| `account_currency_unit_factor` | number | derived | Units of `account_currency` per 1 unit of its base currency. 1 for USD/EUR…; 100 for cent currencies. Used only for reporting in base currency; all checks run in display currency so the factor cancels. |
| `balance`, `equity` | number | `ACCOUNT_BALANCE`, `ACCOUNT_EQUITY` | In display currency |
| `leverage` | number | `ACCOUNT_LEVERAGE` | Account leverage; symbol margin may differ |
| `margin_call_level_pct` | number | `ACCOUNT_MARGIN_SO_CALL` | |
| `stop_out_level_pct` | number | `ACCOUNT_MARGIN_SO_SO` | |
| `margin_so_mode` | enum | `ACCOUNT_MARGIN_SO_MODE` | Percent vs money |
| `margin_mode` | enum | `ACCOUNT_MARGIN_MODE` | Netting / hedging |
| `commission_model` | object | manual + deal history | `type`: none / per_lot_per_side / per_lot_round_turn / percent_notional; amounts per account type; per-symbol overrides allowed |
| `symbol_suffix` / `symbol_prefix` | string/null | discovered | e.g. `m`, `c`, `.a` |
| `trade_allowed` | bool | `ACCOUNT_TRADE_ALLOWED`, `ACCOUNT_TRADE_EXPERT` | |
| `snapshot_time_utc` | datetime | clock | Profiles go stale; record when read |

## 3. Symbol-level fields (mapped to MT5 names)

| Profile field (MT5 name) | MT5 constant | Use in APEX |
|---|---|---|
| `broker_symbol` | symbol name | Order routing |
| `canonical` | — (APEX) | Strategy/universe key |
| `offered` | symbol exists and `SYMBOL_TRADE_MODE` allows trading | Universe filter |
| `SYMBOL_TRADE_MODE` | trade mode | Disabled / close-only / long-only / full |
| `SYMBOL_TRADE_CONTRACT_SIZE` | contract size | Contract-form risk |
| `SYMBOL_VOLUME_MIN` | min volume | Feasibility floor |
| `SYMBOL_VOLUME_STEP` | volume step | Round down |
| `SYMBOL_VOLUME_MAX` | max volume | Cap |
| `SYMBOL_TRADE_TICK_SIZE` | tick size | Tick-form risk |
| `SYMBOL_TRADE_TICK_VALUE` | tick value in deposit currency | Tick-form risk (preferred live) |
| `SYMBOL_TRADE_TICK_VALUE_LOSS` / `_PROFIT` | asymmetric tick values | Use LOSS for stop risk |
| `SYMBOL_DIGITS`, `SYMBOL_POINT` | digits, point | Stops-level conversion (stops level is in points) |
| `SYMBOL_SPREAD`, `SYMBOL_SPREAD_FLOAT` | current spread, floating flag | Live cost estimate |
| `spread_typical_published` | — | Offline planning only |
| `SYMBOL_SWAP_LONG`, `SYMBOL_SWAP_SHORT`, `SYMBOL_SWAP_MODE` | swaps | Holding cost |
| `SYMBOL_SWAP_ROLLOVER3DAYS` | triple-swap weekday | Holding cost |
| `SYMBOL_TRADE_STOPS_LEVEL` | min SL/TP distance (points) | Stop validity |
| `SYMBOL_TRADE_FREEZE_LEVEL` | freeze distance (points) | Modification validity |
| `SYMBOL_CURRENCY_BASE`, `SYMBOL_CURRENCY_PROFIT`, `SYMBOL_CURRENCY_MARGIN` | currencies | Conversion, margin |
| `SYMBOL_TRADE_CALC_MODE` | calc mode | Detect non-standard P/L formulas |
| `SYMBOL_MARGIN_INITIAL`, margin rates | margin | Margin check |
| `sessions` | `SymbolInfoSessionTrade/Quote` | Trading hours, daily breaks |
| `SYMBOL_EXPIRATION_TIME` / futures flags | expiry | Rollover handling for futures-style CFDs |

Unknown values are stored as `null` with a note; they are never guessed. Derived values are listed in `derived_fields`.

## 4. Symbol normalisation

```
canonical_to_broker: { "EURUSD": "EURUSDm", "WTI": "USOILm", "BRENT": "UKOILm", "NATGAS": "XNGUSDm", ... }
broker_to_canonical: inverse map
resolution order:
  1. explicit map entry in the profile
  2. canonical name + profile suffix/prefix
  3. alias table (WTI: USOIL, XTIUSD, WTICOUSD, USOUSD; BRENT: UKOIL, XBRUSD, BCOUSD; NATGAS: XNGUSD, NGAS, NATGAS; gold: XAUUSD, GOLD; BTC: BTCUSD, BTCUSDT)
  4. scan symbols_get() and match after stripping known affixes
  5. unresolved -> instrument excluded and reported, never guessed
```

Canonical names used by APEX: EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD, the crosses, XAUUSD, XAGUSD, **WTI**, **BRENT**, **NATGAS**, BTCUSD.

Observed naming in the example profiles:

| Canonical | Exness Standard (MT5) | Exness Standard Cent (MT5) | IC Markets Standard |
|---|---|---|---|
| EURUSD | EURUSDm | EURUSDc | EURUSD |
| XAUUSD | XAUUSDm | XAUUSDc | XAUUSD |
| WTI | USOILm | USOILc | XTIUSD |
| BRENT | UKOILm | UKOILc | XBRUSD |
| NATGAS | XNGUSDm (suffix rule; confirm live) | not offered | XNGUSD |
| BTCUSD | BTCUSDm | BTCUSDc | BTCUSD |

## 5. Cent-account handling

- Balance, equity, margin and P/L are displayed in a cent currency (Exness: "if you deposit 5 USD, your account balance will appear 500 USC"). `account_currency_unit_factor = 100`.
- Exness Standard Cent: "1 cent lot = 1,000 USD = 0.01 standard lot"; cent symbols carry suffix `-c`. Published cent contract size: BTCUSDc = 0.01 BTC (vs 1 BTC).
- Two broker designs exist: (a) scaled contract size (Exness cent symbols are 1/100 of standard), (b) unchanged contract size with P/L booked in cents (reported by a secondary comparison for another broker's cent account). **APEX must not assume either.** Live `SYMBOL_TRADE_TICK_VALUE` is in the deposit currency, so the tick form is correct for both designs; the contract form must be checked against tick value at profile load.
- Risk budget = 1% of equity **in display currency** (50,000 USC → 500 USC = $5). Never compare a cent-denominated risk with a dollar budget or vice versa.
- Report both display-currency and base-currency figures.

## 6. Validation at load

1. Required sizing fields present: (`tick_size`, `tick_value`) or (`contract_size`, profit currency, conversion path); plus `volume_min`, `volume_step`.
2. Consistency: `tick_value ≈ tick_size × contract_size × conv(profit→deposit)` within tolerance; mismatch flags non-standard calc mode or cent handling.
3. `volume_min` multiple of `volume_step`; `volume_max ≥ volume_min`.
4. Every canonical instrument resolves or is marked unavailable.
5. Snapshot age within limit; otherwise refresh.

## 7. Examples

- `profiles/exness-standard.json`
- `profiles/exness-standard-cent.json` and `profiles/exness-standard-cent.yaml`
- `profiles/icmarkets-standard.json`

All three are `public_documentation_snapshot` profiles built by `build_profiles.py`. Source keys inside them resolve in their `sources` object.
