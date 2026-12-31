# Demo portfolio Monte Carlo (8 books, Exness Pro demo 436921728)

Research record, 2026-12-31. Research only: nothing here changes the live demo
runner, risk limits or trade management, and no orders are involved.

## Question

If the eight books now trading the Exness Pro demo keep behaving as they did in
their out-of-sample backtests, what range of outcomes should the $504.51 demo
account expect over 3, 6 and 12 months, and what would the demo have to show
to confirm or refute that?

## Inputs

- Per-position baseline trades (initial stop only, trade management off) for
  the 8 demo books, re-extracted with `extract_trades.py` from the canonical
  trade-management evaluation engine
  (`research/trade_management/reconciliation/canonical_eval.py`, gate3 prices,
  observed spreads, corrected costs). Files: `inputs/gate3_<book>.csv`.
  The Exness-price robustness extraction is kept alongside
  (`inputs/exness_<book>.csv`) but is not used in the simulation.
- On the development window (entries before 2025-01-01) the extracted
  per-position expectancy reproduces the PR #61 baseline figures exactly for
  seven books (for example VOLEXP +$11.355, London ORB +$3.237, BTC ROC
  +$2.461). BTC D1 gives +$2.425 against +$2.253 in PR #61 because PR #61
  counts 64 positions and the extraction has 65.
- All eight books have real per-trade series; none is proxied.
- Simulation window: 2021-12-10 (London ORB out-of-sample start) to
  2026-11-03 (earliest last exit across books), 4.90 years, 2,341 signals.
  Each trade carries entry and exit time, side, net P&L, initial stop risk and
  lots, so results are expressed as R = net P&L / initial risk.

## Method

- **Stationary bootstrap over calendar time** (primary): blocks of consecutive
  days with geometric length, mean 20 days, resampled from the common window.
  Blocks keep loss clustering and the co-timing of the books, including the
  five BTCUSD books.
- **iid bootstrap** (comparison): each book gets a Poisson number of trades at
  its own historical frequency; trades and their holding times are drawn
  independently, which removes clustering and cross-book timing.
- **Sizing**: 1% of current realized equity per trade, lots floored to the
  0.01 step. Backtests ran on cent profiles (contract 1/100 of standard)
  except NZDJPY (standard); Exness Pro contract sizes equal standard, so the
  minimum-lot (0.01) risk of each historical trade is converted accordingly.
  If 0.01 lot risks more than 1%, the ADR-0012 exception admits it when that
  risk is at most 3.5% of equity and no other exception trade is open;
  otherwise the signal is skipped.
- **Portfolio limits**: at most 4 open positions, at most 2 BTCUSD positions,
  no opposite side on the same symbol, one position per book, aggregate open
  risk at most 2% (an exception trade is admitted while exception plus other
  open risk is at most 4.5%).
- **Halts**: daily drawdown 2.5% from the trading-day start (22:00 UTC reset),
  rolling 5-day 4% and 20-day 6% below the window peak, as in
  `src/apex/risk/drawdown.py`. A halt blocks new entries until the window
  clears; open positions run to their historical exit.
- **Approximations**: equity is realized balance (P&L booked at exit, no
  mark-to-market), so intraday floating drawdown is not modelled and halt
  counts are, if anything, understated. Swap and spread are those of the
  backtest cost model. Start equity $504.51.
- 10,000 paths per scenario, 12-month horizon, snapshots monthly.

### Scenarios

| Scenario | Definition |
|---|---|
| Base | Backtest R-multiples as extracted |
| 50% haircut | Each book's R reduced by half its window mean R |
| No edge | Each book's R reduced by its full window mean R (costs remain, mean 0 before portfolio selection) |
| BTC correlation stress | On any day where a BTCUSD-book trade lost, every BTCUSD-book trade that day is forced to at least a full stop-out (-1R) |
| Risk sensitivity | Base and haircut at 0.5%, 1% and 1.5% risk per trade (1.5% is above the charter ceiling and is shown for information only) |

## Headline results (base, block bootstrap, 1% risk)

| Measure | 3 months | 6 months | 12 months |
|---|---:|---:|---:|
| Median equity | $526 | $597 | $756 |
| 5th-95th percentile equity | $422-$770 | $407-$1,000 | $422-$1,507 |
| Probability of a loss | 41% | 27% | 14% |
| Probability of reaching $750 | 6% | 23% | 51% |
| Probability of reaching $1,000 | 0.4% | 5% | 25% |

- Median maximum drawdown over 12 months: 19.5% (95th percentile 33.9%).
- Probability of at least one halt in a year: daily 99.3%, 5-day 100%,
  20-day 100%. Expected episodes per year: daily 5.8, 5-day 7.5, 20-day 11.2.
- Probability of doubling within 12 months: 32%; median time to double among
  those paths 265 days.
- Risk of ruin (below $250 at any time): 0 of 10,000 base paths; 1.1% with no
  edge.
- Contribution: USDJPY London ORB 41% of net P&L, the five BTC books 46%,
  NZDJPY 7%, gold 6%. BTC books account for about 59% of the variance of
  12-month P&L.
- Minimum lot: BTC D1 can be taken on only about 21% of its signals at $504
  (median 0.01-lot risk 8.5% of equity); gold H4 about 24%.

Robustness, 12 months: 50% haircut median +20%, loss probability 31%; no edge
median -0.8%, loss probability 51%; BTC stress median +5%, loss probability
45%.

Historical replay through the same engine, one year at a time from
2021-12-10: -27.6%, +75.9%, +274.1%, +63.3%, -16.5% (last segment 328 days).

## Reproduce

```bash
cd research/monte_carlo
python run_monte_carlo.py      # writes results/summary.json, histograms.json
python checkpoints.py          # writes results/checkpoints.json
# optional: re-extract inputs (needs the gate3 and Exness parquet data)
PYTHONPATH=../.. python extract_trades.py
```

Requires numpy and pandas (for example `research/live/.venv`).
