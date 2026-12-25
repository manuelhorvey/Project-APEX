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


def test_dq_gate_blocks_open_market_gap_skew_stale_bad_ohlc_and_unhealthy_feed() -> None:
    from apexlive.feed import evaluate_bar_data_quality, validate_bars

    now = datetime(2026, 3, 10, 12, 0, tzinfo=UTC)
    good_bar = FeedBar(
        symbol="BTCUSD",
        timeframe="H1",
        open_time=datetime(2026, 3, 10, 11, 0, tzinfo=UTC),
        close_time=datetime(2026, 3, 10, 11, 59, 59, tzinfo=UTC),
        open=100.0,
        high=105.0,
        low=99.0,
        close=102.0,
        volume=5.0,
    )
    # Healthy bar passes
    g_ok = evaluate_bar_data_quality(
        bar=good_bar,
        dq=None,
        prev_open_time=datetime(2026, 3, 10, 10, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        clock_skew_ms=250.0,
        now_utc=now,
        feed_healthy=True,
    )
    assert g_ok.allowed is True
    assert g_ok.reason_codes == ()

    # Open-market gap (2h gap on 24/7 BTC H1)
    g_gap = evaluate_bar_data_quality(
        bar=good_bar,
        dq=None,
        prev_open_time=datetime(2026, 3, 10, 8, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        clock_skew_ms=0.0,
        now_utc=now,
    )
    assert g_gap.allowed is False
    assert "DQ_GAP_OPEN_MARKET" in g_gap.reason_codes

    # Normal FX weekend gap (Fri 20:00 UTC -> Sun 21:00 UTC) is NOT flagged
    fx_sun = FeedBar(
        symbol="NZDJPY",
        timeframe="H4",
        open_time=datetime(2026, 3, 8, 21, 0, tzinfo=UTC),
        close_time=datetime(2026, 3, 9, 1, 0, tzinfo=UTC),
        open=90.0,
        high=91.0,
        low=89.5,
        close=90.5,
        volume=10.0,
    )
    g_wk = evaluate_bar_data_quality(
        bar=fx_sun,
        dq=None,
        prev_open_time=datetime(2026, 3, 6, 20, 0, tzinfo=UTC),
        timeframe="H4",
        symbol="NZDJPY",
        now_utc=datetime(2026, 3, 9, 1, 5, tzinfo=UTC),
    )
    assert g_wk.allowed is True

    # Clock skew beyond threshold
    g_skew = evaluate_bar_data_quality(
        bar=good_bar,
        dq=None,
        prev_open_time=datetime(2026, 3, 10, 10, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        clock_skew_ms=25_000.0,
        now_utc=now,
    )
    assert g_skew.allowed is False
    assert "DQ_CLOCK_SKEW" in g_skew.reason_codes

    # Stale feed
    g_stale = evaluate_bar_data_quality(
        bar=good_bar,
        dq=None,
        prev_open_time=datetime(2026, 3, 10, 10, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        now_utc=datetime(2026, 3, 10, 16, 0, tzinfo=UTC),
    )
    assert g_stale.allowed is False
    assert "DQ_STALE_FEED" in g_stale.reason_codes

    # Bad OHLC
    bad_bar = FeedBar(
        symbol="BTCUSD",
        timeframe="H1",
        open_time=datetime(2026, 3, 10, 11, 0, tzinfo=UTC),
        close_time=datetime(2026, 3, 10, 11, 59, 59, tzinfo=UTC),
        open=100.0,
        high=90.0,  # high < open
        low=99.0,
        close=102.0,
        volume=5.0,
    )
    _, dq_bad = validate_bars([bad_bar], "H1")
    g_bad = evaluate_bar_data_quality(
        bar=bad_bar,
        dq=dq_bad,
        prev_open_time=datetime(2026, 3, 10, 10, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        now_utc=now,
    )
    assert g_bad.allowed is False
    assert "DQ_BAD_OHLC" in g_bad.reason_codes

    # Feed health fail
    g_unhealthy = evaluate_bar_data_quality(
        bar=good_bar,
        dq=None,
        prev_open_time=datetime(2026, 3, 10, 10, 0, tzinfo=UTC),
        timeframe="H1",
        symbol="BTCUSD",
        now_utc=now,
        feed_healthy=False,
        feed_health_detail="bridge timeout",
    )
    assert g_unhealthy.allowed is False
    assert "DQ_FEED_UNHEALTHY" in g_unhealthy.reason_codes


def test_runner_logs_no_trade_on_dq_failure_and_unhealthy_feed(tmp_path: Path) -> None:
    class _UnhealthyFeed(_StubFeed):
        def __init__(self, bars: list[FeedBar]) -> None:
            super().__init__(bars, skew_ms=0.0)
            self.healthy = True

        def check_health(self) -> tuple[bool, str]:
            return (True, "ok") if self.healthy else (False, "simulated outage")

    bars = _make_bars(5, start=datetime(2026, 1, 1, 0, 0, tzinfo=UTC))
    feed = _UnhealthyFeed(bars)
    svc = ShadowService(
        output_dir=tmp_path,
        profile_path=PROFILE_PATH,
        forecast_path=FORECAST_PATH,
        forecast_commit_sha="test-sha",
        feed=feed,
        config_ids=["T09_BTC_D1_CENT"],
    )
    # Bootstrap first
    svc.run_once()

    # Now append a bar with huge clock skew -> decision must be NO_TRADE with DQ_CLOCK_SKEW
    feed._skew_ms = 30_000.0
    extra_bar = _make_bars(1, start=datetime(2026, 1, 6, 0, 0, tzinfo=UTC))[0]
    feed._bars.append(extra_bar)
    svc.run_once()

    # Now mark feed unhealthy -> logs dq_block event
    feed.healthy = False
    svc.run_once()

    ledger_path = tmp_path / "ledgers" / "T09_BTC_D1_CENT.jsonl"
    ver = verify_ledger(ledger_path)
    assert ver.valid is True
    recs = HashChainLedger(ledger_path).read_records()
    decisions = [r for r in recs if r.get("record_type") == "decision"]
    assert decisions[-1]["decision_action"] == "NO_TRADE"
    assert decisions[-1]["dq_blocked"] is True
    assert "DQ_CLOCK_SKEW" in decisions[-1]["blocked_reason_codes"]
    assert decisions[-1]["opened_positions"] == []

    dq_blocks = [r for r in recs if r.get("record_type") == "dq_block"]
    assert len(dq_blocks) == 1
    assert dq_blocks[0]["decision_action"] == "NO_TRADE"
    assert "DQ_FEED_UNHEALTHY" in dq_blocks[0]["blocked_reason_codes"]


def test_holiday_rule_does_not_mask_outage_or_crypto_or_old_bars() -> None:
    from apexlive.monitor import _fx_market_closed

    dec25 = datetime(2026, 12, 25, 16, 0, tzinfo=UTC)
    dec24_close = datetime(2026, 12, 24, 20, 0, tzinfo=UTC)
    dec18_close = datetime(2026, 12, 18, 20, 0, tzinfo=UTC)

    # Genuine FX holiday closure when feed liveness probe is OK
    assert _fx_market_closed(dec24_close, dec25, symbol="XAUUSD", feed_alive=True) is True

    # Genuine feed outage on Dec 25 MUST NOT be masked as MARKET_CLOSED
    assert _fx_market_closed(dec24_close, dec25, symbol="XAUUSD", feed_alive=False) is False

    # Stale bar from a week earlier on Dec 25 MUST NOT be masked as MARKET_CLOSED
    assert _fx_market_closed(dec18_close, dec25, symbol="XAUUSD", feed_alive=True) is False

    # 24/7 crypto is NEVER market closed, even on Dec 25 / Jan 1
    assert _fx_market_closed(dec24_close, dec25, symbol="BTCUSD", feed_alive=True) is False


def test_mt5_health_check_detects_hung_or_disconnected_bridge() -> None:
    from apexlive.mt5_client import check_bridge_health

    class _OkClient:
        def terminal_info(self) -> dict[str, object]:
            return {"connected": True}

        def symbol_info_tick(self, sym: str) -> dict[str, object]:
            return {"time": 1700000000, "bid": 100.0}

        def close(self) -> None:
            pass

    class _HungClient:
        def terminal_info(self) -> dict[str, object]:
            raise TimeoutError("sync_request_timeout")

        def close(self) -> None:
            pass

    class _DisconnectedClient:
        def terminal_info(self) -> dict[str, object]:
            return {"connected": False}

        def close(self) -> None:
            pass

    ok, msg = check_bridge_health(connector=lambda **_: _OkClient())
    assert ok is True and msg == "ok"

    ok_h, msg_h = check_bridge_health(connector=lambda **_: _HungClient())
    assert ok_h is False and "sync_request_timeout" in msg_h

    ok_d, msg_d = check_bridge_health(connector=lambda **_: _DisconnectedClient())
    assert ok_d is False and "connected=False" in msg_d


def test_kill_switch_halts_entries_flattens_paper_positions_and_logs_to_ledger(
    tmp_path: Path,
) -> None:
    from apexlive.controls import activate_kill_switch, clear_kill_switch, read_kill_switch

    bars = _make_bars(5, start=datetime(2026, 1, 1, 0, 0, tzinfo=UTC))
    feed = _StubFeed(bars)
    svc = ShadowService(
        output_dir=tmp_path,
        profile_path=PROFILE_PATH,
        forecast_path=FORECAST_PATH,
        forecast_commit_sha="test-sha",
        feed=feed,
        config_ids=["T09_BTC_D1_CENT"],
    )
    svc.run_once()

    ks, ledgers = activate_kill_switch(tmp_path, reason="emergency drill", flatten=True)
    assert ks.active is True
    assert ks.flatten_paper_positions is True
    assert "T09_BTC_D1_CENT" in ledgers
    assert read_kill_switch(tmp_path).active is True

    feed._bars.append(_make_bars(1, start=datetime(2026, 1, 6, 0, 0, tzinfo=UTC))[0])
    svc.run_once()

    ledger_path = tmp_path / "ledgers" / "T09_BTC_D1_CENT.jsonl"
    ver = verify_ledger(ledger_path)
    assert ver.valid is True
    recs = HashChainLedger(ledger_path).read_records()
    ks_events = [r for r in recs if r.get("record_type") == "kill_switch"]
    assert len(ks_events) == 1 and ks_events[0]["action"] == "ACTIVATE"
    decisions = [r for r in recs if r.get("record_type") == "decision"]
    assert decisions[-1]["decision_action"] == "NO_TRADE"
    assert "KILL_SWITCH_ACTIVE" in decisions[-1]["blocked_reason_codes"]

    ks2, _ = clear_kill_switch(tmp_path, reason="drill complete")
    assert ks2.active is False
    assert verify_ledger(ledger_path).valid is True


def test_per_book_suspension_and_manual_resume(tmp_path: Path) -> None:
    from apexlive.controls import is_book_suspended, resume_book, suspend_book

    bars = _make_bars(5, start=datetime(2026, 1, 1, 0, 0, tzinfo=UTC))
    feed = _StubFeed(bars)
    svc = ShadowService(
        output_dir=tmp_path,
        profile_path=PROFILE_PATH,
        forecast_path=FORECAST_PATH,
        forecast_commit_sha="test-sha",
        feed=feed,
        config_ids=["T09_BTC_D1_CENT"],
    )
    svc.run_once()

    susp, changed = suspend_book(
        tmp_path,
        "T09_BTC_D1_CENT",
        state="DISABLE",
        reason="DRAWDOWN_BREACH",
        alarms=["DRAWDOWN_BREACH"],
        source="monitor",
    )
    assert changed is True
    assert susp.state == "DISABLE"
    assert is_book_suspended(tmp_path, "T09_BTC_D1_CENT") is not None

    _, changed_again = suspend_book(
        tmp_path,
        "T09_BTC_D1_CENT",
        state="DISABLE",
        reason="DRAWDOWN_BREACH",
        alarms=["DRAWDOWN_BREACH"],
        source="monitor",
    )
    assert changed_again is False

    feed._bars.append(_make_bars(1, start=datetime(2026, 1, 6, 0, 0, tzinfo=UTC))[0])
    svc.run_once()

    ledger_path = tmp_path / "ledgers" / "T09_BTC_D1_CENT.jsonl"
    recs = HashChainLedger(ledger_path).read_records()
    decisions = [r for r in recs if r.get("record_type") == "decision"]
    assert decisions[-1]["decision_action"] == "NO_TRADE"
    assert "BOOK_DISABLE" in decisions[-1]["blocked_reason_codes"]

    assert resume_book(tmp_path, "T09_BTC_D1_CENT", reason="owner reviewed") is True
    assert is_book_suspended(tmp_path, "T09_BTC_D1_CENT") is None
    assert verify_ledger(ledger_path).valid is True


def test_anchor_manifest_verifies_growth_and_detects_truncation_and_rewrite(
    tmp_path: Path,
) -> None:
    from apexlive.anchor import build_heads_manifest, verify_against_manifest

    ledgers_dir = tmp_path / "ledgers"
    ledgers_dir.mkdir(parents=True)
    lp = ledgers_dir / "T09_BTC_D1_CENT.jsonl"
    led = HashChainLedger(lp)
    led.write_header(
        config_id="T09_BTC_D1_CENT",
        strategy_name="T09_BTC_DONCHIAN_ENSEMBLE",
        profile_id="exness-standard-cent",
        symbol="BTCUSD",
        timeframe="D1",
        params={},
        initial_equity_usd=500.0,
        forecast_commit_sha="test-sha",
    )
    led.append_decision({"bar_open_time_utc": "2026-01-01T00:00:00+00:00", "equity_usd": 500.0})
    manifest = build_heads_manifest(tmp_path)
    assert manifest["ledger_count"] == 1
    assert manifest["ledgers"]["T09_BTC_D1_CENT"]["record_count"] == 2

    # Appending more decisions still verifies cleanly against the earlier anchor
    led.append_decision({"bar_open_time_utc": "2026-01-02T00:00:00+00:00", "equity_usd": 505.0})
    ok, errs = verify_against_manifest(tmp_path, manifest)
    assert ok is True and errs == []

    # Truncating the ledger below the anchored record_count is detected
    lines = lp.read_text(encoding="utf-8").splitlines()
    lp.write_text(lines[0] + "\n", encoding="utf-8")
    ok_t, errs_t = verify_against_manifest(tmp_path, manifest)
    assert ok_t is False
    assert any("TRUNCATION_DETECTED" in e for e in errs_t)

    # Rewriting history with a brand-new valid chain of the same length is detected
    lp.unlink()
    forged = HashChainLedger(lp)
    forged.write_header(
        config_id="T09_BTC_D1_CENT",
        strategy_name="T09_BTC_DONCHIAN_ENSEMBLE",
        profile_id="exness-standard-cent",
        symbol="BTCUSD",
        timeframe="D1",
        params={"forged": True},
        initial_equity_usd=500.0,
        forecast_commit_sha="test-sha",
    )
    forged.append_decision({"bar_open_time_utc": "2026-01-01T00:00:00+00:00", "equity_usd": 999.0})
    ok_r, errs_r = verify_against_manifest(tmp_path, manifest)
    assert ok_r is False
    assert any("REWRITE_DETECTED" in e for e in errs_r)
