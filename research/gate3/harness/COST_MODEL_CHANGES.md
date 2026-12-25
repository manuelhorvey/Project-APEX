# Cost-model changes (audit fixes WP-07)

Audit reference: research finding RES-05 (cost model). All changes are **opt-in or
backward compatible**: the default `CostConfig` reproduces every previously published
result exactly (legacy "mid" price basis; the seven-day swap fix is the one change that
is on by default, see below).

## a. Price basis of the bars (`CostConfig.price_basis`, `price_basis_by_symbol`)

HistData bars are **bid** prices, but the engine treated them as mid prices.

| basis | long entry | short entry | long exit | short exit | long stop/target trigger | short stop/target trigger |
|---|---|---|---|---|---|---|
| `mid` (legacy default) | mid + s/2 | mid - s/2 | mid - s/2 | mid + s/2 | recorded bar | recorded bar |
| `bid` (HistData) | bid + s (ask) | bid | bid | bid + s (ask) | bid bar | ask = bid + s |
| `ask` | ask | ask - s (bid) | ask - s (bid) | ask | bid = ask - s | ask bar |

Slippage is added against the trade in every case, as before. With `bid`/`ask`, a stop or
target touched intrabar is filled at its level (plus slippage), because the level is
expressed on the side that triggers it; gaps through the level at the open fill at the
open on the closing side. Open positions are marked to market on their closing side
(shorts on the ask for bid bars).

The round-trip spread cost of a signal-to-signal trade is one spread under every basis, so
the change acts mainly through **stop/target trigger timing and levels** and through where
the stop sits relative to the entry fill.

Helpers: `histdata_cost_config()` returns a `CostConfig` with `price_basis="bid"`;
`with_price_basis(costs, basis, symbols=...)` sets it globally or per symbol (so BTCUSD
Binance bars, which are last-trade prices, can stay on `mid` while HistData symbols use
`bid`). The default stays `mid` so published results and the live/backtest parity tests
remain reproducible; research re-runs of HistData instruments should select `bid`.

## b. Seven-day swap (BTC)

BTCUSD trades seven days a week and is charged swap every calendar day, but the profile's
`SYMBOL_SWAP_ROLLOVER3DAYS = Friday` also tripled the Friday charge, i.e. 9 day-charges per
week (~28.6% overstatement of financing). `daily_swap_usd` now skips the triple-swap
multiplier for seven-day symbols. A symbol is seven-day when the profile says so
(`trades_7_days`), when observed sessions include Saturday bars, when its broker path is
`Crypto\...`, or when it is a BTC/ETH ticker. `CostConfig.seven_day_swap_symbols` overrides
the detection (`()` restores the legacy behaviour). FX, metals and energy keep their
Wednesday/Thursday/Friday triple day.

This fix is **on by default**, so BTC backtests re-run from now on differ slightly from
published numbers (see table). The live shadow engine calls the same `daily_swap_usd`.

## c. Live spreads and swaps

* `research/brokers/scripts/recapture_exness_pro_spreads.py` re-captures Exness Pro spreads
  (current and median/p90 of H1 bar spreads) and swaps through the read-only bridge,
  one request at a time, and refuses to write anything when the FX market is closed
  (exit code 3). Run on 2026-12-25 17:00 UTC (Christmas Day): "FX market closed ... reference
  tick is 1141.9 min old. Nothing written." No values were faked.
* **Scheduled note:** run it on a normal trading day, e.g. Tuesday 2026-12-29 to Thursday
  2026-12-31 between 08:00 and 16:00 UTC:
  `/workspace/mt5/bridge/.venv/bin/python research/brokers/scripts/recapture_exness_pro_spreads.py`.
  It writes `research/brokers/profiles/exness-pro-spreads-swaps-<date>.json`. The connected
  demo is a **Pro** account; Standard and Standard Cent live spreads/swaps are still
  unmeasured (they need those account types).
* `CostConfig.spread_source="median_live"` makes the cost model use the profile's
  `spread_observed_median_price` (median live H1 spread) when a bar has no spread and before
  falling back to the published typical spread / default table. A bar spread still wins.

## d. Development OOS re-run of the shadow candidates

Script: `research/live/scripts/rerun_cost_model_dev.py`; raw output:
`research/gate3/harness/cost_model_rerun_dev.json`. Development data only (through
2024-12-31); the 2025-2026 holdout was not evaluated. The baseline reproduces every
pre-registered development OOS Sharpe exactly. Sharpe bases are each candidate's own
(as in the forecast file).

| Candidate | Baseline SR | Bid basis SR | Swap fix SR | Corrected SR | Corrected + median live spread SR | Baseline -> corrected: return % / trades |
|---|---:|---:|---:|---:|---:|---|
| P1 NZDJPY SQZ H4 Std | 0.4679 | 0.4092 | 0.4679 | **0.4092** | 0.4092 | +30.93 -> +26.75 / 243 -> 242 |
| P1 XAUUSD T09 H4 Cent | 0.4722 | 0.4369 | 0.4722 | **0.4369** | 0.4369 | +100.57 -> +88.54 / 865 -> 866 |
| P2 BTCUSD ROC H4 Cent | 1.4109 | 1.4109 | 1.4446 | **1.4446** | 1.4446 | +144.57 -> +150.22 / 250 -> 250 |
| P3 BTCUSD VOLEXP H4 Cent | 1.8242 | 1.8242 | 1.8635 | **1.8635** | 1.8635 | +169.94 -> +176.15 / 65 -> 65 |
| P3 USDJPY London ORB M15 Cent (DST fix, 20d breaker) | 1.4791 | 1.5297 | 1.4791 | **1.5297** | 1.5297 | +174.00 -> +185.29 / 557 -> 570 |
| P3 USDJPY Asian ORB M15 Std | 0.7070 | 0.7072 | 0.7070 | **0.7072** | 0.7072 | +25.87 -> +25.69 / 464 -> 466 |
| Portfolio EQW M6 | 1.0655 | 1.0687 | 1.0993 | **1.1025** | 1.1025 | +161.07 -> +171.63 / 1050 -> 1051 |

("return %" is the change of the candidate's development OOS equity series from its first to
its last point, computed the same way for every variant.)

Effects:

* **Bid basis** lowers NZDJPY (-0.059 SR) and gold (-0.035 SR), leaves the USDJPY Asian
  breakout unchanged (+0.0002) and *raises* the USDJPY London breakout (+0.051). The London
  result moving up is not what a "more conservative" correction would suggest; it comes from
  the changed short entry/stop geometry and the 20-day breaker interacting with it (13 more
  trades). It is reported as-is.
* **Seven-day swap fix** improves the BTC candidates (+0.034 and +0.039 SR) and the
  portfolio (+0.034), which holds two BTC slots. FX/gold candidates are unaffected.
* **Median live spread** changes nothing for these candidates: they run on the Standard and
  Cent profiles, which have no live spread observations, and USDJPY/XAUUSD bars carry
  tick-derived spread sidecars that take priority anyway.
* No candidate changes sign or loses its development edge; the largest relative drop is
  NZDJPY (-12.5% of its Sharpe).

### Forecast bands

The pre-registered forecast bands were **not modified**. They were bootstrapped from the
legacy-cost development returns. Findings:

* NZDJPY and gold development performance is somewhat weaker under the bid basis, so their
  bands are mildly optimistic relative to the corrected cost model.
* BTC candidates and the portfolio are mildly pessimistic relative to the corrected swap.
* The live shadow engine still uses the legacy mid basis for its fills and stop checks (the
  default), and its parity tests pin it to the legacy backtest. Live MT5 bars are bid prices
  too, so the same short-stop bias exists in shadow fills. Aligning the live engine is a
  separate change because it alters the logged shadow behaviour.
