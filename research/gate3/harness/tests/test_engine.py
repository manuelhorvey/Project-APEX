"""Tests for strictly causal engine execution, look-ahead self-test, and weekend gap fills."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from apexbt.broker import load_profile
from apexbt.config import BacktestConfig, CostConfig, ResearchOverrides, RiskConfig
from apexbt.data import default_profiles_dir, generate_synthetic_ohlc, load_universe
from apexbt.engine import BacktestEngine, verify_no_lookahead
from apexbt.strategy import BarHistoryView, Strategy, T01TSMOMStrategy
from apexbt.types import Signal

PROFILES_DIR = default_profiles_dir()
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


class _LeakyStrategy(Strategy):
    """Deliberately non-causal strategy that bypasses the slice to peek at future closes."""

    name = "LEAKY_CHEATER"

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        sigs: list[Signal] = []
        for sym, view in history.items():
            if len(view) < 20:
                continue
            # Deliberately peek past view._end into future bars of the full array
            final_c = float(view._close[-1])
            direction = 1 if final_c > view.last_close else -1
            sigs.append(Signal(symbol=sym, direction=direction, strength=1.0))
        return sigs


def test_lookahead_self_test_passes_causal_and_catches_leaky() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    cfg = BacktestConfig(risk=RiskConfig(initial_equity_usd=500.0))
    engine = BacktestEngine(profile=cent, config=cfg)

    df = generate_synthetic_ohlc(n_bars=300, drift_per_bar=0.0005, seed=11)
    data = {"EURUSD": df}

    ok, msg = verify_no_lookahead(
        engine, data, lambda: T01TSMOMStrategy(lookback_bars=40, rebalance_every_bars=10)
    )
    assert ok, msg

    # Force a sharp reversal after the 60% split so peeking at the final close flips direction
    df_rev = df.copy()
    anchor = float(df_rev["close"].iloc[199])
    df_rev.loc[200:, "close"] = anchor * 0.5
    df_rev.loc[200:, "open"] = anchor * 0.5
    df_rev.loc[200:, "high"] = anchor * 0.51
    df_rev.loc[200:, "low"] = anchor * 0.49
    data_rev = {"EURUSD": df_rev}
    ok_leak, msg_leak = verify_no_lookahead(engine, data_rev, _LeakyStrategy)
    assert not ok_leak, f"Expected look-ahead to be caught, got: {msg_leak}"


def test_signal_on_bar_t_executes_at_bar_t_plus_1_open_and_gap_stop() -> None:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    cfg = BacktestConfig(
        risk=RiskConfig(initial_equity_usd=500.0, include_costs_in_risk_budget=False),
        costs=CostConfig(
            default_spread_price_units={"EURUSD": 0.0}, default_slippage_spread_frac=0.0
        ),
    )
    engine = BacktestEngine(profile=cent, config=cfg)

    # Construct 5 bars: Fri bar 2 emits long signal -> Mon bar 3 opens at 1.1000,
    # Tue bar 4 gaps down to 1.0800 (well below stop 1.0950) -> must fill at gapped open 1.0800!
    base = datetime(2025, 3, 12, 0, 0, tzinfo=UTC)  # Wed
    rows = [
        {"ts": base, "open": 1.1000, "high": 1.1020, "low": 1.0980, "close": 1.1000},
        {
            "ts": base + timedelta(days=1),
            "open": 1.1000,
            "high": 1.1020,
            "low": 1.0980,
            "close": 1.1000,
        },
        {
            "ts": base + timedelta(days=2),
            "open": 1.1000,
            "high": 1.1020,
            "low": 1.0980,
            "close": 1.1000,
        },  # Fri
        {
            "ts": base + timedelta(days=5),
            "open": 1.1010,
            "high": 1.1030,
            "low": 1.1000,
            "close": 1.1020,
        },  # Mon
        {
            "ts": base + timedelta(days=6),
            "open": 1.0800,
            "high": 1.0820,
            "low": 1.0780,
            "close": 1.0810,
        },  # Tue gap
    ]
    df = pd.DataFrame(rows)
    df["volume"] = 100.0
    df["spread"] = 0.0

    class _OneShotLong(Strategy):
        name = "ONE_SHOT"

        def generate_signals(
            self, ts: datetime, history: dict[str, BarHistoryView]
        ) -> list[Signal]:
            if len(history["EURUSD"]) == 3:  # Friday bar close
                return [Signal(symbol="EURUSD", direction=1, stop_distance=0.0050)]
            return []

    res = engine.run({"EURUSD": df}, _OneShotLong())
    assert len(res.trades) == 1
    tr = res.trades[0]
    # Executed at Monday bar open (1.1010), NOT Friday close (1.1000)
    assert tr.entry_ts == base + timedelta(days=5)
    assert tr.entry_price == pytest.approx(1.1010)
    # Gap down on Tuesday filled at actual open 1.0800, not stop 1.0960
    assert tr.exit_ts == base + timedelta(days=6)
    assert tr.exit_price == pytest.approx(1.0800)


def test_fixture_parquet_loader_and_t01_end_to_end() -> None:
    data = load_universe(["EURUSD", "USDJPY", "XAUUSD"], "D1", data_root=FIXTURES_DIR)
    assert set(data.keys()) == {"EURUSD", "USDJPY", "XAUUSD"}
    assert len(data["EURUSD"]) > 500

    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    engine = BacktestEngine(profile=cent, config=BacktestConfig(timeframe="D1"))
    res = engine.run(data, T01TSMOMStrategy(lookback_bars=63, rebalance_every_bars=21))
    assert res.metrics["n_bars"] > 500
    assert res.metrics["trade_count"] > 0


def test_mixed_us_and_ns_timestamps_are_normalised_to_ns_utc() -> None:
    """Regression: datetime64[us, UTC] frames must not be read as nanoseconds (1970 dates)."""
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(PROFILES_DIR / "exness-standard-cent.json", overrides=ov)
    engine = BacktestEngine(profile=cent, config=BacktestConfig(timeframe="D1"))

    ns_df = generate_synthetic_ohlc(n_bars=120, seed=11)
    ns_df["ts"] = ns_df["ts"].dt.as_unit("ns")
    us_df = generate_synthetic_ohlc(n_bars=120, start_price=30000.0, seed=12)
    us_df["ts"] = us_df["ts"].dt.as_unit("us")
    assert str(ns_df["ts"].dtype) == "datetime64[ns, UTC]"
    assert str(us_df["ts"].dtype) == "datetime64[us, UTC]"

    mixed = engine.run({"EURUSD": ns_df, "USDJPY": us_df}, T01TSMOMStrategy(lookback_bars=20))
    reference = engine.run(
        {"EURUSD": ns_df, "USDJPY": us_df.assign(ts=us_df["ts"].dt.as_unit("ns"))},
        T01TSMOMStrategy(lookback_bars=20),
    )

    years = {pt.ts.year for pt in mixed.equity_curve}
    assert years == {pt.ts.year for pt in reference.equity_curve}
    assert min(years) >= 2022
    assert len(mixed.equity_curve) == len(ns_df)
    assert [pt.ts for pt in mixed.equity_curve] == [pt.ts for pt in reference.equity_curve]
    assert [pt.equity_usd for pt in mixed.equity_curve] == [
        pt.equity_usd for pt in reference.equity_curve
    ]
    assert [(t.entry_ts, t.exit_ts) for t in mixed.trades] == [
        (t.entry_ts, t.exit_ts) for t in reference.trades
    ]

    ok, msg = verify_no_lookahead(
        engine, {"EURUSD": ns_df, "USDJPY": us_df}, lambda: T01TSMOMStrategy(lookback_bars=20)
    )
    assert ok, msg


def test_loader_validation_normalises_timestamps_to_ns_utc() -> None:
    from apexbt.data import validate_ohlc_dataframe

    df = generate_synthetic_ohlc(n_bars=30, seed=3)
    df["ts"] = df["ts"].dt.as_unit("us")
    out = validate_ohlc_dataframe(df)
    assert str(out["ts"].dtype) == "datetime64[ns, UTC]"
    assert out["ts"].iloc[0] == df["ts"].iloc[0]
