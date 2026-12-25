# Gate 3B — BTCUSD instrument discovery — REPORT

Finalised 2026-12-25 ~14:50 UTC (wrap-up run). Research only: no repo changes, no broker connection, no orders.

## 1. Summary

| Profile × horizon | Verdict | Best strategy (or NO TRADE) | Dev walk-forward OOS (2019-08→2024) | Fixed nominated config, dev OOS | One-shot holdout 2025-01-01→2026-12-24 | DSR (combined N = 5,278) |
|---|---|---|---|---|---|---|
| **Cent swing (D1/H4)** | **WATCHLIST** | H4 ROC-momentum with trend filter + trailing exit (ROC_EXITS, REOPENED); 2nd nominee H4 volatility-expansion breakout + 20-day time exit (VOLEXP_EXITS, REOPENED) | ROC_EXITS SR 1.21, +115%, max DD 11.7%; VOLEXP_EXITS SR 1.40, +136%, max DD 13.3% | ROC_EXITS SR 1.41, +145%; VOLEXP_EXITS SR 1.82, +170% | ROC_EXITS SR **0.69, +14.1%**, max DD 16.3% (clean); VOLEXP_EXITS SR **0.41, +7.8%**, max DD 17.2% (clean) | ≈ 0 (default-variance variant 0.14–0.67) |
| **Cent intraday (H1; M15 partial)** | **WATCHLIST (weak)** | H1 T09 Donchian gated by 100-day SMA trend, long-only (C1_T09_SMA). Top-ranked nominee H1 VOL_EXP failed the holdout | C1 SR 1.11, +79%, max DD 14.2%; VOL_EXP SR 1.13, +183%, max DD 33.2% | C1 SR 1.07, +58%; VOL_EXP SR 1.18, +204% | C1 SR **0.21, +2.4%**, max DD 5.6% (clean, but T09-derived); VOL_EXP SR **−0.16, −7.5%**, max DD 26.2% (clean) → VOL_EXP rejected | ≈ 0 |
| **Standard swing** | **NO TRADE** | NO TRADE — 97–100% of signals skipped (MIN_LOT_EXCEEDS_BUDGET) | n/a (not implementable) | — | not evaluated (nothing nominated) | — |
| **Standard intraday** | **NO TRADE** | NO TRADE — 95–99% of signals skipped (MIN_LOT_EXCEEDS_BUDGET) | n/a | — | not evaluated | — |

Nothing reaches ADMIT-CANDIDATE: every candidate fails the DSR ≥ 0.90 requirement, and the intraday top nominee failed the holdout.

**Is T09 still the best BTC strategy?** On development data, no: several REOPENED families beat the T09 replication on Cent (H4 VOLEXP_EXITS 1.40, H4 ROC_EXITS 1.21 vs T09 H4 0.58; D1 ROC_EXITS 1.03, C3_VOTE 0.96 vs T09 D1 0.76; H1 VOL_EXP 1.13, C1 1.11 vs T09 H1 0.98; all at 15% financing). On the holdout, **T09 remains the most robust**: Gate 3's T09 holdout (5% financing, partially contaminated) was H4 SR 0.86 / +10.4% / max DD 4.0%, D1 0.45 / +3.0% / 4.0%, H1 0.38 / +5.8% / 10.1%. The new H4 nominees earned similar or higher holdout returns (+14.1%, +7.8%) but with ~4× the drawdown (16–17%) and lower Sharpe than T09 H4; at 5% financing the H4 ROC_EXITS holdout Sharpe is 0.85, level with T09 H4 but still with the larger drawdown. Conclusion: T09 (Cent) stays the reference BTC strategy; H4 ROC_EXITS and H4 VOLEXP_EXITS are watchlist challengers that need live forward evidence, not replacements.

## 2. Run status
- D1 / H4 / H1 development walk-forward (2y IS / 1y OOS, 5 folds, 15% financing): complete for Cent and Standard, 16–17 families each.
- **M15: not completed (deprioritised: compute budget).** The M15 run was stopped at 14:41 UTC. Completed: 14 of 17 families per profile (missing MA_EXITS — partial ledger only, ROC_EXITS, VOLEXP_EXITS). Completed M15 cells do not change any nomination: best eligible Cent M15 cell is C1_T09_SMA SR 0.77 (skip 11%), below both H1 nominees (1.13, 1.11); Cent M15 T09 0.43; most other M15 cells lose money or skip 70–91%. All Standard M15 cells skip 84–99%. M15 partial ledgers are counted in the trial total.
- Holdout evaluated **once** with holdout_eval.py at 14:41–14:43 UTC (lock file results/holdout_results.json), in one pass at 1.0x plus the pre-declared 1.5x / 2.0x cost stress and 5% / 25% financing variants.

## 3. Nominations check (NOMINATION_RULE.md)
Recomputed from results/dev/*_swap15.json: eligible = OOS Sharpe > 0.3, net > 0, ≥ 10 trades, skip rate < 50%; top 2 per profile × horizon by OOS Sharpe; fixed config = modal in-sample selection (tie → latest fold).
Stored results/nominations.json matches exactly, max 2 per unit:
- cent swing: H4 VOLEXP_EXITS (modal cfg time exit 120 bars, k 1.0, long_short, stop 2.0), H4 ROC_EXITS (trail 2.5 ATR, roc 20d, long_short, stop 2.0)
- cent intraday: H1 VOL_EXP (k 1.2, long_short, stop 3.0), H1 C1_T09_SMA (channels 24/48/96/192, long_only, stop 3.0)
- std swing / std intraday: none eligible.
Holdout labels: all four nominees are REOPENED families/combinations → **clean**. No T09/T01/T02 config was nominated, so no nominated holdout is partially contaminated; T09/T01/T02 holdout numbers quoted for comparison come from Gate 3 and are partially contaminated. C1_T09_SMA is built on T09, so its "clean" label is generous.

## 4. Development results — Cent, stitched walk-forward OOS Sharpe (15% financing)
| Family | D1 | H4 | H1 |
|---|---:|---:|---:|
| T09 Donchian (replication) | 0.76 | 0.58 | 0.98 |
| T09_EXITS | 0.66 | 0.65 | 0.48 |
| T01 TSMOM | 0.29 | 0.20 | −0.17 |
| T02 multi-horizon | 0.43 | −0.28 | −0.31 |
| MA_CROSS (REOPENED) | 0.90 | 0.83 | 0.36 |
| MA_EXITS | 0.42 | 0.07 | −0.09 |
| ROC_TREND (REOPENED) | 0.79 | 1.04 | 0.68 |
| ROC_EXITS (REOPENED) | 1.03 | **1.21** | 0.99 |
| VOL_EXP (REOPENED) | 0.81 | 0.91 | **1.13** |
| VOLEXP_EXITS (REOPENED) | 0.46 | **1.40** | 0.42 |
| C1 T09 + SMA gate | 0.72 | 0.98 | **1.11** |
| C2 T09 + vol-expansion gate | 0.82 | 0.76 | 0.51 |
| C3 vote | 0.96 | 0.98 | 0.69 |
| R09 z-score reversion | −0.70 | −1.37 | −1.22 |
| Bollinger fade | −0.67 | −1.46 | −1.29 |
| Weekend effect (REOPENED) | 0.03 | 0.06 | −0.20 |
| Session breakout (REOPENED) | — | — | −0.66 |
| Benchmarks: T03 / T01 / spot B&H | 0.32 / 0.21 / 0.87 | −0.45 / 0.24 / 0.85 | 0.14 / −0.08 / 0.88 |

T09 replication at Gate 3's 5% financing: Cent D1 SR 0.882, H4 0.745, H1 1.125 (Gate 3: 0.882, 0.796, 1.123). D1 and H1 reproduce exactly; H4 is slightly lower (walk-forward fold selections differ), still the same conclusion. At the 15% base financing T09 drops to 0.76 / 0.58 / 0.98.

Standard: every family skips 95–100% of signals because the 1-BTC-contract minimum lot exceeds the 1% risk budget at $500 (e.g. std H4 T09: 19 trades, 5,838 skips). Positive Standard Sharpes are computed on a handful of trades and are not implementable.

Reversion (R09, Bollinger), weekend and session breakouts fail on BTC at every timeframe.

## 5. Nominated configs — detail
| Config | Split | SR 1.0x | Return | Max DD | Roll 5d DD | Roll 20d DD | Trades | PF | SR 1.5x | SR 2.0x | SR swap 5% | SR swap 25% |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| H4 ROC_EXITS | dev fixed OOS | 1.41 | +144.6% | 8.6% | 6.6% | 7.2% | 250 | 2.08 | 1.32 | 1.21 | 1.51 | 1.32 |
| H4 ROC_EXITS | holdout (clean) | 0.69 | +14.1% | 16.3% | 3.5% | 6.0% | 121 | 1.33 | 0.60 | 0.56 | 0.85 | 0.53 |
| H4 VOLEXP_EXITS | dev fixed OOS | 1.82 | +169.9% | 9.5% | 4.3% | 4.8% | 65 | 3.63 | 1.80 | 1.75 | 1.94 | 1.70 |
| H4 VOLEXP_EXITS | holdout (clean) | 0.41 | +7.8% | 17.2% | 4.6% | 6.8% | 44 | 1.24 | 0.40 | 0.39 | 0.57 | 0.23 |
| H1 C1_T09_SMA | dev fixed OOS | 1.07 | +58.4% | 10.8% | 6.5% | 7.2% | 226 | 2.04 | 1.00 | 0.92 | 1.16 | 0.98 |
| H1 C1_T09_SMA | holdout (clean) | 0.21 | +2.4% | 5.6% | 2.9% | 3.6% | 90 | 1.13 | 0.19 | 0.13 | 0.35 | 0.07 |
| H1 VOL_EXP | dev fixed OOS | 1.18 | +203.9% | 26.4% | 13.0% | 19.6% | 109 | 2.12 | 1.09 | 1.06 | 1.33 | 1.04 |
| H1 VOL_EXP | holdout (clean) | −0.16 | −7.5% | 26.2% | 5.8% | 8.9% | 78 | 0.86 | −0.21 | −0.25 | 0.04 | −0.41 |

Walk-forward (fold-selected) dev OOS for the same families: H4 VOLEXP_EXITS SR 1.40, roll5 6.1%, roll20 9.3%; H4 ROC_EXITS 1.21, 5.4%, 6.9%; H1 VOL_EXP 1.13, 13.0%, 19.6%; H1 C1 1.11, 3.6%, 5.6%. T09 Cent walk-forward: D1 roll5 4.4% / roll20 4.8%; H4 4.2% / 5.0%; H1 4.7% / 5.0%.

**Rolling drawdowns:** the 2.5% daily halt does not prevent multi-week grinds. The H4 nominees' rolling 20-day drawdowns reach 6–9% in development and 6–7% in the holdout; H1 VOL_EXP reaches ~20%. The proposed rolling breaker (halt new entries after a 4% drop over 5 days or 6% over 20 days) would have triggered on all four nominees at some point.

**Cost / financing sensitivity:** all nominees stay positive at 2.0x costs in development. In the holdout the H4 pair stays positive at 2.0x and at 25% financing; C1 stays barely positive at 25% financing (SR 0.07); VOL_EXP is negative in the holdout at every setting except roughly flat at 5% financing.

**Parameter sensitivity (fixed-config dev OOS, full family grid):** share of configs with positive Sharpe = 100% for all four nominees and for T09 on D1/H4/H1. Ranges: H4 VOLEXP_EXITS 1.10–1.82 (12 configs), H4 ROC_EXITS 0.92–1.41 (12), H1 VOL_EXP 1.06–1.30 (8), H1 C1 0.90–1.08 (4), T09 D1 0.36–0.76, H4 0.78–1.10, H1 0.15–1.10. The development edge is a broad plateau, not a single lucky parameter — but the holdout shows that plateau did not fully carry forward.

**Skipped trades:** Cent nominees skip ~0% (H1 VOL_EXP: 6 DAILY_DD_HALT skips). Standard skips 95–100% MIN_LOT_EXCEEDS_BUDGET.

## 6. Holdout benchmarks (2025-01-01→2026-12-24; spot BTC −48%, SR −0.49)
| | T03 | T01 | Spot B&H |
|---|---|---|---|
| Cent D1 | SR −0.92, −9.0% | −0.58, −9.1% | −48.0% |
| Cent H4 | −1.83, −21.7% | −0.54, −25.4% | −47.6% |
| Cent H1 | **+0.99, +50.6%** | −0.34, −38.8% | −47.9% |

Note: the harness T03 "historical mean" benchmark on H1 made +50.6% in the holdout, more than any nominated intraday strategy. Its development H1 Sharpe was only 0.14, so this looks like a holdout-period artefact, but it means the intraday nominee does not beat all simple benchmarks in the holdout. (BUY_HOLD_UNSTOPPED returned 0 in this harness path; spot B&H is used instead.)

## 7. Trials and DSR
- Trials in btc/ledgers: **4,936** rows (4,758 dev walk-forward rows incl. 270 T09 5%-financing replication rows, 60 fixed-config sensitivity rows, 20 holdout/stress rows, 98 rows from the aborted partial M15 run). Gate 3 T09 ledger: 342. **Combined N = 5,278.**
- DSR on daily returns, variance of in-sample daily Sharpe across trials = 0.0055: **DSR ≈ 0.000 for every nominee** (walk-forward, fixed-config dev, and holdout) and for T09. The expected maximum annual Sharpe under the null is ~5.2 because the trial variance is inflated by many strongly negative trials (reversion, session, Standard near-zero series). With the default variance the best dev figure is 0.67 (H4 VOLEXP_EXITS fixed config); holdout DSRs are ≤ 0.002. Either way DSR < 0.90, so no ADMIT.

## 8. Regimes (causal daily labels: trend/range × high/low vol)
Dev OOS, Cent (Sharpe / summed daily return):
- H4 VOLEXP_EXITS: trend-high 1.59 / 10%, trend-low 2.09 / 8%, range-high 0.71 / 18%, range-low 1.88 / 55% — positive everywhere.
- H4 ROC_EXITS: 2.07 / 10%, 1.35 / 7%, 0.97 / 23%, 1.24 / 41% — positive everywhere.
- H1 VOL_EXP: 1.68, 1.81, 0.35, 1.57.
- H1 C1: trend-high **−1.93** / −8%, trend-low 3.85, range-high 1.00, range-low 1.14.
- T09 H4: trend-high **−1.74**, trend-low −0.28, range-high 0.17, range-low 1.33.

Holdout:
- H4 ROC_EXITS: trend-high **−6.22** / −5.8%, trend-low −0.23, range-high 0.46, range-low 1.56 / +17.8%.
- H4 VOLEXP_EXITS: trend-high −2.10, trend-low −1.14, range-high 2.22 / +19.4%, range-low −0.85 / −8.7%.
- H1 C1: trend-high −2.47, trend-low −4.35, range-high −1.11, range-low 1.59 / +12.3%.
- H1 VOL_EXP: trend-high −2.38, trend-low −5.45 / −11%, range-high 0.71, range-low 0.29.

All BTC trend/breakout candidates lost money in holdout **trend + high-vol** days (sharp directional moves, often reversals in the 2025–26 bear market). Development regime strength did not persist.

## 9. Verdict reasoning (PLAN.md rules)
- **Cent swing — WATCHLIST.** H4 ROC_EXITS: dev OOS SR 1.21 > 0.5, net > 0, beats T01 (0.24) and T03 (−0.45), positive at 2x costs and 25% financing, 100% of grid positive, holdout +14.1% ≥ 0, skip 0%. Fails only DSR. H4 VOLEXP_EXITS likewise passes everything except DSR (holdout +7.8%). Preferred of the two: ROC_EXITS (better holdout).
- **Cent intraday — WATCHLIST (weak).** H1 VOL_EXP (rank 1) lost money in the holdout → rejected. H1 C1_T09_SMA holdout +2.4% (SR 0.21), dev SR 1.11, but weak holdout, near-zero at 25% financing, loses to the T03 benchmark in the holdout, and DSR ≈ 0. Kept on watchlist only for forward testing; T09 H1 (Gate 3 holdout SR 0.38) remains at least as good.
- **Standard swing / intraday — NO TRADE** (skip rate ≥ 50% rule; 95–100% MIN_LOT skips).
- **M15:** not completed (deprioritised: compute budget); completed cells show no eligible improvement over H1 and large drawdowns.

## 10. Disable conditions (for shadow / forward testing)
- Disable a watchlist strategy if its live rolling 20-day drawdown exceeds 6% (proposed breaker) or rolling 5-day drawdown exceeds 4%.
- Disable if, after ≥ 30 live trades, live profit factor < 1.0 or live Sharpe is below 0 while the locked forecast band is not met.
- Disable H4 nominees if losses concentrate in trend/high-vol regimes beyond the holdout pattern (trend-high-vol Sharpe < −2 over ≥ 60 days).
- Disable if realised BTC financing exceeds 25% p.a. (H4 VOLEXP_EXITS holdout SR falls to 0.23 at 25%).
- Standard: stays NO TRADE unless the account size or contract specification allows the 1% risk budget to reach the minimum lot.
- Demote to NO TRADE if the live shadow record over 90 days is negative net of costs.

## 11. Files
- results/holdout_results.json, results/benchmarks.json, results/dsr_final.json, results/param_sensitivity_nominated.json, results/t09_replication_swap5.json, equity parquets results/eq_*.parquet
- ledgers/holdout_and_stress.jsonl, ledgers/post_sens_*.jsonl, ledgers/dev_*_swap5.jsonl
- Code added by wrap-up: dsr_final.py, sens_nominated.py, make_plots.py
- fig1_btc_nominated_equity.png, fig2_btc_family_sharpe_cent.png
