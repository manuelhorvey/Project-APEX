"""Unit and failure-mode tests for apex.data (feeds, store, historical, DQ gate)."""

from __future__ import annotations

import json
import sys
import types
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from apex.data import (
    DQ_BAD_OHLC,
    DQ_CLOCK_SKEW,
    DQ_EMPTY_BARS,
    DQ_FEED_UNHEALTHY,
    DQ_GAP_OPEN_MARKET,
    DQ_STALE_FEED,
    NS_PER_SECOND,
    BinancePublicFeed,
    FailClosedDataQualityGate,
    HistoricalBarLoader,
    MT5MarketDataFeed,
    SessionSchedule,
    SqliteBarStore,
    assert_data_healthy,
    get_timeframe_spec,
    is_expected_closure_gap,
    is_market_closed_for_staleness,
    load_manifest,
    normalize_timestamp_ns,
    ns_to_utc_datetime,
    parse_timeframe,
    resolve_dataset_path,
    server_wall_to_utc,
    validate_bars,
    validate_ohlc_sequence,
)
from apex.domain import Bar, DataQualityError, Timeframe
from apex.observability import MetricsRegistry


def _make_bar(
    ts: datetime,
    *,
    symbol: str = "BTCUSD",
    tf: Timeframe = Timeframe.H1,
    price: float = 100.0,
    spread: float | None = 0.05,
) -> Bar:
    return Bar(
        symbol=symbol,
        timeframe=tf,
        timestamp=ts,
        open=price,
        high=price + 2.0,
        low=price - 1.0,
        close=price + 1.0,
        volume=50.0,
        spread=spread,
    )


# ---------------------------------------------------------------------------
# Timeframes & nanosecond-UTC normalization
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_timeframes_and_ns_utc_normalization() -> None:
    assert parse_timeframe("h4") is Timeframe.H4
    assert parse_timeframe(Timeframe.D1) is Timeframe.D1
    spec = get_timeframe_spec("M15")
    assert spec.duration_seconds == 900
    assert spec.binance_interval == "15m"

    dt = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)
    ns = normalize_timestamp_ns(dt)
    assert ns == int(dt.timestamp()) * NS_PER_SECOND
    assert ns_to_utc_datetime(ns) == dt

    # Mixed resolution inputs normalize to the exact same ns integer.
    assert normalize_timestamp_ns("2026-06-15T12:00:00Z") == ns
    assert normalize_timestamp_ns(int(dt.timestamp())) == ns
    assert normalize_timestamp_ns(int(dt.timestamp()) * 1_000) == ns
    assert normalize_timestamp_ns(int(dt.timestamp()) * 1_000_000) == ns
    assert normalize_timestamp_ns(ns) == ns


@pytest.mark.failure
@pytest.mark.parametrize("bad_ts", ["", "not-a-date", True, object()])
def test_normalize_timestamp_ns_rejects_invalid_inputs(bad_ts: object) -> None:
    with pytest.raises(DataQualityError):
        normalize_timestamp_ns(bad_ts)


@pytest.mark.failure
def test_parse_timeframe_rejects_unknown() -> None:
    with pytest.raises(DataQualityError):
        parse_timeframe("W1")


# ---------------------------------------------------------------------------
# Session calendars & fail-closed DataQualityGate
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_session_calendars_weekend_holiday_and_crypto() -> None:
    fri = datetime(2026, 6, 12, 20, 0, tzinfo=UTC)  # Friday
    sun = datetime(2026, 6, 14, 22, 0, tzinfo=UTC)  # Sunday reopen
    assert is_expected_closure_gap("EURUSD", fri, sun) is True
    assert is_expected_closure_gap("BTCUSD", fri, sun) is False

    # Mid-week gap on FX is NOT an expected closure.
    tue1 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    tue2 = datetime(2026, 6, 16, 14, 0, tzinfo=UTC)
    assert is_expected_closure_gap("EURUSD", tue1, tue2) is False

    # Christmas holiday closure vs multi-day outage.
    dec24 = datetime(2026, 12, 24, 18, 0, tzinfo=UTC)
    dec25 = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    dec18 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    assert is_market_closed_for_staleness("XAUUSD", dec25, dec24) is True
    assert is_market_closed_for_staleness("XAUUSD", dec25, dec18) is False
    assert is_market_closed_for_staleness("BTCUSD", dec25, dec24) is False


@pytest.mark.unit
def test_dq_gate_passes_healthy_bars_and_fx_weekend_gap() -> None:
    metrics = MetricsRegistry()
    gate = FailClosedDataQualityGate(metrics=metrics)

    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    bars = [_make_bar(t0 + timedelta(hours=i)) for i in range(4)]
    now = t0 + timedelta(hours=4, minutes=5)
    report = gate.evaluate(bars, now)
    assert report.is_healthy is True
    assert report.reasons == ()
    assert report.gap_count == 0
    assert_data_healthy(report)
    counters = metrics.snapshot()["counters"]
    assert isinstance(counters, dict)
    assert counters["apex.data.dq.passed"] == 1.0

    # FX weekend gap passes without DQ_GAP_OPEN_MARKET.
    fri = datetime(2026, 6, 12, 20, 0, tzinfo=UTC)
    sun = datetime(2026, 6, 14, 22, 0, tzinfo=UTC)
    fx_bars = [
        _make_bar(fri, symbol="EURUSD"),
        _make_bar(sun, symbol="EURUSD"),
    ]
    fx_report = gate.evaluate(fx_bars, sun + timedelta(hours=1, minutes=5))
    assert fx_report.is_healthy is True


@pytest.mark.failure
def test_dq_gate_blocks_all_failure_modes() -> None:
    metrics = MetricsRegistry()
    gate = FailClosedDataQualityGate(
        max_allowed_skew_ms=5_000.0,
        session_schedules={"CUSTOM": SessionSchedule(trades_24_7=True)},
        metrics=metrics,
    )
    now = datetime(2026, 6, 16, 15, 0, tzinfo=UTC)

    # 1. Empty bars + unhealthy feed + clock skew
    r_empty = gate.evaluate(
        (),
        now,
        feed_healthy=False,
        clock_skew_ms=12_000.0,
        symbol="BTCUSD",
        timeframe=Timeframe.H1,
    )
    assert not r_empty.is_healthy
    assert set(r_empty.reasons) == {DQ_FEED_UNHEALTHY, DQ_CLOCK_SKEW, DQ_EMPTY_BARS}
    with pytest.raises(DataQualityError):
        assert_data_healthy(r_empty)

    # 2. Bad OHLC (NaN close)
    bad_bar = Bar(
        "BTCUSD",
        Timeframe.H1,
        now - timedelta(hours=1),
        100.0,
        102.0,
        99.0,
        float("nan"),
        1.0,
    )
    r_bad = gate.evaluate([bad_bar], now)
    assert not r_bad.is_healthy
    assert DQ_BAD_OHLC in r_bad.reasons

    # 3. Open-market gap + stale feed
    t0 = datetime(2026, 6, 16, 8, 0, tzinfo=UTC)
    gapped = [_make_bar(t0), _make_bar(t0 + timedelta(hours=3))]
    r_gap_stale = gate.evaluate(gapped, t0 + timedelta(hours=10))
    assert not r_gap_stale.is_healthy
    assert DQ_GAP_OPEN_MARKET in r_gap_stale.reasons
    assert DQ_STALE_FEED in r_gap_stale.reasons
    assert r_gap_stale.gap_count == 1
    counters = metrics.snapshot()["counters"]
    assert isinstance(counters, dict)
    assert counters["apex.data.dq.blocked"] == 3.0


@pytest.mark.unit
def test_validate_bars_deduplicates_and_sorts() -> None:
    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    t1 = t0 + timedelta(hours=1)
    res = validate_bars(
        [
            _make_bar(t1, price=105.0),
            _make_bar(t0, price=100.0),
            _make_bar(t0, price=101.0),
        ],
        Timeframe.H1,
    )
    assert res.duplicates_removed == 1
    assert len(res.cleaned_bars) == 2
    assert res.cleaned_bars[0].open == 101.0
    assert res.cleaned_bars[1].timestamp == t1


# ---------------------------------------------------------------------------
# SqliteBarStore
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_sqlite_bar_store_idempotent_append_load_and_exports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metrics = MetricsRegistry()
    store = SqliteBarStore(tmp_path / "store", metrics=metrics)
    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    bars = [_make_bar(t0 + timedelta(hours=i), price=100.0 + i) for i in range(3)]

    assert store.append(bars) == 3
    # Re-appending identical bars is idempotent (0 newly inserted).
    assert store.append(bars) == 0
    # Updating a bar updates in place without duplicating.
    updated = _make_bar(t0, price=111.0)
    assert store.append([updated]) == 0

    loaded = store.load("BTCUSD", Timeframe.H1)
    assert len(loaded) == 3
    assert loaded[0].open == 111.0
    assert store.latest_timestamp("BTCUSD", Timeframe.H1) == t0 + timedelta(hours=2)
    assert store.latest_timestamp("EURUSD", Timeframe.H1) is None

    sliced = store.load(
        "BTCUSD",
        Timeframe.H1,
        start=t0 + timedelta(hours=1),
        end=t0 + timedelta(hours=1),
    )
    assert len(sliced) == 1
    assert store.detect_gaps("BTCUSD", Timeframe.H1) == ()

    # JSONL export works with zero external dependencies.
    jsonl_path = store.export_jsonl("BTCUSD", Timeframe.H1)
    assert jsonl_path.exists()
    assert len(jsonl_path.read_text(encoding="utf-8").splitlines()) == 3

    # Parquet export fails cleanly when pyarrow is absent.
    with pytest.raises(DataQualityError, match="pyarrow"):
        store.export_parquet("BTCUSD", Timeframe.H1)

    # Parquet export succeeds when pyarrow is present (faked in sys.modules).
    written: dict[str, object] = {}
    fake_pa = types.ModuleType("pyarrow")
    fake_pa.timestamp = lambda unit, tz: (unit, tz)  # type: ignore[attr-defined]
    fake_pa.float64 = lambda: "float64"  # type: ignore[attr-defined]
    fake_pa.array = lambda vals, type=None: list(vals)  # type: ignore[attr-defined]
    fake_pa.table = lambda cols: cols  # type: ignore[attr-defined]
    fake_pq = types.ModuleType("pyarrow.parquet")

    def _fake_write_table(table: object, path: Path) -> None:
        written["table"] = table
        path.write_bytes(b"PAR1")

    fake_pq.write_table = _fake_write_table  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyarrow", fake_pa)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", fake_pq)

    pq_path = store.export_parquet("BTCUSD", Timeframe.H1)
    assert pq_path.exists()
    assert "table" in written


# ---------------------------------------------------------------------------
# HistoricalBarLoader & manifest
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_historical_loader_manifests_csv_jsonl_and_parquet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "hist"
    data_dir.mkdir()

    # 1. JSONL fixture via list manifest
    jsonl_file = data_dir / "BTCUSD_H1.jsonl"
    jsonl_file.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "ts": "2026-06-16T10:00:00Z",
                        "open": 100.0,
                        "high": 102.0,
                        "low": 99.0,
                        "close": 101.0,
                        "volume": 10.0,
                        "spread": 0.1,
                    }
                ),
                json.dumps(
                    {
                        "ts": "2026-06-16T11:00:00Z",
                        "open": 101.0,
                        "high": 104.0,
                        "low": 100.0,
                        "close": 103.0,
                        "volume": 12.0,
                        "spread": None,
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (data_dir / "manifest.json").write_text(
        json.dumps(
            {
                "symbols": {
                    "BTCUSD": {
                        "H1": {
                            "path": "BTCUSD_H1.jsonl",
                            "source": "fixture",
                            "rows": 2,
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    manifest = load_manifest(data_dir)
    assert ("BTCUSD", Timeframe.H1) in manifest
    assert resolve_dataset_path("BTCUSD", Timeframe.H1, data_dir) == jsonl_file

    loader = HistoricalBarLoader(data_dir, metrics=MetricsRegistry())
    bars = loader.fetch_bars("BTCUSD", Timeframe.H1, limit=1)
    assert len(bars) == 1
    assert bars[0].close == 103.0

    # 2. CSV fixture
    csv_file = data_dir / "EURUSD_D1.csv"
    csv_file.write_text(
        "ts,open,high,low,close,volume,spread\n"
        "2026-06-15T00:00:00Z,1.1000,1.1100,1.0950,1.1050,100,0.0001\n"
        "2026-06-16T00:00:00Z,1.1050,1.1150,1.1000,1.1120,120,\n",
        encoding="utf-8",
    )
    csv_bars = loader.load_range(
        "EURUSD",
        Timeframe.D1,
        start=datetime(2026, 6, 16, 0, 0, tzinfo=UTC),
    )
    assert len(csv_bars) == 1
    assert csv_bars[0].spread is None

    # 3. Parquet fixture via stubbed pyarrow.parquet with mixed-resolution timestamps
    pq_file = data_dir / "XAUUSD_H4.parquet"
    pq_file.write_bytes(b"PAR1")
    fake_pq = types.ModuleType("pyarrow.parquet")

    class _FakeTable:
        def to_pydict(self) -> dict[str, list[object]]:
            return {
                "ts": [
                    int(
                        datetime(2026, 6, 16, 0, 0, tzinfo=UTC).timestamp() * 1_000_000
                    ),
                    int(
                        datetime(2026, 6, 16, 4, 0, tzinfo=UTC).timestamp()
                        * 1_000_000_000
                    ),
                ],
                "open": [2300.0, 2310.0],
                "high": [2315.0, 2320.0],
                "low": [2295.0, 2305.0],
                "close": [2310.0, 2318.0],
                "volume": [50.0, 60.0],
            }

    fake_pq.read_table = lambda _p: _FakeTable()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", fake_pq)
    pq_bars = loader.load_file(pq_file, "XAUUSD", Timeframe.H4)
    assert len(pq_bars) == 2
    assert pq_bars[1].timestamp - pq_bars[0].timestamp == timedelta(hours=4)


@pytest.mark.failure
def test_historical_loader_rejects_bad_schema_and_ordering(tmp_path: Path) -> None:
    loader = HistoricalBarLoader(tmp_path)
    with pytest.raises(DataQualityError):
        loader.fetch_bars("MISSING", Timeframe.H1, 10)
    with pytest.raises(DataQualityError):
        loader.fetch_bars("MISSING", Timeframe.H1, 0)

    t0 = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    with pytest.raises(DataQualityError, match="duplicate"):
        validate_ohlc_sequence([_make_bar(t0), _make_bar(t0)])
    with pytest.raises(DataQualityError, match="strictly increasing"):
        validate_ohlc_sequence([_make_bar(t0 + timedelta(hours=1)), _make_bar(t0)])


# ---------------------------------------------------------------------------
# BinancePublicFeed
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_binance_public_feed_closed_bars_failover_and_skew() -> None:
    now = datetime(2026, 6, 16, 12, 30, tzinfo=UTC)
    calls: list[str] = []

    def _fake_http(url: str, _timeout: float) -> object:
        calls.append(url)
        if url.startswith("https://primary.test"):
            raise OSError("primary down")
        if "/api/v3/time" in url:
            return {"serverTime": int(now.timestamp() * 1000) + 250}
        # Two closed H1 bars (10:00, 11:00) and one still-open bar (12:00)
        t10 = int(datetime(2026, 6, 16, 10, 0, tzinfo=UTC).timestamp() * 1000)
        t11 = int(datetime(2026, 6, 16, 11, 0, tzinfo=UTC).timestamp() * 1000)
        t12 = int(datetime(2026, 6, 16, 12, 0, tzinfo=UTC).timestamp() * 1000)
        return [
            [t10, "100", "105", "99", "104", "10", t11 - 1],
            [t11, "104", "108", "103", "107", "15", t12 - 1],
            [t12, "107", "110", "106", "109", "8", t12 + 3_599_999],
        ]

    metrics = MetricsRegistry()
    feed = BinancePublicFeed(
        endpoints=("https://primary.test", "https://backup.test"),
        max_retries=2,
        backoff_base_s=0.0,
        http_get=_fake_http,
        clock=lambda: now,
        sleep_fn=lambda _s: None,
        metrics=metrics,
    )
    skew = feed.measure_clock_skew_ms()
    assert skew == 250.0
    assert feed.last_clock_skew_ms == 250.0

    bars = feed.fetch_bars("BTCUSD", Timeframe.H1, limit=5)
    assert len(bars) == 2
    assert bars[0].symbol == "BTCUSD"
    assert bars[1].close == 107.0
    assert any("symbol=BTCUSDT" in u for u in calls)


@pytest.mark.failure
def test_binance_public_feed_errors() -> None:
    def _always_fail(_url: str, _timeout: float) -> object:
        raise TimeoutError("timed out")

    feed = BinancePublicFeed(
        endpoints=("https://ep1.test",),
        max_retries=2,
        backoff_base_s=0.0,
        http_get=_always_fail,
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(DataQualityError, match="All Binance REST endpoints failed"):
        feed.fetch_bars("BTCUSD", Timeframe.H1, 5)
    with pytest.raises(DataQualityError, match="positive"):
        feed.fetch_bars("BTCUSD", Timeframe.H1, 0)


# ---------------------------------------------------------------------------
# MT5MarketDataFeed
# ---------------------------------------------------------------------------


class _FakeMT5Client:
    def __init__(self, *, fail_first: bool = False, now: datetime) -> None:
        self.fail_first = fail_first
        self.calls = 0
        self.closed = False
        self.now = now

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        return True

    def symbol_info(self, symbol: str) -> Mapping[str, Any] | None:
        return {"point": 0.01}

    def symbol_info_tick(self, symbol: str) -> Mapping[str, Any] | None:
        return {"time": int(self.now.timestamp()) + 1}

    def copy_rates_from_pos(
        self,
        symbol: str,
        timeframe: str,
        start_pos: int,
        count: int,
    ) -> Sequence[Mapping[str, Any]] | None:
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise OSError("bridge reset")
        # Return one closed bar and one still-open bar (in UTC+2 server wall time)
        t_closed_utc = datetime(2026, 6, 16, 11, 0, tzinfo=UTC)
        t_open_utc = datetime(2026, 6, 16, 12, 0, tzinfo=UTC)
        return [
            {
                "time": int((t_closed_utc + timedelta(hours=2)).timestamp()),
                "open": 70.0,
                "high": 72.0,
                "low": 69.5,
                "close": 71.5,
                "tick_volume": 120,
                "spread": 15,
            },
            {
                "time": int((t_open_utc + timedelta(hours=2)).timestamp()),
                "open": 71.5,
                "high": 73.0,
                "low": 71.0,
                "close": 72.5,
                "tick_volume": 40,
                "spread": 15,
            },
        ]

    def close(self) -> None:
        self.closed = True


@pytest.mark.unit
def test_mt5_market_data_feed_reconnect_offset_and_spread() -> None:
    now = datetime(2026, 6, 16, 12, 30, tzinfo=UTC)
    assert server_wall_to_utc(
        datetime(2026, 6, 16, 14, 0, tzinfo=UTC), 2.0
    ) == datetime(2026, 6, 16, 12, 0, tzinfo=UTC)

    clients: list[_FakeMT5Client] = []

    def _factory() -> _FakeMT5Client:
        c = _FakeMT5Client(fail_first=(len(clients) == 0), now=now)
        clients.append(c)
        return c

    feed = MT5MarketDataFeed(
        _factory,
        server_utc_offset_hours=2.0,
        max_retries=2,
        backoff_base_s=0.0,
        clock=lambda: now,
        sleep_fn=lambda _s: None,
        metrics=MetricsRegistry(),
    )
    bars = feed.fetch_bars("WTI", Timeframe.H1, limit=5)
    assert len(bars) == 1
    assert bars[0].symbol == "WTI"
    assert bars[0].timestamp == datetime(2026, 6, 16, 11, 0, tzinfo=UTC)
    assert bars[0].spread == pytest.approx(0.15)
    # First client failed and was closed; second succeeded.
    assert len(clients) == 2
    assert clients[0].closed is True
    feed.close()
    assert clients[1].closed is True


@pytest.mark.unit
def test_mt5_feed_clock_skew_and_failure_after_retries() -> None:
    now = datetime(2026, 6, 16, 12, 30, tzinfo=UTC)
    feed = MT5MarketDataFeed(
        lambda: _FakeMT5Client(now=now),
        server_utc_offset_hours=0.0,
        clock=lambda: now,
        sleep_fn=lambda _s: None,
    )
    assert feed.measure_clock_skew_ms() == 1000.0
    assert feed.last_clock_skew_ms == 1000.0

    # Stale tick falls back to 0.0 skew.
    old_now = datetime(2026, 6, 16, 10, 0, tzinfo=UTC)
    stale_feed = MT5MarketDataFeed(
        lambda: _FakeMT5Client(now=old_now),
        clock=lambda: now,
        sleep_fn=lambda _s: None,
    )
    assert stale_feed.measure_clock_skew_ms() == 0.0

    # Exhausted retries raise DataQualityError.
    def _boom() -> _FakeMT5Client:
        raise OSError("bridge offline")

    broken = MT5MarketDataFeed(
        _boom, max_retries=2, backoff_base_s=0.0, sleep_fn=lambda _s: None
    )
    with pytest.raises(DataQualityError, match="MT5 read-only bridge request failed"):
        broken.fetch_bars("EURUSD", Timeframe.H1, 5)
    with pytest.raises(DataQualityError, match="positive"):
        broken.fetch_bars("EURUSD", Timeframe.H1, 0)


@pytest.mark.failure
def test_binance_malformed_payloads_and_non_https() -> None:
    from apex.data.binance import _default_http_get_json

    with pytest.raises(DataQualityError, match="non-HTTPS"):
        _default_http_get_json("http://insecure.example/api", 1.0)

    with pytest.raises(DataQualityError, match="At least one"):
        BinancePublicFeed(endpoints=())

    bad_time = BinancePublicFeed(
        endpoints=("https://ep.test",),
        http_get=lambda _u, _t: {"unexpected": 1},
    )
    with pytest.raises(DataQualityError, match="Unexpected Binance /api/v3/time"):
        bad_time.measure_clock_skew_ms()

    bad_klines = BinancePublicFeed(
        endpoints=("https://ep.test",),
        http_get=lambda _u, _t: [["too-short"]],
    )
    with pytest.raises(DataQualityError, match="Malformed Binance kline"):
        bad_klines.fetch_bars("BTCUSD", Timeframe.H1, 2)
