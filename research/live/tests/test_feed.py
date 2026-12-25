"""Offline unit tests for apexlive.feed (no network)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from apexlive.feed import (
    BarStore,
    BinancePublicAdapter,
    FeedBar,
    FeedError,
    validate_bars,
)


def _kline(
    open_ms: int, close_ms: int, o: float, h: float, lo: float, c: float, v: float
) -> list[object]:
    return [open_ms, str(o), str(h), str(lo), str(c), str(v), close_ms, "0", 10, "0", "0", "0"]


def test_binance_filters_unclosed_bar_and_measures_skew() -> None:
    t0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    t0_ms = int(t0.timestamp() * 1000)
    t1_ms = t0_ms + 3600_000
    server_ms = t1_ms + 120_000  # 2 minutes into the second bar -> bar 1 is still open

    def fake_http(url: str, timeout_s: float) -> tuple[int, str]:
        if "/api/v3/time" in url:
            return 200, json.dumps({"serverTime": server_ms})
        if "/api/v3/klines" in url:
            rows = [
                _kline(t0_ms, t0_ms + 3599_999, 50000, 50500, 49900, 50400, 120.5),
                _kline(t1_ms, t1_ms + 3599_999, 50400, 50600, 50300, 50550, 40.0),
            ]
            return 200, json.dumps(rows)
        return 404, "{}"

    adapter = BinancePublicAdapter(
        endpoints=("https://data-api.binance.vision",),
        http_get=fake_http,
        sleep_fn=lambda _: None,
        clock_ms_fn=lambda: server_ms - 250,
    )
    bars = adapter.fetch_closed_bars("BTCUSD", "H1", limit=10)
    assert len(bars) == 1
    assert bars[0].symbol == "BTCUSD"
    assert bars[0].open_time == t0
    assert bars[0].close == 50400.0
    assert adapter.last_clock_skew_ms == 250.0


def test_binance_failover_from_451_and_retry_on_503() -> None:
    calls: list[str] = []
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    t0_ms = int(t0.timestamp() * 1000)
    server_ms = t0_ms + 90_000_000

    def fake_http(url: str, timeout_s: float) -> tuple[int, str]:
        calls.append(url)
        if url.startswith("https://api.binance.com"):
            return 451, '{"code":0,"msg":"restricted"}'
        if "/api/v3/time" in url and len([c for c in calls if "/api/v3/time" in c]) == 2:
            return 503, '{"msg":"busy"}'
        if "/api/v3/time" in url:
            return 200, json.dumps({"serverTime": server_ms})
        rows = [_kline(t0_ms, t0_ms + 86399_999, 50000, 51000, 49500, 50800, 1000.0)]
        return 200, json.dumps(rows)

    adapter = BinancePublicAdapter(
        endpoints=("https://api.binance.com", "https://data-api.binance.vision"),
        http_get=fake_http,
        sleep_fn=lambda _: None,
        clock_ms_fn=lambda: server_ms,
    )
    bars = adapter.fetch_closed_bars("BTCUSD", "D1", limit=5)
    assert len(bars) == 1
    assert bars[0].close == 50800.0


def test_binance_raises_when_all_endpoints_fail() -> None:
    adapter = BinancePublicAdapter(
        endpoints=("https://bad1.local", "https://bad2.local"),
        http_get=lambda url, t: (503, "down"),
        sleep_fn=lambda _: None,
        max_retries=2,
    )
    with pytest.raises(FeedError):
        adapter.fetch_server_time_ms()


def test_validate_bars_detects_duplicates_gaps_and_invalid_ohlc() -> None:
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    b0 = FeedBar("BTCUSD", "H1", t0, t0 + timedelta(seconds=3599), 100, 110, 95, 105, 10)
    b0_dup = FeedBar("BTCUSD", "H1", t0, t0 + timedelta(seconds=3599), 100, 110, 95, 106, 11)
    # Missing t0+1h, next bar at t0+2h
    t2 = t0 + timedelta(hours=2)
    b2 = FeedBar("BTCUSD", "H1", t2, t2 + timedelta(seconds=3599), 106, 112, 104, 110, 12)
    # Invalid OHLC (high < close)
    t3 = t0 + timedelta(hours=3)
    b_bad = FeedBar("BTCUSD", "H1", t3, t3 + timedelta(seconds=3599), 110, 105, 100, 112, 5)

    cleaned, report = validate_bars([b2, b0, b0_dup, b_bad], "H1", clock_skew_ms=100.0)
    assert len(cleaned) == 2
    assert cleaned[0].open_time == t0
    assert cleaned[0].close == 106.0
    assert report.duplicates_removed == 1
    assert report.invalid_ohlc_count == 1
    assert len(report.gaps) == 1
    assert report.gaps[0].missing_bars == 1
    assert not report.is_healthy


def test_bar_store_sqlite_and_parquet_roundtrip(tmp_path: Path) -> None:
    t0 = datetime(2026, 12, 25, 0, 0, tzinfo=UTC)
    t1 = t0 + timedelta(hours=4)
    bars = [
        FeedBar("BTCUSD", "H4", t0, t0 + timedelta(seconds=14399), 50000, 50500, 49800, 50200, 50),
        FeedBar("BTCUSD", "H4", t1, t1 + timedelta(seconds=14399), 50200, 50900, 50100, 50700, 65),
    ]
    store = BarStore(tmp_path)
    assert store.upsert_bars(bars) == 2
    # Upsert duplicate should not duplicate rows
    assert store.upsert_bars([bars[0]]) == 1
    loaded = store.load_bars("BTCUSD", "H4")
    assert len(loaded) == 2
    assert store.latest_open_time("BTCUSD", "H4") == t1

    pq_path = tmp_path / "parquet" / "BTCUSD_H4.parquet"
    assert pq_path.exists()
    df = pd.read_parquet(pq_path)
    assert list(df.columns) == ["ts", "open", "high", "low", "close", "volume", "spread"]
    assert len(df) == 2
