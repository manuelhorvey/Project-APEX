"""Unit tests for the GSRFilteredStrategy shadow-state desync (Gate 3B audit issue 1).

The original wrapper calls ``inner.generate_signals()`` first and only afterwards drops the
entries the gold/silver filter blocks. The inner strategy has already recorded those entries in
its own shadow position, so it believes it holds trades that were never opened.

Run with the harness environment:
    cd research/gate3/harness && uv run --no-sync pytest \
        research/gate3b/fixes/metals/test_gsr_filter_state.py
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ORIG_PATH = HERE.parents[1] / "metals" / "strategies.py"


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


orig = _load("metals_strategies_orig", ORIG_PATH)
fixed = _load("metals_strategies_fixed", HERE / "strategies.py")

from apexbt.broker import load_profile  # noqa: E402
from apexbt.config import BacktestConfig, CostConfig, ResearchOverrides, RiskConfig  # noqa: E402
from apexbt.data import default_profiles_dir  # noqa: E402
from apexbt.engine import BacktestEngine  # noqa: E402
from apexbt.strategy import BarHistoryView  # noqa: E402


def _frame(closes: list[float], start: datetime) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = np.concatenate([[c[0]], c[:-1]])
    return pd.DataFrame(
        {
            "ts": [start + timedelta(hours=4 * i) for i in range(len(c))],
            "open": o,
            "high": np.maximum(o, c) + 0.05,
            "low": np.minimum(o, c) - 0.05,
            "close": c,
            "volume": 1.0,
            "spread": 0.0,
        }
    )


def _scenario() -> dict[str, pd.DataFrame]:
    """Gold rises, dips, then rises again; silver falls for 80 bars and then rises.

    While silver is falling, metal_agree blocks gold longs, so gold's first long signal is
    blocked. Once silver rises, gold longs are allowed.
    """
    gold: list[float] = []
    silver: list[float] = []
    for i in range(160):
        if i < 60:
            gold.append(2000 + 2.0 * i)
        elif i < 90:
            gold.append(2120 - 3.0 * (i - 60))
        else:
            gold.append(2030 + 2.5 * (i - 90))
        silver.append(25 - 0.03 * i if i < 80 else 22.6 + 0.08 * (i - 80))
    start = datetime(2020, 1, 1, tzinfo=UTC)
    return {"XAUUSD": _frame(gold, start), "XAGUSD": _frame(silver, start)}


def _views(data: dict[str, pd.DataFrame], i: int) -> dict[str, BarHistoryView]:
    out: dict[str, BarHistoryView] = {}
    for sym, df in data.items():
        out[sym] = BarHistoryView(
            ts=df["ts"].values,
            open_=df["open"].to_numpy(),
            high=df["high"].to_numpy(),
            low=df["low"].to_numpy(),
            close=df["close"].to_numpy(),
            volume=df["volume"].to_numpy(),
            spread=df["spread"].to_numpy(),
            end_exclusive=i + 1,
        )
    return out


def _drive(mod: Any) -> list[tuple[int, list[int], int]]:
    """Feed every bar through the wrapper; return (bar, emitted directions, inner shadow pos)."""
    inner = mod.T01MetalsTSMOM(
        "XAUUSD", lookback=5, exit_mode="atr_trail", stop_atr_mult=2.0
    )
    wrapper = mod.GSRFilteredStrategy(
        inner, "XAUUSD", filter_mode="metal_agree", ema_len=50
    )
    data = _scenario()
    log: list[tuple[int, list[int], int]] = []
    for i in range(len(data["XAUUSD"])):
        ts = data["XAUUSD"]["ts"].iloc[i].to_pydatetime()
        sigs = wrapper.generate_signals(ts, _views(data, i))
        log.append((i, [int(s.direction) for s in sigs], int(inner._pos_dir)))
    return log


def _engine() -> BacktestEngine:
    ov = ResearchOverrides(volume_step_fallback=0.01)
    cent = load_profile(
        default_profiles_dir() / "exness-standard-cent.json", overrides=ov
    )
    cfg = BacktestConfig(
        timeframe="H4",
        bars_per_year=1512.0,
        risk=RiskConfig(include_costs_in_risk_budget=False),
        costs=CostConfig(
            default_spread_price_units={"XAUUSD": 0.0, "XAGUSD": 0.0},
            default_slippage_spread_frac=0.0,
        ),
    )
    return BacktestEngine(profile=cent, config=cfg)


def _engine_trades(mod: Any, data: dict[str, pd.DataFrame]) -> list[Any]:
    inner = mod.T01MetalsTSMOM(
        "XAUUSD", lookback=5, exit_mode="atr_trail", stop_atr_mult=2.0
    )
    wrapper = mod.GSRFilteredStrategy(
        inner, "XAUUSD", filter_mode="metal_agree", ema_len=50
    )
    return list(_engine().run(data, wrapper).trades)


def test_bug_original_wrapper_records_blocked_entry_in_inner_state() -> None:
    log = _drive(orig)
    phantom = [(i, dirs, pos) for i, dirs, pos in log if not dirs and pos != 0]
    assert phantom, "expected the original wrapper to leave a phantom inner position"
    # The inner strategy later emits an exit for the phantom trade it never opened.
    assert any(dirs == [0] for _, dirs, _ in log)


def test_fix_blocked_entries_leave_inner_state_flat() -> None:
    log = _drive(fixed)
    emitted_pos = 0
    for _, dirs, inner_pos in log:
        for d in dirs:
            emitted_pos = d
        # Inner shadow position always equals the position implied by emitted signals.
        assert inner_pos == emitted_pos


def test_fix_enters_when_filter_later_allows_and_original_misses_it() -> None:
    data = _scenario()
    orig_trades = _engine_trades(orig, data)
    fixed_trades = _engine_trades(fixed, data)
    assert len(orig_trades) == 0
    assert len(fixed_trades) > 0
    assert all(t.symbol == "XAUUSD" for t in fixed_trades)


def test_fix_passes_allowed_entries_through_unchanged() -> None:
    """When the filter allows an entry, the fixed wrapper emits exactly what the inner emits."""
    data = _scenario()
    inner_probe = fixed.T01MetalsTSMOM(
        "XAUUSD", lookback=5, exit_mode="atr_trail", stop_atr_mult=2.0
    )
    inner = fixed.T01MetalsTSMOM(
        "XAUUSD", lookback=5, exit_mode="atr_trail", stop_atr_mult=2.0
    )
    wrapper = fixed.GSRFilteredStrategy(inner, "XAUUSD", "metal_agree", 50)
    checked = 0
    for i in range(len(data["XAUUSD"])):
        ts = data["XAUUSD"]["ts"].iloc[i].to_pydatetime()
        raw = inner_probe.generate_signals(ts, _views(data, i))
        out = wrapper.generate_signals(ts, _views(data, i))
        raw_entries = [s for s in raw if s.direction != 0]
        if raw_entries and all(
            wrapper._allow_direction(s.direction, _views(data, i)) for s in raw_entries
        ):
            assert [(s.direction, s.tag) for s in out] == [
                (s.direction, s.tag) for s in raw
            ]
            checked += 1
        # Keep the probe on the same path as the wrapped inner strategy.
        inner_probe.__dict__.clear()
        inner_probe.__dict__.update(inner.__dict__)
    assert checked > 0
