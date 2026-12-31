"""Config-driven feed selection for `apex run-shadow`.

All live sources are fakes. These tests never contact the MT5 bridge or Binance.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.data import BinancePublicFeed, MT5MarketDataFeed
from apex.domain import Timeframe
from apex.runtime import BookRuntimeConfig, MonitoringRuntimeConfig, RuntimeConfig
from apex.runtime.feeds import (
    FeedConfigurationError,
    build_configured_feeds,
    live_feed_symbols,
)
from apex.runtime.replay import run_shadow_loop


def _book(
    book_id: str,
    symbol: str,
    source: str,
    *,
    fx_symbol: str | None = None,
    strategy_id: str = "P1_XAUUSD_T09_H4_CENT",
) -> BookRuntimeConfig:
    return BookRuntimeConfig(
        book_id=book_id,
        strategy_id=strategy_id,
        symbol=symbol,
        timeframe=Timeframe.H1,
        data_source=source,  # type: ignore[arg-type]
        fx_symbol=fx_symbol,
    )


def _config(tmp_path: Path, *books: BookRuntimeConfig) -> RuntimeConfig:
    return RuntimeConfig(
        books=books,
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
    )


class _FakeMT5Client:
    def __init__(self) -> None:
        self.requested: list[str] = []

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        return True

    def symbol_info(self, symbol: str) -> Mapping[str, object] | None:
        return {"point": 0.00001}

    def symbol_info_tick(self, symbol: str) -> Mapping[str, object] | None:
        return {"time": int(datetime.now(UTC).timestamp())}

    def copy_rates_from_pos(
        self, symbol: str, timeframe: str, start_pos: int, count: int
    ) -> Sequence[Mapping[str, object]] | None:
        self.requested.append(symbol)
        end = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        rows: list[Mapping[str, object]] = []
        for i in range(count, 0, -1):
            ts = end - timedelta(hours=i)
            rows.append(
                {
                    "time": int(ts.timestamp()),
                    "open": 1.1,
                    "high": 1.101,
                    "low": 1.099,
                    "close": 1.1005,
                    "tick_volume": 10,
                    "spread": 8,
                }
            )
        return rows

    def close(self) -> None:
        return None


def test_historical_default_builds_no_live_feeds(tmp_path: Path) -> None:
    cfg = _config(tmp_path, _book("B1", "EURUSD", "historical"))
    assert build_configured_feeds(cfg) == {}
    assert live_feed_symbols(cfg) == frozenset()


def test_data_source_selects_mt5_and_binance_feeds(tmp_path: Path) -> None:
    cfg = _config(
        tmp_path,
        _book("B1", "EURUSD", "mt5", fx_symbol="USDJPY"),
        _book("B2", "BTCUSD", "binance"),
        _book("B3", "GBPUSD", "historical"),
    )
    built = build_configured_feeds(cfg, mt5_client_factory=_FakeMT5Client)
    assert set(built) == {"EURUSD", "USDJPY", "BTCUSD"}
    assert isinstance(built["EURUSD"], MT5MarketDataFeed)
    assert built["USDJPY"] is built["EURUSD"]
    assert isinstance(built["BTCUSD"], BinancePublicFeed)
    assert live_feed_symbols(cfg) == frozenset({"EURUSD", "USDJPY", "BTCUSD"})


def test_conflicting_sources_for_one_symbol_are_rejected(tmp_path: Path) -> None:
    cfg = _config(
        tmp_path,
        _book("B1", "BTCUSD", "binance"),
        _book("B2", "BTCUSD", "mt5"),
    )
    with pytest.raises(FeedConfigurationError, match="conflicting"):
        build_configured_feeds(cfg)


def test_shadow_loop_reads_fake_mt5_bridge(tmp_path: Path) -> None:
    client = _FakeMT5Client()
    cfg = _config(tmp_path, _book("B1", "XAUUSD", "mt5"))
    reports = run_shadow_loop(cfg, max_cycles=1, mt5_client_factory=lambda: client)
    assert len(reports) == 1
    assert "XAUUSD" in client.requested
    assert reports[0].bars_ingested > 0


def test_shadow_loop_historical_still_runs(tmp_path: Path) -> None:
    cfg = _config(tmp_path, _book("B1", "EURUSD", "historical"))
    reports = run_shadow_loop(cfg, max_cycles=1)
    assert len(reports) == 1


def test_live_feed_failure_fails_closed(tmp_path: Path) -> None:
    cfg = _config(
        tmp_path,
        _book("B1", "BTCUSD", "binance", strategy_id="T09_BTC_H1_CENT"),
    )

    def broken(_url: str, _timeout: float) -> object:
        raise OSError("network down")

    reports = run_shadow_loop(cfg, max_cycles=1, binance_http_get=broken)
    assert len(reports) == 1
    assert reports[0].bars_ingested == 0
    assert reports[0].dq_passed_by_symbol.get("BTCUSD") is False
    assert reports[0].orders_submitted == ()
