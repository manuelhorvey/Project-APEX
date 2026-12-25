# Exness-data cross-check, WTI T09 re-check, P4 forecast computation

> **Repository note (added when committed):** this report was written during the audit commit hold.
> The owner later approved committing it (roadmap WP-09). The scripts were changed only to replace
> absolute machine paths with paths relative to the repository root and the environment variables
> `APEX_DATA_ROOT` (Gate 3 data) and `APEX_EXNESS_DATA` (Exness export); the logic is unchanged.
> The P4 Brent forecast is stored as `research/live/forecasts/shadow_candidates_p4_forecast.{json,md}`
> and is **computed, NOT registered**: Brent is not in the shadow engine and the forecast is not a
> pre-registration for any live run.


Research only. **Governance hold:** nothing was committed, pushed, opened as a PR, registered in
apexlive, or deployed. The production shadow service (at `13dd4f2`) was
not touched. No branch `research/exness-crosscheck` exists on GitHub. All outputs are in this folder.

## 0. Data

Pulled from the read-only bridge (127.0.0.1:18812), one request at a time, in chunks of at most one
year (H1: half a year). `export_exness_history.py` was not running. Files are in
the Exness MT5 export directory (outside Git; `APEX_EXNESS_DATA`, default `<repo parent>/apex-research/exness-data`, `parquet/`).

| Series | Rows | First bar (UTC) | Last bar (UTC) | Notes |
|---|---:|---|---|---|
| NZDJPY H4 | 9,252 | 2020-01-02 | 2026-12-24 | daily-spaced bars until 2021-07-16 |
| XAUUSD H4 | 9,659 | 2018-06-28 | 2026-12-24 | daily-spaced bars until 2021-07-16 |
| BTCUSD H4 | 12,860 | 2018-12-29 | 2026-12-25 | daily-spaced bars until 2021-07-16 |
| BTCUSD H1 | 48,632 | 2018-12-29 | 2026-12-25 | daily-spaced bars until 2021-07-12 |
| BTCUSD D1 | 2,918 | 2018-12-29 | 2026-12-24 | |
| USDJPY M15 | 100,000 | 2022-12-20 | 2026-12-24 | already exported (terminal cap) |
| USDJPY H4 | 9,721 | 2018-07-03 | 2026-12-24 | conversion series for NZDJPY; already exported |
| WTI (USOIL) D1 | 2,639 | 2018-07-08 | 2026-12-24 | **includes 435 thin Sunday bars** (+8 Saturday) |
| BRENT (UKOIL) D1 | 1,801 | 2020-01-13 | 2026-12-24 | starts 2020; 5 Sunday bars |

Exness H4/H1 history before mid-July 2021 is one bar per day, so it is not usable as H4/H1. The
requested 2018-07 start is therefore not comparable for intraday candidates. H4/H1 runs start at the
first true intraday bar plus the candidate's warmup. Recorded Exness spreads are 0 (missing) for
2018–2020 on most symbols.

## A. Shadow candidates: Exness vs HistData/Binance

Method: the same fixed config, run continuously through `apexbt.BacktestEngine` with the live shadow
registry's strategy builders, profiles, swaps and risk settings. Both sources use modelled profile
spreads, so only the prices differ. "Exness recorded spread" is a sensitivity run that uses the
per-bar Exness (Pro) spread, with zeros treated as missing. Sharpe is computed on daily equity
returns (sqrt(252) for FX/gold, sqrt(365) for BTC). Dev is the overlap up to 2024-12-31. 2025+ is
the holdout, which has already been viewed, so it is a consistency check only and not new evidence.
Entry agreement is the share of trades with the same entry timestamp and side, divided by the union
of trades from both sources.

| Candidate | Window | Ref Sharpe | Exness Sharpe | Ref ret % | Exn ret % | Ref DD % | Exn DD % | Trades ref/exn | Entry agree % | Exness w/ recorded spread Sharpe |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| P1 NZDJPY H4 squeeze (Std) | dev 2021-10→2024-12 | 0.42 | 0.66 | 7.2 | 12.4 | -5.2 | -6.5 | 70/76 | 67.8 | 0.68 |
| | 2025+ | 0.40 | 0.73 | 4.4 | 9.3 | -6.2 | -5.4 | 44/44 | 51.7 | 0.81 |
| P1 XAUUSD H4 Donchian (Cent) | dev 2021-10→2024-12 | 0.27 | 0.30 | 9.6 | 11.2 | -15.4 | -14.8 | 214/216 | 83.0 | 0.45 |
| | 2025+ | 0.61 | 0.54 | 14.8 | 12.8 | -14.7 | -15.3 | 128/130 | 92.5 | 0.54 |
| P2 BTCUSD H4 ROC (Cent) | dev 2021-11→2024-12 | 0.84 | 0.85 | 32.1 | 31.1 | -8.9 | -10.9 | 189/188 | 83.0 | 0.96 |
| | 2025+ | 0.74 | 0.61 | 15.7 | 12.0 | -18.2 | -17.2 | 127/128 | 93.2 | 0.72 |
| P3 BTCUSD H4 VolExp (Cent) | dev 2021-09→2024-12 | 1.29 | 1.25 | 53.4 | 51.4 | -13.8 | -14.6 | 55/55 | 80.3 | 1.31 |
| | 2025+ | 0.39 | 0.48 | 7.4 | 9.3 | -18.5 | -17.9 | 44/43 | 77.6 | 0.50 |
| P3 USDJPY M15 London ORB, DST fix + 20d breaker (Cent) | dev 2022-12→2024-12 | 1.84 | 1.65 | 194.3 | 158.8 | -20.6 | -20.5 | 369/370 | 82.9 | 1.84 |
| | 2025+ | 0.52 | 0.64 | 24.0 | 32.6 | -19.6 | -19.9 | 350/353 | 90.0 | 0.61 |
| P3 USDJPY M15 Asian ORB (Std) | dev 2022-12→2024-12 | 0.65 | **0.01** | 17.6 | -1.1 | -11.0 | -15.6 | 291/269 | 86.0 | 0.26 |
| | 2025+ | 0.46 | 0.72 | 10.3 | 17.6 | -14.3 | -10.3 | 329/305 | 88.1 | 0.76 |
| T09 BTC D1 (Cent) | dev 2019-05→2024-12 | 0.95 | 0.95 | 37.3 | 37.7 | -8.2 | -7.7 | 68/69 | 85.1 | 0.95 |
| | 2025+ | 0.45 | 0.40 | 3.0 | 2.6 | -4.0 | -4.1 | 30/30 | 87.5 | 0.39 |
| T09 BTC H4 (Cent) | dev 2021-09→2024-12 | 1.06 | 1.30 | 18.6 | 29.8 | -5.5 | -6.2 | 150/152 | 88.8 | 1.44 |
| | 2025+ | 0.81 | **0.41** | 10.0 | 4.1 | -4.0 | -4.9 | 114/115 | 86.2 | 0.44 |
| T09 BTC H1 (Cent) | dev 2021-08→2024-12 | 0.63 | 0.66 | 15.5 | 17.5 | -11.1 | -12.3 | 186/194 | 82.7 | 0.72 |
| | 2025+ | 0.38 | 0.37 | 6.0 | 5.4 | -10.0 | -10.5 | 126/121 | 85.7 | 0.41 |
| PORTFOLIO_EQW_M6 (proxy*) | dev 2021-11→2024-12 | 1.05 | 1.25 | 17.5 | 21.9 | -4.8 | -4.6 | – | daily corr 0.97 | – |
| | 2025+ | 1.02 | 0.94 | 9.7 | 8.7 | -2.7 | -3.7 | – | daily corr 0.96 | – |

\*The portfolio row is a proxy: equal-weight (25%) daily returns of its four slots (BTC T09 H4,
gold T09 H4, NZDJPY squeeze, BTC ROC H4). It is not the full M6 simulation with quarterly weights,
0.5% slot risk, owner limits and the breaker.

Price agreement on common timestamps: median absolute close difference is 0.6–1.0 bp for NZDJPY and
gold, about 0.1 bp for USDJPY M15, and 4–5 bp for BTC (Exness CFD vs Binance spot). Return
correlations are 0.985–0.9997.

Spreads (Exness recorded median, ignoring zeros, vs modelled default): NZDJPY 0.024 vs 0.022;
XAUUSD 0.125 vs 0.25; USDJPY 0.006 vs 0.012; BTCUSD about 12.6 vs 25 (D1 about 10). The demo is a
Pro account, so its recorded spreads are tighter than the modelled Standard/Cent spreads for gold,
USDJPY and BTC. Using recorded spreads mostly improves results slightly. NZDJPY is the exception,
where the recorded spread is about the same as modelled.

### Data-source-dependent flags

- **P3 USDJPY Asian-range breakout: FLAGGED.** In dev, Sharpe is 0.65 on HistData but 0.01 on Exness.
  86% of entries match. The gap comes from (a) 33 trades that only HistData took, worth +43.6 USD,
  against 11 trades only Exness took, worth −21.1 USD, and (b) matched trades earning less on Exness.
  On matched trades, Exness lot sizes are often one step smaller (0.02 vs 0.03, and so on) because of
  Standard-lot rounding on a different equity path. In 2025+ both sources are positive, and Exness is
  better (0.72 vs 0.46). The dev edge does not survive the broker's own prices.
- **T09 BTC H4: FLAGGED as magnitude-sensitive.** The sign agrees, but the size differs. Dev is 1.06
  on Binance vs 1.30 on Exness, and 2025+ is 0.81 vs 0.41. Single trades drive this. In dev, Exness
  took an extra long from 2023-01-09 to 02-05 worth +85.8 USD, while Binance held a 2023-01-02 long
  through to 02-05 for +33.0. In 2025+, Binance's short from 2026-11-09 made +50.7, while Exness
  entered a day later and made +23.4. Entry agreement is about 86–89%.
- **P1 NZDJPY squeeze: watch.** Both sources are positive, and Exness is stronger in both windows.
  Exact entry agreement is low (68% dev, 52% in 2025+). 93 of 120 reference trades match an Exness
  trade within 2 bars. Exness H4 has extra Sunday/Friday bars and HistData has extra Christmas bars,
  which shifts some signals by a bar. The conclusion does not change with the source.
- XAUUSD Donchian, BTC ROC, BTC VolExp, USDJPY London ORB, BTC D1, BTC H1 and the portfolio proxy:
  consistent across sources (Sharpe differences of 0.2 or less, same sign).

## B. WTI Cent D1 T09_DONCHIAN (channels 10/20/40/60, fixed 2.5R)

The original HistData fixed-modal WF result reproduced exactly (Sharpe 0.6411, 54 trades).
Exness USOIL D1 is a continuous CFD with no source switch. Sunday bars were removed so the daily
bars match HistData/Yahoo sessions.

| Test | Source | Sharpe 1.0x | Sharpe 1.5x | Return % | Max DD % | Trades |
|---|---|---:|---:|---:|---:|---:|
| Fixed-modal WF OOS (dev protocol) | HistData 2012-10→2023-07 | 0.641 | 0.631 | 25.3 | -6.3 | 54 |
| Fixed-modal WF OOS | Exness, same cutoff →2023-11 (folds 2020-06→2023-05) | **0.280** | 0.266 | 2.7 | -3.3 | 14 |
| Fixed-modal WF OOS | Exness →2024-12 (folds 2020-06→2024-05) | **0.017** | -0.002 | 0.0 | -3.7 | 21 |
| Continuous fixed run | HistData 2018-07→2023-11 | 1.309 | 1.309 | 26.0 | -2.5 | 25 |
| Continuous fixed run | Yahoo CL=F 2018-07→2023-11 | 0.944 | 0.929 | 17.0 | -4.3 | 26 |
| Continuous fixed run | Exness 2018-07→2023-11 | 1.013 | 0.987 | 19.8 | -2.6 | 24 |
| Continuous fixed run | Yahoo 2018-07→2024-12 | 0.727 | 0.711 | 15.5 | -4.8 | 34 |
| Continuous fixed run | Exness 2018-07→2024-12 | 0.725 | 0.706 | 17.0 | -5.5 | 31 |
| Continuous, Sunday bars kept | Exness 2018-07→2024-12 | 0.107 | 0.096 | 2.4 | -6.3 | 35 |
| 2025→latest (already viewed) | Yahoo CL=F | -0.032 | -0.525 | -0.4 | -5.2 | 11 |
| 2025→latest (already viewed) | Exness USOIL | **+0.618** | +0.608 | +5.0 | -4.5 | 10 |

Trade agreement within 3 days is 75% in dev (HistData vs Exness) and 75% in 2025+ (Yahoo vs Exness).
Daily-return correlation is 0.94 for HistData vs Exness in dev and 0.81 for Yahoo CL=F vs Exness in
2025+. Yahoo is front-month futures, so roll effects are expected.

**Decision: WTI T09 does NOT join P4 shadow.** Under the pre-declared rule, the Exness dev Sharpe
must be at least 0.3. On the development protocol (fixed-modal walk-forward), Exness gives 0.280 on
the HistData-coverage cutoff and 0.017 through 2024, so it fails. The 1.5x-cost condition holds on
the shorter window, and the 2025+ Exness result is positive (+0.62), unlike Yahoo (−0.03). The
continuous-run view is more favourable (Exness dev 0.73, close to Yahoo's 0.73). But the WF result,
which resets equity each fold, is weak, and the outcome depends on whether thin Sunday bars are
kept (0.11 with them). If WTI were ever shadowed, the MT5 D1 feed would have to drop Sunday bars.

## C. P4 Brent seasonality forecast (computed, not committed)

Brent on Exness vs HistData, Cent D1, `driving_seasonal`, signal exit:

| Test | HistData | Exness UKOIL |
|---|---:|---:|
| Fixed-modal WF OOS dev Sharpe | 0.250 (2012-10→2024-07) | 0.242 (2021-12→2024-11, only 6 trades) |
| Continuous dev 2020-01→2024-12 Sharpe / trades | 0.424 / 10 | 0.345 / 10 (agreement 82%) |
| 2025→latest Sharpe / return / trades (already viewed) | +0.229 / +2.9% / 4 | **−0.082 / −1.7% / 4** |

The 2025+ sign flip comes from one trade. The Sep-2025 short was stopped out on Exness on 09-26
(−4.93 USD) but ran to December on HistData (+16.76 USD). The Exness stop sat at 69.77 and the
HistData stop at 70.87, and the sources differ by a price offset of about 0.3–0.9. With only 4
holdout trades, Brent is **source-sensitive in 2025+**. Dev is consistent.

Forecast bands were computed with the `build_shadow_forecasts.py` helpers: moving block bootstrap,
10,000 draws, 5-day blocks, seed 20261225, dev OOS through 2024-12-31. The Brent HistData
development Sharpe reproduced exactly (0.2504, 20 trades). Output:
`forecasts/shadow_candidates_p4_forecast.json`.

| Config | Horizon | Return p05 / p50 / p95 % | Max DD p50 / p95 % | Trades p05 / p50 / p95 |
|---|---|---|---|---|
| P4_BRENT_SEASONAL_D1_CENT (HistData dev, primary) | 30d | −2.02 / 0.00 / 2.16 | 0.65 / 2.79 | 0 / 0 / 1 |
| | 60d | −2.78 / 0.14 / 3.14 | 1.19 / 3.92 | 0 / 0 / 1 |
| | 90d | −3.36 / 0.26 / 4.07 | 1.67 / 4.89 | 0 / 0 / 2 |
| Sensitivity: Brent on Exness dev | 30d | −2.72 / 0.00 / 3.36 | 0.94 / 4.04 | 0 / 0 / 1 |
| | 90d | −4.69 / 0.17 / 6.41 | 2.44 / 6.40 | 0 / 0 / 2 |
| Sensitivity: WTI T09 on Exness (NOT registered) | 90d | −2.89 / 0.00 / 2.87 | 1.58 / 3.59 | 0 / 1 / 3 |

**P4 forecast merge SHA: none.** Nothing was committed or merged because of the governance hold.
Brent was not registered in apexlive and nothing was deployed.

## Files

- `crosscheck.py`, `crosscheck_results.json`, `summary_dump.txt`: section A
- `diagnose.py`, `diagnose2.py`, `diagnose3.py` and their `.txt` outputs: trade-level diagnosis
- `portfolio_proxy.py`, `portfolio_proxy.json`: portfolio proxy
- `energy_check.py`, `energy_results.json`, `energy_folds.py`, `energy_folds.json`, `brent_trades.py`: sections B and C
- `build_p4_forecasts.py`, `forecasts/shadow_candidates_p4_forecast.json`: P4 bands
- `pull_one.py`: sequential single-series MT5 puller
