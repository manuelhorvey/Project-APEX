"""Offline tests for WP-03 live safety controls (breakers, DQ gate, holiday, kill switch)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from apexlive.feed import DataFeedAdapter, FeedBar
from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.registry import (
    APPROVED_ROLLING_DD_WINDOWS,
    build_config_backtest_config,
    build_shadow_candidates_registry,
    default_registry,
)
from apexlive.runner import ShadowService

REPO_ROOT = Path(__file__).resolve().parents[3]
PROFILE_PATH = REPO_ROOT / "research" / "brokers" / "profiles" / "exness-standard-cent.json"
FORECAST_PATH = REPO_ROOT / "research" / "live" / "forecasts" / "T09_btc_cent_forecast.json"


class _StubFeed(DataFeedAdapter):
    def __init__(self, bars: list[FeedBar], skew_ms: float = 0.0) -> None:
        self._bars = bars
        self._skew_ms = skew_ms

    @property
    def source_name(self) -> str:
        return "stub_feed"

    def fetch_server_time_ms(self) -> int:
        return int(datetime.now(UTC).timestamp() * 1000)

    def measure_clock_skew_ms(self) -> float:
        return self._skew_ms

    def fetch_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int = 500,
    ) -> list[FeedBar]:
        return list(self._bars[-limit:])

    def poll_new_closed_bars(
        self,
        symbol: str,
        timeframe: str,
        *,
        last_open_time: datetime | None,
        warmup_bars: int = 500,
    ) -> list[FeedBar]:
        if last_open_time is None:
            return list(self._bars[-warmup_bars:])
        return [b for b in self._bars if b.open_time > last_open_time]


def _make_bars(count: int = 10, start: datetime | None = None) -> list[FeedBar]:
    t0 = start or datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    out: list[FeedBar] = []
    for i in range(count):
        op = t0 + timedelta(days=i)
        cl = op + timedelta(days=1) - timedelta(milliseconds=1)
        out.append(
            FeedBar(
                symbol="BTCUSD",
                timeframe="D1",
                open_time=op,
                close_time=cl,
                open=100.0 + i,
                high=102.0 + i,
                low=99.0 + i,
                close=101.0 + i,
                volume=10.0,
                spread=None,
                source="stub_feed",
            )
        )
    return out


def test_all_registered_shadow_books_enforce_both_approved_breakers() -> None:
    for reg in (default_registry(), build_shadow_candidates_registry()):
        for spec in reg.list_specs():
            assert spec.rolling_dd_windows == APPROVED_ROLLING_DD_WINDOWS, spec.config_id
            bt_cfg = build_config_backtest_config(spec)
            assert bt_cfg.risk.rolling_dd_breaker_enabled is True, spec.config_id
            windows = [(w.days, w.limit_pct) for w in bt_cfg.risk.rolling_dd_windows]
            assert windows == [(5, 0.04), (20, 0.06)], spec.config_id
            # Owner hard limits also preserved
            assert bt_cfg.risk.risk_per_trade_pct == 0.01
            assert bt_cfg.risk.max_aggregate_open_risk_pct == 0.02
            assert bt_cfg.risk.max_concurrent_positions == 4
            assert bt_cfg.risk.daily_dd_halt_pct == 0.025


def test_existing_ledger_records_config_change_event_idempotently(tmp_path: Path) -> None:
    ledger_dir = tmp_path / "ledgers"
    ledger_dir.mkdir(parents=True)
    ledger_path = ledger_dir / "T09_BTC_D1_CENT.jsonl"

    # Simulate an existing ledger created before breakers were enabled on standalone books.
    existing = HashChainLedger(ledger_path)
    existing.write_header(
        config_id="T09_BTC_D1_CENT",
        strategy_name="T09_BTC_DONCHIAN_ENSEMBLE",
        profile_id="exness-standard-cent",
        symbol="BTCUSD",
        timeframe="D1",
        params={"channels": [10, 20, 40, 80]},
        initial_equity_usd=500.0,
        forecast_commit_sha="test-sha",
        extra={"feed_source": "stub_feed"},
    )
    existing.append_decision(
        {
            "config_id": "T09_BTC_D1_CENT",
            "bar_open_time_utc": "2026-01-01T00:00:00+00:00",
            "bar_close_time_utc": "2026-01-01T23:59:59.999000+00:00",
            "equity_usd": 500.0,
        }
    )

    feed = _StubFeed(_make_bars(5))
    ShadowService(
        output_dir=tmp_path,
        profile_path=PROFILE_PATH,
        forecast_path=FORECAST_PATH,
        forecast_commit_sha="test-sha",
        feed=feed,
        config_ids=["T09_BTC_D1_CENT"],
        code_commit_sha="abc1234",
    )

    ver = verify_ledger(ledger_path)
    assert ver.valid is True
    assert ver.record_count == 3  # header + decision + config_change
    assert ver.decision_count == 1
    recs = HashChainLedger(ledger_path).read_records()
    assert recs[2]["record_type"] == "config_change"
    assert recs[2]["changes"]["rolling_dd_breaker"] == {
        "previous": "off",
        "new": [[5, 0.04], [20, 0.06]],
    }
    assert "calibrated without rolling drawdown breakers" in recs[2]["note"]

    # Restarting again must NOT duplicate the config_change record.
    ShadowService(
        output_dir=tmp_path,
        profile_path=PROFILE_PATH,
        forecast_path=FORECAST_PATH,
        forecast_commit_sha="test-sha",
        feed=feed,
        config_ids=["T09_BTC_D1_CENT"],
        code_commit_sha="abc1234",
    )
    ver2 = verify_ledger(ledger_path)
    assert ver2.valid is True
    assert ver2.record_count == 3
