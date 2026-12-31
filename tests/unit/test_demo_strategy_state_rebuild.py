"""Demo loop strategy-state rebuild and per-book lookback (NB lookback fix)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_demo_trading_runner import _demo_config

from apex.config import Environment
from apex.domain import Bar, Timeframe
from apex.runtime.pipeline import (
    ApexPipeline,
    clone_fresh_strategy,
    replay_strategy_state,
)
from apex.runtime.replay import (
    DEFAULT_LOOKBACK_BARS,
    STRATEGY_LOOKBACK_BARS,
    book_lookback_bars,
)
from apex.strategies.factory import build_shadow_strategy_registry
from apex.strategies.interfaces import StrategyContext

pytestmark = pytest.mark.unit

BOOKS = (
    ("T09_BTC_D1_CENT", "BTCUSD", Timeframe.D1),
    ("T09_BTC_H4_CENT", "BTCUSD", Timeframe.H4),
    ("T09_BTC_H1_CENT", "BTCUSD", Timeframe.H1),
    ("P1_NZDJPY_SQZ_H4_STD", "NZDJPY", Timeframe.H4),
    ("P1_XAUUSD_T09_H4_CENT", "XAUUSD", Timeframe.H4),
    ("P2_BTCUSD_ROC_H4_CENT", "BTCUSD", Timeframe.H4),
    ("P3_BTCUSD_VOLEXP_H4_CENT", "BTCUSD", Timeframe.H4),
    ("P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20", "USDJPY", Timeframe.M15),
)

_STEP = {
    Timeframe.D1: timedelta(days=1),
    Timeframe.H4: timedelta(hours=4),
    Timeframe.H1: timedelta(hours=1),
    Timeframe.M15: timedelta(minutes=15),
}


def _bars(symbol: str, timeframe: Timeframe, n: int) -> list[Bar]:
    """Deterministic synthetic series with trends, ranges and volatility shifts."""
    out: list[Bar] = []
    price = 100.0 if symbol != "BTCUSD" else 30000.0
    start = datetime(2024, 1, 1, tzinfo=UTC)
    for i in range(n):
        drift = 0.004 * math.sin(i / 37.0) + 0.002 * math.sin(i / 211.0)
        wiggle = 0.006 * math.sin(i * 1.7) + 0.003 * math.cos(i * 0.37)
        open_ = price
        close = price * (1.0 + drift + wiggle)
        span = abs(close - open_) + price * (0.003 + 0.002 * abs(math.sin(i / 53.0)))
        high = max(open_, close) + span * 0.5
        low = min(open_, close) - span * 0.5
        out.append(
            Bar(
                symbol=symbol,
                timeframe=timeframe,
                timestamp=start + i * _STEP[timeframe],
                open=open_,
                high=high,
                low=low,
                close=close,
                volume=100.0,
            )
        )
        price = close
    return out


def _sig(signal: object) -> tuple[int, str | None] | None:
    if signal is None:
        return None
    return (signal.direction, signal.tag)  # type: ignore[attr-defined]


def _reference(
    strategy_id: str, symbol: str, tf: Timeframe, bars: list[Bar]
) -> list[tuple[int, str | None] | None]:
    strategy = build_shadow_strategy_registry().get(strategy_id)
    return [
        _sig(
            strategy.generate_signal(
                StrategyContext(
                    symbol=symbol,
                    timeframe=tf,
                    bars=bars[: i + 1],
                    regime_label="UNKNOWN",
                )
            )
        )
        for i in range(len(bars))
    ]


def test_clone_fresh_strategy_is_independent() -> None:
    registry = build_shadow_strategy_registry()
    for strategy_id, symbol, tf in BOOKS:
        original = registry.get(strategy_id)
        clone = clone_fresh_strategy(original)
        assert clone is not original
        assert type(clone) is type(original)
        bars = _bars(symbol, tf, 50)
        clone.generate_signal(StrategyContext(symbol=symbol, timeframe=tf, bars=bars))
        for key, value in vars(original).items():
            if isinstance(value, (list, dict)):
                assert getattr(clone, key) is not value, key


def test_per_book_lookback_covers_strategy_history_needs() -> None:
    assert DEFAULT_LOOKBACK_BARS == 300
    assert book_lookback_bars("T09_BTC_D1_CENT", 300) == 300
    assert book_lookback_bars("P1_XAUUSD_T09_H4_CENT", 300) == 300
    # H1 T09 channel is 384 bars; ROC trend SMA is 100 days of H4 (600 bars).
    assert book_lookback_bars("T09_BTC_H1_CENT", 300) >= 386
    assert book_lookback_bars("P2_BTCUSD_ROC_H4_CENT", 300) >= 602
    assert book_lookback_bars("P3_BTCUSD_VOLEXP_H4_CENT", 300) > 300
    # An explicitly larger base lookback is never reduced.
    for strategy_id in STRATEGY_LOOKBACK_BARS:
        assert book_lookback_bars(strategy_id, 5000) == 5000


@pytest.mark.parametrize(("strategy_id", "symbol", "tf"), BOOKS)
def test_rebuilt_state_matches_continuous_evaluation(
    strategy_id: str, symbol: str, tf: Timeframe
) -> None:
    bars = _bars(symbol, tf, 2400)
    reference = _reference(strategy_id, symbol, tf, bars)
    lookback = book_lookback_bars(strategy_id, DEFAULT_LOOKBACK_BARS)
    prototype = build_shadow_strategy_registry().get(strategy_id)
    mismatches = 0
    fresh_once_mismatches = 0
    for i in range(len(bars) - 300, len(bars)):
        window = bars[max(0, i + 1 - lookback) : i + 1]
        rebuilt = replay_strategy_state(
            prototype,
            symbol=symbol,
            timeframe=tf,
            bars=window,
            regime_label="UNKNOWN",
        )
        mismatches += _sig(rebuilt) != reference[i]
        fresh = build_shadow_strategy_registry().get(strategy_id)
        once = fresh.generate_signal(
            StrategyContext(
                symbol=symbol,
                timeframe=tf,
                bars=bars[max(0, i + 1 - 300) : i + 1],
                regime_label="UNKNOWN",
            )
        )
        fresh_once_mismatches += _sig(once) != reference[i]
    assert mismatches == 0
    # The pre-fix behaviour (fresh instance, one call) differs on this series,
    # so the test would catch a regression back to it.
    assert fresh_once_mismatches > 0
    # The prototype itself is never advanced by the rebuild.
    assert vars(prototype) == vars(build_shadow_strategy_registry().get(strategy_id))


def test_pipeline_rebuild_flag_changes_emitted_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Signal generation does not depend on broker mode; use simulated mode so
    # the test never needs the demo interlock or the MT5 write bridge.
    monkeypatch.delenv("APEX_DEMO_ORDERS_ENABLED", raising=False)
    cfg = _demo_config(
        tmp_path,
        environment=Environment.SHADOW,
        broker_mode="simulated",
        live_broker_enabled=False,
    )
    book = cfg.books[0]
    bars = _bars(book.symbol, book.timeframe, 1200)
    reference = _reference(book.strategy_id, book.symbol, book.timeframe, bars)
    checked = 0
    for i in range(len(bars) - 40, len(bars)):
        window = bars[max(0, i + 1 - 300) : i + 1]
        rebuilt_cfg = cfg.model_copy(
            update={
                "monitoring": cfg.monitoring.model_copy(
                    update={"state_dir": str(tmp_path / f"rebuilt-{i}")}
                )
            }
        )
        pipe = ApexPipeline(rebuilt_cfg, rebuild_strategy_state=True)
        report = pipe.step(
            {book.symbol: window},
            as_of=bars[i].timestamp,
            skip_staleness_check=True,
        )
        emitted = [_sig(s) for s in report.signals_emitted]
        expected = [] if reference[i] is None else [reference[i]]
        assert emitted == expected, (i, emitted, expected)
        checked += 1
    assert checked == 40
