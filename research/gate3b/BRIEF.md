# Project APEX — Gate 3B: Instrument-specific strategy discovery — shared brief

Director: main assistant (Agent 00). Governing protocols (read both):
- research/protocols/ (research workspace, not in repo) multi-agent-orchestration-protocol.md
- research/protocols/ (research workspace, not in repo) adaptive-instrument-specific-system-protocol.md  (sections 2–4, 7, 13–15, 18)

## Why this gate
Gate 3 tested 11 literature candidates as universal strategies; only T09 BTC Donchian (Exness Standard Cent) was MARGINAL, the rest FAILED. The owner wants APEX to find, per instrument, the strategy that earns the most defensible net profit, with NO TRADE allowed where nothing works.

## Inputs
- Gate 3 reports (read for what already failed and why): research/gate3/strategies/{A-trend,B-carry,C-meanrev,D-regime}/ (report.md / REPORT.md, PLAN.md, HARNESS_ISSUES.md)
- Harness (FIXED version; source of truth in repo): research/gate3/harness/ (synced copy at research/gate3/ (data not in repo; APEX_DATA_ROOT) harness/). Use APEX_DATA_ROOT=research/gate3/ (data not in repo; APEX_DATA_ROOT) data and APEX_PROFILES_DIR=research/brokers/profiles. Run with that harness's uv env.
- Data: research/gate3/ (data not in repo; APEX_DATA_ROOT) data/ (manifest.json, QUALITY.md — respect listed gaps: WTI 2023-12→2026-06 gap, AUDJPY 2012, early-2000s FX gaps; HistData bid prices; spread sidecars for majors 2015+; BTC Binance).
- Profiles: Exness Standard and Exness Standard Cent, side by side. Owner limits fixed, never loosened: 1% risk/trade, round down to lot step, skip below min lot, min 1:2.5 R:R when targets used, max 4 positions, 2% aggregate open risk, 2.5% daily DD halt. Note: Gate 3 showed the daily halt does not stop multi-week grinds — also REPORT rolling 5-day and 20-day drawdowns.
- Horizons: intraday (M15/H1) and swing (H4/D1).

## Strategy library (run every family on every instrument in your scope where it makes sense)
1. Gate 3 candidates: T01 TSMOM, T02 multi-horizon trend, T09 Donchian ensemble (now on ALL instruments, not only BTC), R09 z-score reversion, Bollinger, carry tilt (FX only).
2. REOPENED hypotheses (Gate 2 eliminated on literature grounds; flag as REOPENED in results): opening-range / session breakout (London open, NY open, Asian range), volatility squeeze / NR7 / ATR-expansion breakout, moving-average crossover families, momentum (ROC) with trend filter, natural-gas/energy seasonality (energy agent only).
3. Exits to compare per family (pre-declared): fixed ATR stop + 2.5R target, ATR trailing stop, channel exit, time stop.
Keep grids SMALL and pre-declared in PLAN.md before running. Count every configuration in your trials ledger.

## Protocol (same discipline as Gate 3)
- Development 2009 (or data start) → 2024-12-31; walk-forward with warmup; parameter choice in-sample only.
- HOLDOUT 2025-01-01 → end: NOTE it has already been viewed once at Gate 3 for some strategy families → label holdout results "partially contaminated" for T01/T02/T09/R09/carry; clean for REOPENED families. Evaluate holdout ONCE per nominated config (max 2 per instrument × profile × horizon).
- Costs at 1.0/1.5/2.0x; swaps; benchmarks T03, T01, buy-and-hold (unstopped), flat.
- Per instrument × profile × horizon output: best strategy (or NO TRADE), OOS metrics, cost/param sensitivity, skipped-trade reasons, rolling 5/20-day DD, regime breakdown (trend/range × high/low vol, using simple causal labels), DSR using YOUR full trial count, and the one-shot holdout.
- Verdict per instrument: ADMIT-CANDIDATE (would enter registry as OUT-OF-SAMPLE VALIDATED pending audit), WATCHLIST, or NO TRADE. Never manufacture a winner.

## Rules
- Work ONLY in research/gate3b/<your-folder>/. Don't edit the harness; document issues in HARNESS_ISSUES.md.
- Independent: don't read other instrument agents' folders.
- No repo changes, git, live trading, broker connections or purchases. Background long runs; write results incrementally; aim to finish within ~60 minutes of work.

## Deliverables in your folder
PLAN.md (before running), code, trials ledger(s), results/*.json (one per instrument), report.md (per-instrument suitability table: best strategy & timeframe & profile or NO TRADE, metrics, regime notes, disable conditions, holdout), 1–3 PNGs.
Report back: folder, per-instrument verdicts with headline OOS + holdout numbers per profile, total trials, DSR, top 3 findings.
