# Gate 3B — BTCUSD instrument discovery (APEX-G3B-BTC) — PLAN

Written 2026-12-25 (UTC) BEFORE any candidate backtest in this folder (only a runtime timing of the harness T01 reference was run).

## Scope
- Instrument: BTCUSD (Binance BTCUSDT proxy, M15/H1/H4/D1, 2017-08-17 → 2026-12-24).
- Profiles side by side: Exness Standard Cent (BTCUSDc, contract 0.01) and Exness Standard (BTCUSDm, contract 1).
- Horizons: intraday = M15, H1; swing = H4, D1.
- Owner limits unchanged: $500, 1% risk/trade, round down to lot step, skip below min lot, min 1:2.5 R:R when a target is used, max 4 positions, 2% aggregate open risk, 2.5% daily DD halt.
- Harness: fixed repo harness research/gate3/harness (read-only). Signals at bar close, fills next open.

## Splits
- Development 2017-08-17 → 2024-12-31. Rolling walk-forward, 2y IS / 1y OOS / 1y step, causal pre-OOS warmup (D1 130, H4 350, H1 400, M15 1600 bars) → 5 annual OOS folds (≈2019-08 → 2024-12). IS selection metric: Sharpe.
- Stitched OOS = concatenation of fold OOS equity returns (each fold restarts at $500).
- HOLDOUT 2025-01-01 → 2026-12-24, evaluated ONCE per nominated config, max 2 nominations per profile × horizon. Partially contaminated for T09/T01/T02 (viewed at Gate 3); clean for REOPENED families.

## Costs and financing
- Spread: harness default BTCUSD 25 USD + 15% of spread slippage per side; stress 1.0/1.5/2.0x on nominated configs.
- BTC financing: symmetric drag on both sides via SwapRateConfig(rate_diff, markup), triple swap Friday (profile). Base case 15% p.a. (Exness-level assumption per task); sensitivity 5% (Gate 3 assumption) and 25% p.a. on nominated configs. T09 replication additionally run at 5% to compare with Gate 3.

## Families and pre-declared grids (per timeframe)
Lookbacks in bars. Scale factors vs D1: H4 ×6, H1 ×24, M15 ×96 (calendar-equivalent), except where noted.

1. **T09 Donchian ensemble (replication, implemented independently from A-trend/PLAN.md + its documented rule set)**: 4 channels; channel L long on close > prior L-bar high, short on close < prior L-bar low (long_short) or flat (long_only); exit to 0 on close crossing prior channel midpoint; score = mean state; flat if |score| < 0.25; strength = |score|; stop = stop_atr_mult × ATR14.
   - D1 channels {(10,20,40,80),(20,40,80,120)}; H4 {(20,40,80,160),(40,80,160,320)}; H1 {(24,48,96,192),(48,96,192,384)}; M15 {(96,192,384,768),(192,384,768,1536)}.
   - stop_atr_mult {2.0, 3.0}; mode {long_short, long_only}. 8 configs.
2. **T01 TSMOM** (harness reference): D1 lb 252 / reb 21; H4 1512/126; H1 240/24; M15 960/96; stop {1.5, 2.5}. 2 configs.
3. **T02 multi-horizon trend**: sign blend of (21,63,252)d-equivalent lookbacks, rebalance daily-equivalent; stop {1.5, 2.5}; long_short & long_only. 4 configs.
4. **MA crossover (REOPENED)**: SMA fast/slow cross; {(10,50),(20,100)}d-equivalent; long_short & long_only; exit = opposite cross or ATR stop {2.0, 3.0}. 8 configs.
5. **ROC momentum with trend filter (REOPENED)**: long if ROC(n) > 0 and close > SMA(trend); short if ROC < 0 and close < SMA (long_short) ; exit when condition fails. n {20, 60}d-equiv, trend SMA 100d-equiv; stop {2.0, 3.0}; long_short & long_only. 8 configs.
6. **Volatility-expansion breakout (REOPENED)**: enter long when close > prior N-bar high AND ATR14/ATR(100) ≥ k (expansion); short symmetric. N 20d-equiv, k {1.0, 1.2}; exit = close below N/2-bar low (channel exit) or stop. stop {2.0, 3.0}; long_short & long_only. 8 configs.
7. **Session / weekend effects (REOPENED)**:
   - Weekend: hold long from Saturday 00:00 UTC to Monday 00:00 UTC (intraday/H4/D1 mapped to bar boundaries), stop 3 ATR. 1 config (+ long_short variant short weekend: 2).
   - Session breakout: Asian range 00:00–07:00 UTC; trade breakout of range during 07:00–16:00 UTC, exit at 21:00 UTC or stop. Intraday only (M15, H1). long_short & long_only. 2 configs.
   - Day-of-week drift: long only on declared weekday set — not run (too many variants); weekend covers the calendar hypothesis.
8. **Reversion**: R09 z-score (close vs SMA 20d-equiv, |z| ≥ {2.0, 2.5}, exit at z=0 or stop 2 ATR, time stop) and Bollinger (20, 2.0) fade with exit at middle band. long_short only. 4 configs.

### Exit comparison (pre-declared, applied to the nominated entry of families 1, 4, 5, 6)
- E1 fixed ATR stop (family default) ; E2 ATR stop + 2.5R target; E3 ATR trailing exit (strategy-side: flat when close retraces k×ATR from best close since entry, k {2.5, 3.5}; the harness has no broker-side trailing stop, documented in HARNESS_ISSUES.md); E4 time stop {10, 20}d-equivalent bars; E5 channel exit (opposite N/2 channel).
- Exit variants are separate trials and counted.

### Combinations (pre-declared)
- C1: T09 ensemble gated by 100d-equivalent SMA trend (long only above, short only below).
- C2: T09 ensemble + volatility-expansion confirmation (T09 entry only when ATR14/ATR100 ≥ 1.0).
- C3: majority vote of T09, MA crossover and ROC-trend directions (≥2 agree), channel/opposite exit.
Each uses the T09 channel set of the timeframe (first set), stop {2.0, 3.0}, long_short & long_only → 4 configs each.

## Evaluation per instrument × profile × horizon
Walk-forward OOS: CAGR, Sharpe, Sortino, max DD, PF, trades, costs, swaps, skipped by reason; rolling 5-day and 20-day drawdowns (worst peak-to-trough within window on daily equity); regime breakdown (causal labels: trend if |close − close[−60d-equiv]| / (ATR·sqrt(60d)) > 1 else range; high/low vol if ATR/close above/below its trailing 1y median); cost sensitivity 1.5x/2.0x; financing 5/15/25%; parameter sensitivity (share of family configs with positive OOS Sharpe); benchmarks T03 historical mean, T01, unstopped buy-and-hold, flat.
DSR on stitched OOS daily returns with n_trials = 342 (Gate 3 T09 ledger) + all trials logged here; also report DSR with own count only.
One-shot holdout for ≤ 2 nominations per profile × horizon.

## Verdict rules (never manufacture a winner)
- ADMIT-CANDIDATE: stitched OOS Sharpe > 0.5, net profit > 0, beats T01 and T03 OOS, positive at 2x costs and at 25% financing, ≥ 60% of neighbouring configs positive, DSR(combined) ≥ 0.90, holdout net ≥ 0, and Standard/Cent feasibility (skip rate < 50%).
- WATCHLIST: OOS Sharpe > 0.3 and net > 0 and holdout ≥ 0 but fails DSR or benchmark tests.
- NO TRADE otherwise.
