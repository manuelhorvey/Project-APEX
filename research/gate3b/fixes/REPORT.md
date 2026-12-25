# Gate 3B audit fixes: development-only re-run

**Scope.** Fixes for the two code bugs found by the Gate 3B independent audit, plus the new
rolling multi-day drawdown circuit breaker in `apexbt`. **Development data only (through
2024-12-31). The 2025–2026 holdout was not evaluated again.** No live trading and no broker
connections were used.

**Code.**
- Metals: `fixes/metals/strategies.py` is a copy of `metals/strategies.py` with `GSRFilteredStrategy`
  fixed. The originals are untouched. Unit tests: `fixes/metals/test_gsr_filter_state.py` (4 pass).
- FX majors: `fixes/fx-majors/strategies.py` is a copy of `fx-majors/code/strategies.py` with
  `FX_SessionORB` made DST-aware. Unit tests: `fixes/fx-majors/test_session_dst.py` (8 pass).
- Breaker: `apexbt` on branch `fix/audit-findings`.
- Re-run: `fixes/rerun_dev.py`, results in `fixes/results_dev_rerun.json`, 60 trials logged in
  `fixes/trials_fixes.jsonl`.

## 1. What was fixed

### 1a. Metals `GSRFilteredStrategy` shadow-state desync
The wrapper called `inner.generate_signals()` and only afterwards dropped entries the gold/silver
filter blocked. By then the inner strategy had already recorded the entry in its own shadow
position and trailing state. A blocked entry left a phantom position, which suppressed later valid
entries, and a blocked reversal left the inner state out of step with the position the engine
still held.

**Fix:** snapshot the inner strategy's state before calling it. If any entry it emitted is blocked,
restore the snapshot, so the inner state still matches what the engine actually holds. Allowed
entries and exits behave exactly as before. A blocked reversal is dropped, so the prior position
stays open, both in the engine and in the inner state. (The auditor's own diagnostic fix instead
closed the prior position on a blocked reversal. The two fixes therefore need not give identical
numbers.)

The unit test drives the wrapper bar by bar. With the original wrapper, a blocked long at bar 19
leaves the inner shadow position at +1 although nothing was emitted, and the inner strategy later
emits an exit for that phantom trade. With the fix, the inner shadow position always equals the
position implied by the emitted signals. In the engine, the original wrapper takes 0 trades on the
test scenario and the fixed wrapper takes the trades that become valid once the filter agrees.

### 1b. USDJPY session ORB daylight-saving bug
`FX_SessionORB` compared the UTC hour of each bar (UTC bar open) with fixed UTC hours. The
"London" range 07:00–08:00 UTC is 08:00–09:00 London only during BST. In winter (GMT) it is
07:00–08:00 London, the hour before the open.

**Fix:** session windows are defined on a local clock and bar timestamps are converted with
`zoneinfo`:
- `ORB_LONDON` uses `Europe/London`.
- `ORB_NY` uses `America/New_York`.
- `ORB_ASIAN` stays on UTC. Its range is the Tokyo session, and Japan has no DST.

The pre-declared hour parameters are unchanged. They were UTC hours that matched the local session
in summer, so they are mapped to local hours with the summer offset: London range 08:00–09:00
local, entry until 13:00 local, flat from 18:00 local; NY range 08:00–09:00 local for the
12–13 UTC variant. The day key is the session-local calendar date.

Tests cover summer, winter, the UK spring and autumn clock changes, and the weeks when the US and
UK are on different offsets. They check that the fixed London range is always 08:00–08:45 London,
that the fixed version matches the original during BST, and that the Asian range is unchanged.

**Asian ORB and DST.** The Asian range (00:00–06:00 UTC) does not move with DST. Its entry window
runs from 06:00 UTC until 11:00 UTC and it goes flat at 17:00 UTC, and those cut-offs were kept on
UTC. The audit called this strategy immune to London DST. As a result the fixed copy reproduces the
Asian results exactly.

## 2. Rolling drawdown breaker used here
The 20-day breaker is `rolling_dd_windows=(RollingDrawdownWindow(20, 0.06),)`, entries halted only
(no flattening). It is the proposed default, pending owner approval. In the metals protocol each
walk-forward block is a separate engine run that starts at $500, so the breaker's rolling peak
resets at each block boundary.

## 3. Evaluation protocol
The original agents' development protocols and configs were reused, so the "original / breaker off"
rows reproduce their published numbers exactly:
- **Metals:** XAUUSD Cent H4 `T01_lb30_atr_trail` (lookback 30, ATR trail, stop 2.0×ATR) with
  `metal_agree`. Block walk-forward from `metals/run_discovery.py`: 1512-bar blocks, the first 2
  blocks in-sample, OOS blocks stitched, OOS from 2011-06-17 to 2024-12-31.
- **FX majors:** USDJPY M15 `ORBLON_7_8_time_stop` and `ORBASIA_0_6_time_stop`, Cent and Standard.
  Continuous run from 300 bars before the first walk-forward OOS start (2021-12-10), with metrics on
  bars from 2021-12-10 to 2024-12-31, as in `runner_m15.py`.
- Costs at 1.0x, 1.5x and 2.0x.
- Rolling 5d/20d DD is the maximum drawdown from the peak within a trailing calendar window of 5 or
  20 days, on daily closing equity.

The original rows match the published results: gold 0.571 / 706 trades / DD 18.75%; London Cent
1.283 / 724; London Standard 1.2745 / 711; Asian Cent 0.4769 / 583; Asian Standard 0.707 / 464.

## 4. Before/after highlights (development OOS, 1.0x costs unless stated)

| Cell | Version / breaker | OOS Sharpe | CAGR | Max DD | Roll 5d / 20d DD | Trades | Long PnL / Short PnL | BST PnL / GMT PnL |
|---|---|---|---|---|---|---|---|---|
| XAUUSD Cent H4 metal_agree | original / off | +0.57 | 5.8% | 18.8% | 5.5% / 8.0% | 706 | +261 / +163 | – |
| | **fixed / off** | **+0.52** | 5.8% | **31.8%** | 5.5% / 11.8% | 993 | +342 / +43 | – |
| | fixed / 20d | +0.62 | 7.1% | 29.5% | 5.5% / 6.7% | 961 | +362 / +107 | – |
| | fixed / off, 2.0x | +0.40 | 4.2% | 33.7% | 5.3% / 11.7% | 993 | +278 / −8 | – |
| USDJPY Cent M15 London | original / off | +1.28 | 37.0% | 38.8% | 5.3% / 12.6% | 724 | +649 / +123 | +707 / +65 |
| | **DST-fixed / off** | **+1.45** | 42.7% | **28.4%** | 5.3% / 12.6% | 702 | +755 / +185 | +771 / +170 |
| | DST-fixed / 20d | +1.48 | 39.7% | **20.6%** | 4.0% / 6.6% | 557 | +624 / +228 | +722 / +130 |
| | DST-fixed / 20d, 2.0x | +1.08 | 25.3% | 22.1% | 3.9% / 6.5% | 571 | +387 / +90 | +472 / +4 |
| USDJPY Standard M15 London | original / off | +1.27 | 31.1% | 35.3% | 3.7% / 10.6% | 711 | +525 / +93 | +563 / +55 |
| | **DST-fixed / off** | **+1.36** | 32.9% | **25.8%** | 4.2% / 11.2% | 682 | +571 / +97 | +565 / +103 |
| | DST-fixed / 20d | +1.37 | 32.3% | **20.9%** | 4.1% / 6.3% | 591 | +506 / +145 | +630 / +20 |
| USDJPY Cent M15 Asian | original = fixed / off | +0.48 | 6.4% | 18.5% | 4.2% / 7.5% | 583 | +151 / −50 | −18 / +118 |
| | fixed / 20d | +0.37 | 4.6% | 17.5% | 4.2% / 6.6% | 550 | +105 / −33 | −33 / +104 |
| USDJPY Standard M15 Asian | original = fixed / off | +0.71 | 7.9% | 12.5% | 3.7% / 5.6% | 464 | +137 / −10 | +31 / +97 |
| | fixed / 20d | +0.71 | 7.9% | 12.5% | 3.7% / 5.6% | 464 | +137 / −10 | +31 / +97 |

### Gold (fixed filter)
- The fix confirms the audit's direction. Sharpe falls from 0.57 to 0.52, trades rise from 706 to
  993, max DD rises from 18.8% to 31.8%, and the short leg shrinks from +163 to +43 USD. At 2.0x
  costs the short leg is negative (−8 USD).
- Under the agent's block walk-forward the drop is smaller than in the auditor's continuous re-run
  (0.479 → 0.351, DD 33.5%). The direction and the drawdown problem are the same.
- The 20-day breaker helps: Sharpe 0.62, CAGR 7.1%, rolling 20d DD 6.7%. Max DD stays about 30%,
  because halting entries does not close open positions and gold's 2012–2013 and 2018 declines hit
  open trades.
- Max DD of about 30% is well above the 20% ceiling used in the verdict criteria.

### USDJPY London ORB (DST-fixed)
- The DST fix improves development OOS on both accounts. Cent: Sharpe 1.28 → 1.45, max DD
  38.8% → 28.4%. Standard: 1.27 → 1.36, DD 35.3% → 25.8%.
- The winter problem shrinks but does not disappear. Cent GMT PnL rises from +65 to +170 USD, but
  BST still contributes about 82% of net PnL (+771 of +941).
- Concentration in 2024 remains: +749 of about +941 USD net (about 80%). 2021 is negative.
- The 20-day breaker cuts max DD to 20.6% (Cent) and 20.9% (Standard), just above the 20% ceiling,
  and cuts rolling 20d DD from about 12.6% to 6.6%. It removes trades, including 2022, which turns
  slightly negative (−2 USD Cent).
- These are fixed-spec development OOS numbers. The fx-majors nomination pool had selection-level
  look-ahead, as the audit noted.

### USDJPY Asian ORB
- Unchanged by the DST fix, as expected.
- On Cent the short leg loses (−50 USD) and the 20-day breaker lowers Sharpe from 0.48 to 0.37.
- On Standard, Sharpe is 0.71 with DD 12.5%, but 119 entries are skipped for
  `MIN_LOT_EXCEEDS_BUDGET`. The breaker trips but blocks no entries.

## 5. Do the fixed strategies still deserve shadow testing?
- **XAUUSD Cent H4 T01 + metal_agree (fixed): no, not ahead of the plain gold Donchian.** The fixed
  version is profitable and survives 2x costs (Sharpe 0.40), but its max DD of about 30% breaks the
  20% ceiling, and the short leg is weak. The audit's clean runner-up, XAUUSD Cent H4
  `T09_20_10_atr_trail`, remains the better gold candidate for shadow testing.
- **USDJPY Cent M15 London ORB (DST-fixed): still only "under investigation".** It is a reasonable
  low-priority shadow candidate only together with the 20-day breaker, which brings DD to about
  20.6%. The BST and 2024 concentration is still severe, and nothing is significant after the
  multiple-testing correction. If it is shadowed, pre-register the DST-fixed version with the
  breaker, and judge it on winter (GMT) months as well.
- **USDJPY Standard M15 London ORB (DST-fixed):** same conclusion as Cent, slightly weaker.
- **USDJPY Asian ORB:** unchanged. Standard is the better of the two (DD 12.5%) but loses entries to
  min-lot skips. It remains optional and low priority.

None of these results changes the audit's conclusion that no strategy is statistically validated on
historical data. Live shadow forward testing remains the decisive evidence.

## Appendix: full tables (generated from `results_dev_rerun.json`)

### XAUUSD Cent H4 `T01_lb30_atr_trail__GSR_metal_agree`

| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD | Trades | Long (n / PnL) | Short (n / PnL) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | 1.0x | +0.57 | 5.8% | 125.2% | 18.8% | 5.5% | 8.0% | 706 | 349 / +261.48 | 357 / +162.56 |
| original | off | 1.5x | +0.52 | 5.1% | 104.8% | 20.2% | 5.4% | 7.9% | 707 | 349 / +240.48 | 358 / +134.29 |
| original | off | 2.0x | +0.45 | 4.3% | 84.1% | 20.6% | 5.3% | 7.9% | 709 | 351 / +212.17 | 358 / +107.81 |
| original | 20d 6% | 1.0x | +0.60 | 6.2% | 137.0% | 18.8% | 5.5% | 6.7% | 700 | 345 / +280.58 | 355 / +170.64 |
| original | 20d 6% | 1.5x | +0.54 | 5.4% | 113.2% | 20.2% | 5.4% | 6.7% | 702 | 346 / +255.26 | 356 / +140.67 |
| original | 20d 6% | 2.0x | +0.48 | 4.7% | 92.4% | 20.6% | 5.3% | 6.8% | 704 | 348 / +229.09 | 356 / +114.15 |
| fixed | off | 1.0x | +0.52 | 5.8% | 125.1% | 31.8% | 5.5% | 11.8% | 993 | 498 / +341.74 | 495 / +43.18 |
| fixed | off | 1.5x | +0.47 | 5.1% | 102.5% | 32.7% | 5.4% | 11.8% | 993 | 498 / +310.73 | 495 / +20.55 |
| fixed | off | 2.0x | +0.40 | 4.2% | 79.2% | 33.7% | 5.3% | 11.7% | 993 | 498 / +277.52 | 495 / -8.12 |
| fixed | 20d 6% | 1.0x | +0.62 | 7.1% | 167.0% | 29.5% | 5.5% | 6.7% | 961 | 484 / +362.04 | 477 / +106.86 |
| fixed | 20d 6% | 1.5x | +0.57 | 6.4% | 141.9% | 30.3% | 5.4% | 6.7% | 961 | 484 / +333.35 | 477 / +84.69 |
| fixed | 20d 6% | 2.0x | +0.50 | 5.4% | 112.3% | 31.4% | 5.3% | 6.6% | 961 | 484 / +296.89 | 477 / +54.07 |

Net PnL by entry year (USD, 1.0x costs):

| Version | Breaker | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | +63.4 | +13.9 | +30.2 | +23.9 | +18.0 | +63.5 | +57.1 | -24.9 | -5.7 | +16.9 | +34.2 | +15.3 | +54.8 | +63.3 |
| original | 20d 6% | +63.4 | +14.1 | +37.6 | +23.4 | +22.9 | +63.2 | +57.1 | -24.9 | -5.7 | +22.0 | +34.2 | +15.3 | +65.1 | +63.3 |
| fixed | off | +104.5 | -38.8 | +41.1 | +24.6 | +2.3 | +42.1 | +95.9 | -91.8 | -12.3 | +10.8 | +54.2 | +72.4 | +30.4 | +49.6 |
| fixed | 20d 6% | +104.5 | -39.3 | +43.6 | +28.9 | +9.2 | +43.4 | +101.8 | -83.5 | -6.4 | +19.2 | +52.9 | +72.4 | +72.7 | +49.6 |

### USDJPY exness-standard-cent M15 `ORBLON_7_8_time_stop`

| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD | Trades | Long (n / PnL) | Short (n / PnL) | BST (n / PnL) | GMT (n / PnL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | 1.0x | +1.28 | 37.0% | 158.3% | 38.8% | 5.3% | 12.6% | 724 | 406 / +649.31 | 318 / +122.71 | 401 / +707.08 | 323 / +64.95 |
| original | off | 1.5x | +0.93 | 23.4% | 88.8% | 41.4% | 5.3% | 12.4% | 724 | 406 / +431.59 | 318 / +1.63 | 401 / +425.33 | 323 / +7.89 |
| original | off | 2.0x | +0.65 | 14.0% | 48.6% | 45.0% | 5.2% | 12.3% | 724 | 406 / +304.66 | 318 / -67.43 | 401 / +306.00 | 323 / -68.76 |
| original | 20d 6% | 1.0x | +1.61 | 44.2% | 201.9% | 34.4% | 4.4% | 6.4% | 554 | 307 / +822.56 | 247 / +162.16 | 314 / +854.06 | 240 / +130.66 |
| original | 20d 6% | 1.5x | +1.28 | 31.3% | 127.6% | 33.4% | 5.3% | 6.8% | 556 | 308 / +565.14 | 248 / +57.42 | 313 / +568.65 | 243 / +53.91 |
| original | 20d 6% | 2.0x | +1.10 | 25.6% | 98.7% | 38.9% | 5.2% | 6.8% | 563 | 316 / +451.71 | 247 / +30.08 | 323 / +515.46 | 240 / -33.67 |
| fixed | off | 1.0x | +1.45 | 42.7% | 192.1% | 28.4% | 5.3% | 12.6% | 702 | 393 / +755.15 | 309 / +185.46 | 401 / +770.89 | 301 / +169.72 |
| fixed | off | 1.5x | +1.11 | 28.7% | 113.9% | 28.6% | 5.3% | 12.4% | 702 | 393 / +506.87 | 309 / +50.94 | 401 / +477.63 | 301 / +80.18 |
| fixed | off | 2.0x | +0.84 | 19.5% | 71.2% | 28.7% | 5.2% | 12.2% | 702 | 393 / +351.91 | 309 / -2.93 | 401 / +344.89 | 301 / +4.09 |
| fixed | 20d 6% | 1.0x | +1.48 | 39.7% | 174.0% | 20.5% | 4.0% | 6.6% | 557 | 314 / +624.02 | 243 / +228.04 | 323 / +722.17 | 234 / +129.89 |
| fixed | 20d 6% | 1.5x | +1.17 | 28.0% | 110.7% | 21.3% | 3.9% | 6.5% | 561 | 315 / +441.36 | 246 / +100.70 | 323 / +494.90 | 238 / +47.16 |
| fixed | 20d 6% | 2.0x | +1.08 | 25.2% | 97.2% | 22.1% | 3.9% | 6.5% | 571 | 322 / +386.89 | 249 / +89.51 | 332 / +471.92 | 239 / +4.48 |

Net PnL by entry year (USD, 1.0x costs):

| Version | Breaker | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| original | off | -20.7 | +193.0 | -10.5 | +610.2 |
| original | 20d 6% | -27.9 | +187.9 | +67.5 | +757.2 |
| fixed | off | -33.0 | +77.3 | +147.6 | +748.6 |
| fixed | 20d 6% | -33.7 | -2.0 | +149.9 | +737.9 |

### USDJPY exness-standard M15 `ORBLON_7_8_time_stop`

| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD | Trades | Long (n / PnL) | Short (n / PnL) | BST (n / PnL) | GMT (n / PnL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | 1.0x | +1.27 | 31.1% | 126.5% | 35.3% | 3.7% | 10.6% | 711 | 402 / +525.08 | 309 / +93.07 | 392 / +562.79 | 319 / +55.36 |
| original | off | 1.5x | +1.00 | 22.1% | 82.8% | 36.7% | 3.9% | 10.9% | 704 | 399 / +376.63 | 305 / +28.92 | 387 / +384.72 | 317 / +20.82 |
| original | off | 2.0x | +0.45 | 7.4% | 24.2% | 38.8% | 4.2% | 9.6% | 692 | 393 / +197.30 | 299 / -78.81 | 380 / +203.78 | 312 / -85.29 |
| original | 20d 6% | 1.0x | +1.45 | 34.6% | 145.2% | 34.2% | 3.6% | 6.7% | 602 | 335 / +630.91 | 267 / +78.60 | 347 / +643.98 | 255 / +65.53 |
| original | 20d 6% | 1.5x | +1.17 | 25.3% | 97.4% | 34.2% | 3.7% | 6.7% | 614 | 344 / +465.35 | 270 / +12.18 | 353 / +469.87 | 261 / +7.65 |
| original | 20d 6% | 2.0x | +0.80 | 14.9% | 52.0% | 34.5% | 4.0% | 6.2% | 611 | 338 / +308.89 | 273 / -54.28 | 355 / +297.60 | 256 / -42.99 |
| fixed | off | 1.0x | +1.36 | 32.9% | 136.0% | 25.8% | 4.2% | 11.2% | 682 | 383 / +570.88 | 299 / +97.04 | 389 / +564.50 | 293 / +103.43 |
| fixed | off | 1.5x | +1.08 | 23.7% | 89.8% | 25.5% | 4.4% | 10.7% | 678 | 382 / +414.23 | 296 / +26.48 | 386 / +379.18 | 292 / +61.53 |
| fixed | off | 2.0x | +0.75 | 14.0% | 48.5% | 25.7% | 4.2% | 10.5% | 672 | 379 / +258.97 | 293 / -21.04 | 383 / +242.22 | 289 / -4.29 |
| fixed | 20d 6% | 1.0x | +1.37 | 32.3% | 132.5% | 20.9% | 4.0% | 6.3% | 591 | 338 / +505.95 | 253 / +144.73 | 353 / +630.26 | 238 / +20.41 |
| fixed | 20d 6% | 1.5x | +1.14 | 23.9% | 91.1% | 21.9% | 4.0% | 6.8% | 606 | 345 / +380.96 | 261 / +66.16 | 352 / +438.27 | 254 / +8.85 |
| fixed | 20d 6% | 2.0x | +0.83 | 15.4% | 54.2% | 20.8% | 4.4% | 6.2% | 623 | 352 / +276.23 | 271 / -10.44 | 366 / +300.45 | 257 / -34.66 |

Net PnL by entry year (USD, 1.0x costs):

| Version | Breaker | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| original | off | -17.7 | +138.8 | +11.6 | +485.3 |
| original | 20d 6% | -28.7 | +167.6 | +13.2 | +557.4 |
| fixed | off | -30.6 | +26.3 | +108.1 | +564.1 |
| fixed | 20d 6% | -30.6 | -5.8 | +123.5 | +563.6 |

### USDJPY exness-standard-cent M15 `ORBASIA_0_6_time_stop`

| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD | Trades | Long (n / PnL) | Short (n / PnL) | BST (n / PnL) | GMT (n / PnL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | 1.0x | +0.48 | 6.4% | 20.5% | 18.5% | 4.2% | 7.5% | 583 | 336 / +151.08 | 247 / -50.43 | 335 / -17.81 | 248 / +118.46 |
| original | off | 1.5x | +0.24 | 2.5% | 7.6% | 20.8% | 3.8% | 7.4% | 583 | 336 / +100.40 | 247 / -63.01 | 335 / -39.48 | 248 / +76.87 |
| original | off | 2.0x | +0.04 | -0.4% | -1.3% | 23.9% | 3.8% | 7.4% | 583 | 336 / +69.62 | 247 / -75.95 | 335 / -58.57 | 248 / +52.24 |
| original | 20d 6% | 1.0x | +0.37 | 4.6% | 14.5% | 17.5% | 4.2% | 6.6% | 550 | 315 / +104.67 | 235 / -33.47 | 308 / -33.04 | 242 / +104.23 |
| original | 20d 6% | 1.5x | +0.14 | 1.0% | 3.1% | 20.2% | 3.8% | 6.2% | 550 | 315 / +61.67 | 235 / -46.24 | 308 / -50.69 | 242 / +66.12 |
| original | 20d 6% | 2.0x | -0.03 | -1.5% | -4.5% | 22.9% | 3.8% | 6.2% | 551 | 316 / +37.07 | 235 / -59.14 | 308 / -66.42 | 243 / +44.35 |
| fixed | off | 1.0x | +0.48 | 6.4% | 20.5% | 18.5% | 4.2% | 7.5% | 583 | 336 / +151.08 | 247 / -50.43 | 335 / -17.81 | 248 / +118.46 |
| fixed | off | 1.5x | +0.24 | 2.5% | 7.6% | 20.8% | 3.8% | 7.4% | 583 | 336 / +100.40 | 247 / -63.01 | 335 / -39.48 | 248 / +76.87 |
| fixed | off | 2.0x | +0.04 | -0.4% | -1.3% | 23.9% | 3.8% | 7.4% | 583 | 336 / +69.62 | 247 / -75.95 | 335 / -58.57 | 248 / +52.24 |
| fixed | 20d 6% | 1.0x | +0.37 | 4.6% | 14.5% | 17.5% | 4.2% | 6.6% | 550 | 315 / +104.67 | 235 / -33.47 | 308 / -33.04 | 242 / +104.23 |
| fixed | 20d 6% | 1.5x | +0.14 | 1.0% | 3.1% | 20.2% | 3.8% | 6.2% | 550 | 315 / +61.67 | 235 / -46.24 | 308 / -50.69 | 242 / +66.12 |
| fixed | 20d 6% | 2.0x | -0.03 | -1.5% | -4.5% | 22.9% | 3.8% | 6.2% | 551 | 316 / +37.07 | 235 / -59.14 | 308 / -66.42 | 243 / +44.35 |

Net PnL by entry year (USD, 1.0x costs):

| Version | Breaker | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| original | off | -18.3 | +86.2 | -35.1 | +68.0 |
| original | 20d 6% | -31.7 | +77.0 | -26.2 | +52.0 |
| fixed | off | -18.3 | +86.2 | -35.1 | +68.0 |
| fixed | 20d 6% | -31.7 | +77.0 | -26.2 | +52.0 |

### USDJPY exness-standard M15 `ORBASIA_0_6_time_stop`

| Version | Breaker | Cost | OOS Sharpe | CAGR | Total ret | Max DD | Roll 5d DD | Roll 20d DD | Trades | Long (n / PnL) | Short (n / PnL) | BST (n / PnL) | GMT (n / PnL) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| original | off | 1.0x | +0.71 | 7.9% | 25.9% | 12.5% | 3.7% | 5.6% | 464 | 271 / +137.49 | 193 / -9.82 | 266 / +30.95 | 198 / +96.73 |
| original | off | 1.5x | +0.60 | 6.4% | 20.6% | 10.2% | 2.7% | 5.6% | 461 | 269 / +101.11 | 192 / +0.43 | 263 / +33.85 | 198 / +67.69 |
| original | off | 2.0x | +0.50 | 5.0% | 15.8% | 12.3% | 2.5% | 5.6% | 433 | 254 / +75.97 | 179 / +2.00 | 244 / +29.55 | 189 / +48.42 |
| original | 20d 6% | 1.0x | +0.71 | 7.9% | 25.9% | 12.5% | 3.7% | 5.6% | 464 | 271 / +137.49 | 193 / -9.82 | 266 / +30.95 | 198 / +96.73 |
| original | 20d 6% | 1.5x | +0.60 | 6.4% | 20.6% | 10.2% | 2.7% | 5.6% | 461 | 269 / +101.11 | 192 / +0.43 | 263 / +33.85 | 198 / +67.69 |
| original | 20d 6% | 2.0x | +0.50 | 5.0% | 15.8% | 12.3% | 2.5% | 5.6% | 433 | 254 / +75.97 | 179 / +2.00 | 244 / +29.55 | 189 / +48.42 |
| fixed | off | 1.0x | +0.71 | 7.9% | 25.9% | 12.5% | 3.7% | 5.6% | 464 | 271 / +137.49 | 193 / -9.82 | 266 / +30.95 | 198 / +96.73 |
| fixed | off | 1.5x | +0.60 | 6.4% | 20.6% | 10.2% | 2.7% | 5.6% | 461 | 269 / +101.11 | 192 / +0.43 | 263 / +33.85 | 198 / +67.69 |
| fixed | off | 2.0x | +0.50 | 5.0% | 15.8% | 12.3% | 2.5% | 5.6% | 433 | 254 / +75.97 | 179 / +2.00 | 244 / +29.55 | 189 / +48.42 |
| fixed | 20d 6% | 1.0x | +0.71 | 7.9% | 25.9% | 12.5% | 3.7% | 5.6% | 464 | 271 / +137.49 | 193 / -9.82 | 266 / +30.95 | 198 / +96.73 |
| fixed | 20d 6% | 1.5x | +0.60 | 6.4% | 20.6% | 10.2% | 2.7% | 5.6% | 461 | 269 / +101.11 | 192 / +0.43 | 263 / +33.85 | 198 / +67.69 |
| fixed | 20d 6% | 2.0x | +0.50 | 5.0% | 15.8% | 12.3% | 2.5% | 5.6% | 433 | 254 / +75.97 | 179 / +2.00 | 244 / +29.55 | 189 / +48.42 |

Net PnL by entry year (USD, 1.0x costs):

| Version | Breaker | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|
| original | off | -13.5 | +74.4 | -16.1 | +82.7 |
| original | 20d 6% | -13.5 | +74.4 | -16.1 | +82.7 |
| fixed | off | -13.5 | +74.4 | -16.1 | +82.7 |
| fixed | 20d 6% | -13.5 | +74.4 | -16.1 | +82.7 |
