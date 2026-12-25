# apexbt — Project APEX Gate 3 Backtest & Validation Harness

Research-only, strictly causal backtesting and statistical validation package for Project APEX Gate 3.
Not connected to any live broker or execution layer.

## Installation & Quality Checks

Managed with `uv` in `research/gate3/harness/`:

```bash
cd research/gate3/harness   # from the repository root
uv sync --extra dev
uv run pytest -v
uv run ruff check src/ tests/ scripts/
uv run mypy src/ tests/ scripts/
```

## Quick Start: Adding a Strategy Plug-In

Subclass `apexbt.Strategy` and implement `generate_signals(ts, history)`.
`history` maps canonical symbols to read-only `BarHistoryView` slices containing **only bars <= ts**.
Signals emitted on bar `t` close are automatically executed by `BacktestEngine` at bar `t+1` open.

```python
from datetime import datetime
from apexbt import BarHistoryView, Signal, Strategy


class MyCandidateStrategy(Strategy):
    name = "MY_CANDIDATE"

    def __init__(self, lookback: int = 20) -> None:
        self.lookback = lookback

    def params(self) -> dict[str, object]:
        return {"lookback": self.lookback}

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        out: list[Signal] = []
        for sym, view in history.items():
            if len(view) <= self.lookback:
                continue
            direction = 1 if view.close[-1] > view.close[-1 - self.lookback] else -1
            out.append(Signal(symbol=sym, direction=direction, strength=1.0))
        return out
```

Always verify causality before running experiments:

```python
from apexbt import BacktestEngine, verify_no_lookahead

ok, msg = verify_no_lookahead(engine, data, lambda: MyCandidateStrategy(lookback=20))
assert ok, msg
```

## Running Walk-Forward & Statistical Validation

```python
from apexbt import (
    BacktestConfig,
    ResearchOverrides,
    TrialsLedger,
    ValidationConfig,
    deflated_sharpe_ratio,
    hansens_spa_test,
    load_profile,
    load_universe,
    monte_carlo_trade_resampling,
    run_cost_sensitivity,
    run_walk_forward,
    save_run_report,
    whites_reality_check,
)
from apexbt.data import default_profiles_dir

profile = load_profile(
    default_profiles_dir() / "exness-standard-cent.json",
    overrides=ResearchOverrides(volume_step_fallback=0.01),
)
data = load_universe(["EURUSD", "USDJPY", "XAUUSD"], "D1")
ledger = TrialsLedger("trials.jsonl")

wf = run_walk_forward(
    data=data,
    profile=profile,
    bt_config=BacktestConfig(timeframe="D1"),
    val_config=ValidationConfig(
        holdout_start_utc="2026-01-01T00:00:00Z",  # strictly locked untouched holdout
        wf_mode="rolling",  # or "anchored"
        is_bars=504,
        oos_bars=126,
        step_bars=126,
    ),
    strategy_builder=lambda p: MyCandidateStrategy(lookback=int(p["lookback"])),
    param_grid={"lookback": [20, 60, 120]},
    ledger=ledger,
)
```

## Configuration Reference

- **`RiskConfig`** (owner limits from Project Charter; never loosened silently):
  - `initial_equity_usd = 500.0`
  - `risk_per_trade_pct = 0.01` (1% fixed-fractional ATR sizing rounded DOWN to lot step)
  - `min_reward_to_risk = 2.5` (enforced whenever a signal supplies `target_distance`)
  - `max_concurrent_positions = 4`
  - `max_aggregate_open_risk_pct = 0.02` (2% aggregate open risk cap)
  - `daily_dd_halt_pct = 0.025` (2.5% equity-based daily drawdown halt, resets at `daily_reset_hour_utc = 22`)
  - `include_costs_in_risk_budget = True`, `enforce_stops_level = True`
- **`VolOverlayConfig`** (Gate 2 DR-04 switchable overlay):
  - `enabled = False`, `target_annual_vol = 0.10`, `ewma_halflife_bars = 20`, `max_scale = 1.0`
- **`CostConfig`**:
  - `spread_stress_mult = 1.0` (stress test at `1.0`, `1.5`, `2.0`)
  - `default_spread_price_units`: per-symbol defaults from Gate 2 Specialist E (overridden automatically when Parquet data includes a finite `spread` column)
  - `swaps`: per-symbol `SwapRateConfig` supporting `fixed_points` or `rate_diff` (annualized rate differential minus broker markup), with `triple_swap_weekday = 2` (Wednesday, or broker profile `SYMBOL_SWAP_ROLLOVER3DAYS`)
- **`ResearchOverrides`**:
  - Defaults to all `None` so broker profiles **fail closed** on missing sizing fields.
  - Supply `volume_step_fallback=0.01` explicitly for public-web Exness profiles; every applied override is recorded in `BacktestResult.metadata["overrides_applied"]`.

## Running the T01 Pipeline Demo

```bash
uv run python scripts/run_t01_demo.py
```

## Paths

The harness does not hard-code any machine-specific location.

| Setting | Environment variable | Default (relative to the repository root) |
| --- | --- | --- |
| Gate 3 data root (folder containing `manifest.json` and `parquet/`) | `APEX_DATA_ROOT` | `research/gate3/data` |
| Broker profiles | `APEX_PROFILES_DIR` | `research/brokers/profiles` |

The defaults are resolved from the location of the installed `apexbt` package, which assumes the
editable install created by `uv sync` inside `research/gate3/harness`. The Parquet data itself is not
stored in Git; rebuild it with the scripts in `research/gate3/data/` or point `APEX_DATA_ROOT` at an
existing copy. The tests use the small fixtures in `tests/fixtures/` and the committed broker
profiles, so they do not need the full data set.

## Fixed issues

Three harness issues reported by the Gate 3 specialists are fixed: mixed `datetime64[us]`/`[ns]`
timestamps (`3f17189`), missing pre-window warmup in `run_walk_forward` (`5d50dee`), and the
stopped buy-and-hold benchmark (`b72d5a5`). See `DESIGN.md`, section 6.
