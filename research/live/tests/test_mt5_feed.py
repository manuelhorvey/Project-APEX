"""Offline tests for the MT5 bridge feed adapter (fake bridge, no network)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from apexlive.feed import FeedError
from apexlive.mt5_feed import Mt5BridgeAdapter, server_wall_to_utc


class FakeBridge:
    def __init__(
        self,
        bars: list[dict[str, Any]],
        *,
        point: float = 0.00001,
        tick_time: int | None = None,
        fail_times: int = 0,
    ) -> None:
        self.bars = bars
        self.point = point
        self.tick_time = tick_time
        self.fail_times = fail_times
        self.closed = False
        self.calls = 0

    def initialize_from_env(self) -> object:
        return {"ok": True}

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        return True

    def symbol_info(self, symbol: str) -> dict[str, Any] | None:
        return {"point": self.point}

    def symbol_info_tick(self, symbol: str) -> dict[str, Any] | None:
        if self.tick_time is None:
            return None
        return {"time": self.tick_time}

    def _maybe_fail(self) -> None:
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ConnectionError("bridge down")

    def copy_rates_from_pos(
        self, symbol: str, timeframe: str, start_pos: int, count: int
    ) -> list[dict[str, Any]]:
        self._maybe_fail()
        return list(self.bars[-count:])

    def copy_rates_range(
        self,
        symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> list[dict[str, Any]]:
        self._maybe_fail()
        out = []
        for row in self.bars:
            ts = row["time"]
            if start <= ts <= end:
                out.append(row)
        return out

    def close(self) -> None:
        self.closed = True


def _bar(
    ts: datetime,
    o: float,
    h: float,
    low: float,
    c: float,
    spread: int = 6,
) -> dict[str, Any]:
    return {
        "time": ts,
        "open": o,
        "high": h,
        "low": low,
        "close": c,
        "tick_volume": 10,
        "spread": spread,
    }


def test_drops_forming_bar_and_converts_spread_to_price() -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    t1 = t0 + timedelta(hours=1)
    now = t1 + timedelta(minutes=20)
    bridge = FakeBridge(
        [
            _bar(t0, 1.10, 1.11, 1.09, 1.105, spread=6),
            _bar(t1, 1.105, 1.12, 1.10, 1.11, spread=8),
        ]
    )
    adapter = Mt5BridgeAdapter(
        bridge_factory=lambda: bridge,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
    )
    bars = adapter.fetch_closed_bars("EURUSD", "H1", limit=10)
    assert len(bars) == 1
    assert bars[0].open_time == t0
    assert bars[0].spread == pytest.approx(6 * 0.00001)
    assert bars[0].source == "exness_mt5_bridge"
    assert bars[0].close_time == t0 + timedelta(hours=1)


def test_server_offset_shifts_timestamps_to_utc() -> None:
    # Server wall clock is UTC+2, so a bar labelled 12:00 server is 10:00 UTC.
    server_open = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    now = datetime(2026, 12, 25, 12, 30, tzinfo=UTC)
    bridge = FakeBridge([_bar(server_open, 1.1, 1.2, 1.0, 1.15)])
    adapter = Mt5BridgeAdapter(
        bridge_factory=lambda: bridge,
        server_utc_offset_hours=2.0,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
    )
    bars = adapter.fetch_closed_bars("EURUSD", "H1", limit=5)
    assert len(bars) == 1
    assert bars[0].open_time == datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    assert server_wall_to_utc(server_open, 2.0) == bars[0].open_time


def test_duplicates_are_removed_and_gaps_reported() -> None:
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    t2 = t0 + timedelta(hours=2)
    now = t0 + timedelta(hours=4)
    bridge = FakeBridge(
        [
            _bar(t0, 1.1, 1.2, 1.0, 1.15),
            _bar(t0, 1.1, 1.2, 1.0, 1.16),
            _bar(t2, 1.16, 1.18, 1.15, 1.17),
        ]
    )
    adapter = Mt5BridgeAdapter(
        bridge_factory=lambda: bridge,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
    )
    bars = adapter.fetch_closed_bars("EURUSD", "H1", limit=10)
    assert [b.open_time for b in bars] == [t0, t2]
    assert bars[0].close == 1.16
    assert adapter.last_quality is not None
    assert adapter.last_quality.duplicates_removed == 1
    assert len(adapter.last_quality.gaps) == 1
    assert adapter.last_quality.gaps[0].missing_bars == 1


def test_poll_returns_only_bars_after_last_open() -> None:
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    rows = [_bar(t0 + timedelta(minutes=15 * i), 1.1, 1.2, 1.0, 1.15) for i in range(4)]
    now = t0 + timedelta(hours=2)
    bridge = FakeBridge(rows)
    adapter = Mt5BridgeAdapter(
        bridge_factory=lambda: bridge,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
    )
    bars = adapter.poll_new_closed_bars("EURUSD", "M15", last_open_time=t0 + timedelta(minutes=15))
    assert [b.open_time for b in bars] == [
        t0 + timedelta(minutes=30),
        t0 + timedelta(minutes=45),
    ]


def test_reconnects_after_transient_bridge_failure() -> None:
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    now = t0 + timedelta(days=2)
    created: list[FakeBridge] = []

    def factory() -> FakeBridge:
        bridge = FakeBridge(
            [_bar(t0, 1.1, 1.2, 1.0, 1.15)],
            fail_times=1 if not created else 0,
        )
        created.append(bridge)
        return bridge

    adapter = Mt5BridgeAdapter(
        bridge_factory=factory,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
        max_retries=3,
    )
    bars = adapter.fetch_closed_bars("WTI", "D1", limit=5)
    assert len(bars) == 1
    assert adapter.reconnects >= 1
    assert len(created) >= 2


def test_raises_feed_error_when_bridge_stays_down() -> None:
    def factory() -> FakeBridge:
        return FakeBridge([], fail_times=99)

    adapter = Mt5BridgeAdapter(
        bridge_factory=factory,
        clock_fn=lambda: datetime(2026, 12, 25, tzinfo=UTC),
        sleep_fn=lambda _: None,
        max_retries=2,
    )
    with pytest.raises(FeedError):
        adapter.fetch_closed_bars("EURUSD", "H1", limit=5)


def test_fresh_btc_tick_measures_clock_skew() -> None:
    now = datetime(2026, 12, 25, 14, 55, 10, tzinfo=UTC)
    tick = int(datetime(2026, 12, 25, 14, 55, 9, tzinfo=UTC).timestamp())
    bridge = FakeBridge([], tick_time=tick)
    adapter = Mt5BridgeAdapter(
        bridge_factory=lambda: bridge,
        clock_fn=lambda: now,
        sleep_fn=lambda _: None,
    )
    skew = adapter.measure_clock_skew_ms()
    assert skew == pytest.approx(-1000.0)
