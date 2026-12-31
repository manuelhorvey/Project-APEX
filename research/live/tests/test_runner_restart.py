"""Restart replay must reproduce the paper book recorded in its ledger."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from apexbt.strategy import BarHistoryView, Strategy
from apexbt.types import Signal

from apexlive import runner
from apexlive.feed import DataFeedAdapter, DataQualityGateResult, FeedBar
from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.registry import StrategyRegistry, build_shadow_candidates_registry

REPO_ROOT = Path(__file__).resolve().parents[3]
PROFILE_PATH = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
FORECAST_PATH = REPO_ROOT / "research" / "live" / "forecasts" / "T09_btc_cent_forecast.json"
CID = "RESTART_TEST"
T0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)


def bar_time(i: int) -> datetime:
    return T0 + timedelta(hours=i)


def make_bars(count: int = 100) -> list[FeedBar]:
    bars: list[FeedBar] = []
    for i in range(count):
        price = 50000.0 if i < 33 else 48000.0
        bars.append(
            FeedBar(
                symbol="BTCUSD",
                timeframe="H1",
                open_time=bar_time(i),
                close_time=bar_time(i + 1) - timedelta(milliseconds=1),
                open=price,
                high=price + 100.0,
                low=price - 100.0,
                close=price,
                volume=10.0,
            )
        )
    return bars


class ScriptedStrategy(Strategy):
    def __init__(self, required_history: int = 1) -> None:
        self.required_history = required_history

    def generate_signals(self, ts: datetime, history: dict[str, BarHistoryView]) -> list[Signal]:
        i = int((ts - T0) / timedelta(hours=1))
        if i == 32:
            return [Signal(symbol="BTCUSD", direction=0)]
        if i in (30, 36) and len(history["BTCUSD"]) >= self.required_history + (i - 30):
            return [Signal(symbol="BTCUSD", direction=1, stop_distance=1000.0)]
        return []


class Feed(DataFeedAdapter):
    def __init__(self, *, ranges: bool = True) -> None:
        self.bars = make_bars()
        self.end = 29
        self.ranges = ranges

    @property
    def source_name(self) -> str:
        return "stub_feed"

    def fetch_server_time_ms(self) -> int:
        return int(self.bars[self.end].close_time.timestamp() * 1000) + 1

    def measure_clock_skew_ms(self) -> float:
        return 0.0

    def fetch_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 500,
    ) -> list[FeedBar]:
        available = self.bars[: self.end + 1]
        if start_time is not None and self.ranges:
            return [b for b in available if b.open_time >= start_time]
        return available[-limit:]

    def poll_new_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        last_open_time: datetime | None,
        warmup_bars: int = 500,
    ) -> list[FeedBar]:
        available = self.bars[: self.end + 1]
        if last_open_time is None:
            return available[-warmup_bars:]
        return [b for b in available if b.open_time > last_open_time]


class Harness:
    def __init__(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        required_history: int = 1,
        ranges: bool = True,
    ) -> None:
        self.path = tmp_path
        self.feed = Feed(ranges=ranges)
        self.blocks: dict[datetime, tuple[str, ...]] = {}
        base = build_shadow_candidates_registry().get("T09_BTC_H1_CENT")
        self.registry = StrategyRegistry()
        self.registry.register(
            replace(
                base,
                config_id=CID,
                warmup_bars=20,
                builder=lambda: ScriptedStrategy(required_history),
            )
        )

        def gate(**kwargs: Any) -> DataQualityGateResult:
            bar = kwargs["bar"]
            reasons = self.blocks.get(bar.open_time, ()) if bar is not None else ()
            return DataQualityGateResult(allowed=not reasons, reason_codes=reasons, details={})

        monkeypatch.setattr(runner, "evaluate_bar_data_quality", gate)
        self.ledger_path = tmp_path / "ledgers" / f"{CID}.jsonl"
        self.service = self.new_service()
        self.step()

    def new_service(self) -> runner.ShadowService:
        return runner.ShadowService(
            output_dir=self.path,
            profile_path=PROFILE_PATH,
            forecast_path=FORECAST_PATH,
            forecast_commit_sha="test-sha",
            feed=self.feed,
            config_ids=[CID],
            registry=self.registry,
        )

    def step(self) -> None:
        rt = self.service.runtimes[CID]
        self.service._poll_runtime(rt)

    def advance(self, end: int) -> None:
        while self.feed.end < end:
            self.feed.end += 1
            self.step()

    def restart(self) -> None:
        self.service = self.new_service()
        self.step()

    @property
    def state(self) -> tuple[float, list[tuple[int, float, float, datetime]], int]:
        loop = self.service.runtimes[CID].loop
        return (
            round(loop.balance_usd, 6),
            [(p.position_id, p.lots, p.entry_price, p.entry_ts) for p in loop.open_positions],
            len(loop.trades),
        )

    def decisions(self) -> list[dict[str, Any]]:
        return [
            r
            for r in HashChainLedger(self.ledger_path).read_records()
            if r["record_type"] == "decision"
        ]


@pytest.mark.parametrize("blocked", ["DQ_STALE_FEED", "KILL_SWITCH", "BOOK_SUSPEND"])
def test_restart_preserves_recorded_entry_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked: str
) -> None:
    h = Harness(tmp_path, monkeypatch)
    h.blocks[bar_time(30)] = (blocked,)
    h.blocks[bar_time(31)] = (blocked,)
    h.advance(35)
    assert h.state == (500.0, [], 0)
    before = h.ledger_path.read_bytes()

    for _ in range(2):
        h.restart()
        assert h.state == (500.0, [], 0)
        assert h.ledger_path.read_bytes() == before

    # Later allowed signals still trade, and the new decision is appended once.
    h.feed.end = 37
    h.restart()
    assert len(h.state[1]) == 1
    assert h.state[0] == 500.0
    assert h.ledger_path.read_bytes().startswith(before)
    assert [d["bar_open_time_utc"] for d in h.decisions()] == [
        bar_time(i).isoformat() for i in range(29, 38)
    ]
    assert verify_ledger(h.ledger_path).valid


@pytest.mark.parametrize("blocked_index", [30, 31])
def test_restart_preserves_block_on_signal_or_execution_bar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blocked_index: int
) -> None:
    h = Harness(tmp_path, monkeypatch)
    h.blocks[bar_time(blocked_index)] = ("DQ_STALE_FEED",)
    h.advance(34)
    h.restart()
    assert h.state == (500.0, [], 0)


def test_restart_restores_full_warmup_and_recorded_trades(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Bar 30 has 31 bars of history in the initial window.
    h = Harness(tmp_path, monkeypatch, required_history=31)
    h.advance(80)
    before_state = h.state
    assert before_state[0] < 500.0
    assert before_state[2] == 1
    assert len(before_state[1]) == 1
    before = h.ledger_path.read_bytes()

    # Another book using the same symbol stored additional earlier warmup bars.
    earlier = replace(
        h.feed.bars[0],
        open_time=T0 - timedelta(hours=1),
        close_time=T0 - timedelta(milliseconds=1),
    )
    h.service.store.upsert_bars([earlier], export_parquet=False)

    h.restart()
    assert h.state == before_state
    loop = h.service.runtimes[CID].loop
    assert loop._buffers["BTCUSD"]._len == 81
    assert h.ledger_path.read_bytes() == before

    h.advance(81)
    last = h.decisions()[-1]
    assert last["balance_usd"] == before_state[0]
    assert last["opened_positions"] == []
    assert verify_ledger(h.ledger_path).valid


def delete_stored_before(h: Harness, index: int, *, exact: bool = False) -> None:
    with sqlite3.connect(h.path / "bars" / "bars.sqlite") as conn:
        op = "=" if exact else "<"
        conn.execute(
            f"DELETE FROM bars WHERE open_time_ms {op} ?",
            (int(bar_time(index).timestamp() * 1000),),
        )


@pytest.mark.parametrize("exact", [False, True])
def test_restart_fetches_missing_recorded_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exact: bool
) -> None:
    h = Harness(tmp_path, monkeypatch, required_history=31)
    h.advance(80)
    before_state = h.state
    delete_stored_before(h, 31, exact=exact)
    h.restart()
    assert h.state == before_state


def test_restart_refuses_to_rebuild_from_incomplete_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Harness(tmp_path, monkeypatch, ranges=False)
    h.advance(80)
    delete_stored_before(h, 34)
    h.feed.end = 81
    before = h.ledger_path.read_bytes()
    h.service = h.new_service()
    with pytest.raises(RuntimeError, match=r"recorded bar\(s\) missing"):
        h.step()
    assert not h.service.runtimes[CID].initialized
    assert h.ledger_path.read_bytes() == before


def test_restart_catches_up_after_downtime_longer_than_feed_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = Harness(tmp_path, monkeypatch)
    h.advance(34)
    h.feed.end = 90
    h.restart()
    assert [d["bar_open_time_utc"] for d in h.decisions()] == [
        bar_time(i).isoformat() for i in range(29, 91)
    ]
    assert h.state[2] == 1
    assert len(h.state[1]) == 1
    assert verify_ledger(h.ledger_path).valid
