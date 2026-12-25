"""Tests for drift monitoring, supervision and operational controls."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from apex.monitoring.controls import ControlStateError, FileRiskControl
from apex.monitoring.drift import (
    DriftAction,
    ForecastBandDriftMonitor,
    ObservedPerformance,
    apply_drift_actions,
    fx_market_closed,
    load_forecast_bands,
    observed_from_ledger,
    select_horizon,
)
from apex.monitoring.interfaces import ForecastBand, HealthCheckResult
from apex.monitoring.ledger import HashChainedLedgerStore, verify_ledger_file
from apex.monitoring.supervisor import (
    FeedLivenessCheck,
    HeartbeatCheck,
    ShadowServiceSupervisor,
    bridge_probe_check,
)

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures" / "ops_shadow_ledgers"
FORECASTS = REPO / "research" / "live" / "forecasts"
LIVE_SRC = REPO / "research" / "live" / "src"


def _live_reports(shadow: Path, tmp: Path, now: datetime) -> dict[str, dict[str, Any]]:
    """Run apexlive.monitor_candidates in the research/live environment.

    ``now`` is required so apexlive evaluates at the same frozen timestamp as
    the APEX side. Omitting it would fall back to wall-clock time inside
    ``evaluate_all`` and make feed-staleness alarms clock-dependent.
    """
    import subprocess

    py = REPO / "research" / "live" / ".venv" / "bin" / "python"
    if not py.exists():
        pytest.skip("research/live environment not synced")
    code = (
        "import json,sys;from datetime import datetime;"
        "from pathlib import Path;from apexlive.monitor_candidates import evaluate_all;"
        "now=datetime.fromisoformat(sys.argv[2]);"
        "print(json.dumps(evaluate_all(Path(sys.argv[1]), now_utc=now)))"
    )
    out = subprocess.run(  # noqa: S603
        [str(py), "-c", code, str(shadow), now.isoformat()],
        capture_output=True,
        text=True,
        check=True,
        cwd=REPO / "research" / "live",
        env={"PYTHONPATH": str(LIVE_SRC), "PATH": "/usr/bin:/bin"},
    )
    data = json.loads(out.stdout)
    return {c["config_id"]: c for c in data["configs"]}


def _bands() -> dict[str, dict[str, dict[str, dict[str, float]]]]:
    return load_forecast_bands(
        [
            FORECASTS / "T09_btc_cent_forecast.json",
            FORECASTS / "shadow_candidates_p1_p3_forecast.json",
        ]
    )


def _obs(sid: str = "T09_BTC_H4_CENT", **kw: object) -> ObservedPerformance:
    base: dict[str, object] = {
        "strategy_id": sid,
        "elapsed_days": 10.0,
        "return_pct": 0.0,
        "max_dd_pct": 0.0,
        "trade_count": 3,
        "win_rate_pct": 30.0,
        "decision_count": 5,
    }
    base.update(kw)
    return ObservedPerformance(**base)  # type: ignore[arg-type]


def _codes(rep: object) -> set[str]:
    return {a.code for a in rep.alarms}  # type: ignore[attr-defined]


@pytest.mark.unit
def test_horizon_selection_and_band_protocol() -> None:
    assert select_horizon(0) == "30d"
    assert select_horizon(44.9) == "30d"
    assert select_horizon(45) == "60d"
    assert select_horizon(74.9) == "60d"
    assert select_horizon(75) == "90d"
    mon = ForecastBandDriftMonitor(_bands())
    band = ForecastBand("s", 30, "return_pct", -1.0, 1.0)
    assert mon.evaluate(band, 0.0)
    assert not mon.evaluate(band, 1.5)
    assert "T09_BTC_H4_CENT" in _bands()


@pytest.mark.unit
def test_drawdown_breach_disables_even_early() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    p95 = mon.bands_for("T09_BTC_H4_CENT", "30d")["max_dd_pct"]["p95"]
    rep = mon.assess(_obs(max_dd_pct=p95 + 0.01))
    assert "DRAWDOWN_BREACH" in _codes(rep)
    assert rep.recommended_action is DriftAction.DISABLE
    assert mon.assess(_obs(max_dd_pct=p95)).recommended_action is DriftAction.NONE


@pytest.mark.unit
def test_return_degradation_flags_then_persistent_disables() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    b30 = mon.bands_for("T09_BTC_H4_CENT", "30d")["return_pct"]["p05"]
    early = mon.assess(_obs(elapsed_days=20, return_pct=b30 - 5))
    assert "RETURN_DEGRADATION" not in _codes(early)
    flag = mon.assess(_obs(elapsed_days=35, return_pct=b30 - 5))
    assert "RETURN_DEGRADATION" in _codes(flag)
    assert flag.recommended_action is DriftAction.FLAG
    b60 = mon.bands_for("T09_BTC_H4_CENT", "60d")["return_pct"]["p05"]
    late = mon.assess(_obs(elapsed_days=50, return_pct=b60 - 5))
    assert "RETURN_DEGRADATION_PERSISTENT" in _codes(late)
    assert late.recommended_action is DriftAction.DISABLE


@pytest.mark.unit
def test_trade_frequency_and_win_rate_rules() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    rep = mon.assess(_obs(elapsed_days=35, trade_count=500))
    assert "TRADE_FREQ_ANOMALY" in _codes(rep)
    assert rep.recommended_action is DriftAction.FLAG
    mism = mon.assess(
        _obs(elapsed_days=35, trade_count=500, implementation_mismatch=True)
    )
    assert mism.recommended_action is DriftAction.DISABLE
    wr = mon.assess(_obs(elapsed_days=80, trade_count=12, win_rate_pct=100.0))
    assert "WIN_RATE_ANOMALY" in _codes(wr)
    few = mon.assess(_obs(elapsed_days=35, trade_count=3, win_rate_pct=100.0))
    assert "WIN_RATE_ANOMALY" not in _codes(few)


@pytest.mark.unit
def test_feed_staleness_suspends_and_market_closed_does_not() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    rep = mon.assess(_obs(latest_bar_age_seconds=99999.0))
    assert "FEED_STALENESS" in _codes(rep)
    assert rep.recommended_action is DriftAction.SUSPEND
    closed = mon.assess(_obs(latest_bar_age_seconds=99999.0, market_closed=True))
    assert "MARKET_CLOSED" in _codes(closed)
    assert closed.recommended_action is DriftAction.NONE
    nod = mon.assess(_obs(decision_count=0))
    assert "NO_DECISIONS_YET" in _codes(nod)


@pytest.mark.failure
def test_invalid_ledger_disables() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    rep = mon.assess(_obs(ledger_valid=False, ledger_error="bad"))
    assert rep.recommended_action is DriftAction.DISABLE


@pytest.mark.unit
def test_risk_breakers_reported_only() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    rep = mon.assess(
        _obs(
            "PORTFOLIO_EQW_M6",
            rolling_5d_dd_pct=0.041,
            rolling_20d_dd_pct=0.061,
            daily_dd_pct=0.026,
        )
    )
    codes = [a.code for a in rep.alarms]
    assert codes.count("ROLLING_DD_BREAKER") == 2
    assert "OWNER_DAILY_LIMIT" in codes
    assert rep.recommended_action is DriftAction.FLAG


class _Sink:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def suspend_strategy(self, strategy_id: str, reason: str) -> None:
        self.calls.append((strategy_id, reason))


@pytest.mark.unit
def test_apply_drift_actions_uses_narrow_sink() -> None:
    mon = ForecastBandDriftMonitor(_bands())
    sink = _Sink()
    reports = [
        mon.assess(_obs(latest_bar_age_seconds=1e6)),
        mon.assess(_obs("T09_BTC_D1_CENT")),
        mon.assess(_obs("T09_BTC_H1_CENT", ledger_valid=False)),
    ]
    done = apply_drift_actions(reports, sink)
    assert done == ["T09_BTC_H4_CENT", "T09_BTC_H1_CENT"]
    assert len(sink.calls) == 2


def _write_decisions(
    path: Path, equities: list[float], start: datetime, step_h: int
) -> None:
    store = HashChainedLedgerStore(path)
    store.write_header({"config_id": path.stem, "symbol": "BTCUSD", "timeframe": "H4"})
    for i, eq in enumerate(equities):
        t0 = start + timedelta(hours=step_h * i)
        store.append_record(
            "decision",
            {
                "equity_usd": eq,
                "bar_open_time_utc": t0.isoformat(),
                "bar_close_time_utc": (t0 + timedelta(hours=step_h)).isoformat(),
                "closed_trades": [{"net_pnl_usd": 1.0 if i % 2 else -1.0}] if i else [],
            },
        )


@pytest.mark.integration
def test_observed_metrics_and_alarms_match_apexlive(tmp_path: Path) -> None:
    shadow = tmp_path / "shadow"
    shutil.copytree(FIXTURES, shadow / "ledgers")
    now = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    live_all = _live_reports(shadow, tmp_path, now=now)
    bands = _bands()
    mon = ForecastBandDriftMonitor(bands)
    fc_t09 = json.loads((FORECASTS / "T09_btc_cent_forecast.json").read_text())
    fc_c = json.loads((FORECASTS / "shadow_candidates_p1_p3_forecast.json").read_text())
    checked = 0
    for p in sorted((shadow / "ledgers").glob("*.jsonl")):
        cid = p.stem
        if cid not in bands:
            continue
        fc = fc_t09 if cid in fc_t09["configs"] else fc_c
        tf = str(fc["configs"][cid]["timeframe"])
        obs = observed_from_ledger(p, cid, timeframe=tf, now_utc=now)
        rep = mon.assess(obs)
        live = live_all[cid]
        assert obs.return_pct == pytest.approx(live["return_pct"], abs=1e-3)
        assert obs.max_dd_pct == pytest.approx(live["max_dd_pct"], abs=1e-3)
        assert obs.trade_count == live["trade_count"]
        assert rep.horizon == live["horizon_used"]
        live_codes = {a["code"] for a in live["alarms"]}
        assert live_codes <= _codes(rep) | {"MARKET_CLOSED"}, cid
        checked += 1
    assert checked >= 9

    # Synthetic 50-day ledger with a drawdown breach and degraded return.
    synth = tmp_path / "synth" / "ledgers" / "T09_BTC_H4_CENT.jsonl"
    start = datetime(2026, 1, 1, tzinfo=UTC)
    eqs = [500.0] + [500.0 - i * 1.0 for i in range(1, 301)]
    _write_decisions(synth, eqs, start, 4)
    end = start + timedelta(hours=4 * len(eqs))
    obs = observed_from_ledger(synth, "T09_BTC_H4_CENT", now_utc=end)
    rep = mon.assess(obs)
    live = _live_reports(synth.parent.parent, tmp_path, now=end)["T09_BTC_H4_CENT"]
    assert obs.elapsed_days == pytest.approx(live["elapsed_days"], abs=1e-3)
    assert obs.max_dd_pct == pytest.approx(live["max_dd_pct"], abs=1e-3)
    live_codes = {a["code"] for a in live["alarms"]}
    assert {"DRAWDOWN_BREACH", "RETURN_DEGRADATION"} <= live_codes
    assert live_codes <= _codes(rep)
    assert rep.recommended_action is DriftAction.DISABLE


@pytest.mark.unit
def test_observed_from_invalid_and_header_only(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{}\n")
    assert not observed_from_ledger(bad, "X").ledger_valid
    hdr = tmp_path / "h.jsonl"
    HashChainedLedgerStore(hdr).write_header({"config_id": "h"})
    assert observed_from_ledger(hdr, "X").decision_count == 0


@pytest.mark.unit
def test_fx_market_closed_rules() -> None:
    fri = datetime(2026, 12, 18, 21, 0, tzinfo=UTC)
    sat = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    assert fx_market_closed(fri, sat, symbol="EURUSD")
    assert not fx_market_closed(fri, sat, symbol="BTCUSD")
    assert not fx_market_closed(fri, sat, symbol="EURUSD", feed_alive=False)
    assert not fx_market_closed(
        fri, datetime(2026, 12, 22, 12, tzinfo=UTC), symbol="EURUSD"
    )
    xmas_eve = datetime(2026, 12, 24, 21, 0, tzinfo=UTC)
    assert fx_market_closed(
        xmas_eve, datetime(2026, 12, 25, 12, tzinfo=UTC), symbol="XAUUSD"
    )


def _hb(path: Path, ts: datetime, ok: bool = True) -> None:
    path.write_text(
        json.dumps(
            {
                "updated_at_utc": ts.isoformat(),
                "feed_health": {
                    "binance": {
                        "ok": ok,
                        "detail": "ok",
                        "checked_at_utc": ts.isoformat(),
                    },
                    "mt5": {
                        "ok": True,
                        "detail": "ok",
                        "checked_at_utc": ts.isoformat(),
                    },
                },
            }
        )
    )


@pytest.mark.unit
def test_health_checks(tmp_path: Path) -> None:
    now = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    hb = tmp_path / "heartbeat.json"
    _hb(hb, now - timedelta(seconds=30))
    assert HeartbeatCheck(hb)(now).status.value == "HEALTHY"
    assert FeedLivenessCheck(hb)(now).status.value == "HEALTHY"
    _hb(hb, now - timedelta(hours=2))
    assert HeartbeatCheck(hb)(now).status.value == "UNHEALTHY"
    assert FeedLivenessCheck(hb)(now).status.value == "UNHEALTHY"
    _hb(hb, now, ok=False)
    assert FeedLivenessCheck(hb)(now).status.value == "UNHEALTHY"
    _hb(hb, now + timedelta(minutes=5))
    assert HeartbeatCheck(hb)(now).status.value == "DEGRADED"
    hb.write_text("{bad")
    assert HeartbeatCheck(hb)(now).status.value == "UNHEALTHY"
    assert FeedLivenessCheck(hb)(now).status.value == "UNHEALTHY"
    hb.write_text("[]")
    assert HeartbeatCheck(hb)(now).status.value == "UNHEALTHY"
    hb.write_text("{}")
    assert HeartbeatCheck(hb)(now).status.value == "UNHEALTHY"
    assert HeartbeatCheck(tmp_path / "missing")(now).status.value == "UNHEALTHY"
    hb.write_text(json.dumps({"updated_at_utc": now.isoformat(), "feed_health": {}}))
    assert FeedLivenessCheck(hb)(now).status.value == "UNHEALTHY"
    hb.write_text(
        json.dumps(
            {
                "updated_at_utc": now.isoformat(),
                "feed_health": {"binance": {"ok": True}, "mt5": {"ok": True}},
            }
        )
    )
    assert FeedLivenessCheck(hb)(now).status.value == "UNHEALTHY"


@pytest.mark.failure
def test_supervisor_bridge_probe_and_recovery(tmp_path: Path) -> None:
    now = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
    hb = tmp_path / "heartbeat.json"
    _hb(hb, now)

    def hung() -> bool:
        return False

    def broken() -> bool:
        raise TimeoutError("probe timeout")

    def boom(now: datetime) -> HealthCheckResult:
        raise RuntimeError("check bug")

    restarted: list[str] = []

    def restart(c: str) -> bool:
        restarted.append(c)
        return True

    sup = ShadowServiceSupervisor(
        [
            HeartbeatCheck(hb),
            bridge_probe_check(hung),
            bridge_probe_check(broken),
            boom,
        ],
        restart=restart,
        clock=lambda: now,
    )
    results = sup.check_health()
    assert [r.status.value for r in results] == ["HEALTHY"] + ["UNHEALTHY"] * 3
    outcome = sup.recover_unhealthy()
    assert set(outcome) == {"mt5_bridge", "check_3"}
    assert all(outcome.values())
    ok_sup = ShadowServiceSupervisor(
        [bridge_probe_check(lambda: True)], clock=lambda: now
    )
    assert ok_sup.check_health()[0].status.value == "HEALTHY"
    assert ok_sup.recover_unhealthy() == {}

    def fail_restart(c: str) -> bool:
        raise OSError("cannot restart")

    s2 = ShadowServiceSupervisor(
        [bridge_probe_check(hung)], restart=fail_restart, clock=lambda: now
    )
    assert s2.recover_unhealthy() == {"mt5_bridge": False}


@pytest.mark.integration
def test_controls_roundtrip_and_ledger_mirror(tmp_path: Path) -> None:
    shadow = tmp_path / "shadow"
    shutil.copytree(FIXTURES, shadow / "ledgers")
    ctl = FileRiskControl(shadow)
    assert not ctl.kill_switch().active
    state, ledgers = ctl.engage("incident", flatten=True)
    assert state.active and state.flatten_paper_positions
    assert "T09_BTC_H1_CENT" in ledgers and "CHALLENGERS_M3_M4" not in ledgers
    assert ctl.suspend("T09_BTC_H1_CENT", reason="drift")
    assert not ctl.suspend("T09_BTC_H1_CENT", reason="drift")
    ctl.suspend_strategy("T09_BTC_D1_CENT", "monitor")
    assert set(ctl.suspended()) == {"T09_BTC_H1_CENT", "T09_BTC_D1_CENT"}
    assert ctl.resume("T09_BTC_H1_CENT", reason="reviewed")
    assert not ctl.resume("T09_BTC_H1_CENT", reason="reviewed")
    state, _ = ctl.release("resolved")
    assert not state.active
    for p in (shadow / "ledgers").glob("*.jsonl"):
        assert verify_ledger_file(p).valid, p.name
    snap = ctl.snapshot()
    assert snap["suspension_state_error"] is None


@pytest.mark.failure
def test_controls_fail_closed_and_validation(tmp_path: Path) -> None:
    ctl = FileRiskControl(tmp_path)
    with pytest.raises(ControlStateError):
        ctl.engage(" ")
    with pytest.raises(ControlStateError):
        ctl.release("")
    with pytest.raises(ControlStateError):
        ctl.suspend("X", reason="")
    with pytest.raises(ControlStateError):
        ctl.suspend("X", reason="r", state="PAUSE")
    with pytest.raises(ControlStateError):
        ctl.resume("X", reason="")
    (tmp_path / "controls").mkdir()
    (tmp_path / "controls" / "kill_switch.json").write_text("{bad")
    ks = ctl.kill_switch()
    assert ks.active and ks.fail_closed
    (tmp_path / "controls" / "kill_switch.json").write_text("[]")
    assert ctl.kill_switch().active
    (tmp_path / "controls" / "suspended_books.json").write_text("{bad")
    with pytest.raises(ControlStateError):
        ctl.suspended()
    assert ctl.snapshot()["suspension_state_error"]
    (tmp_path / "controls" / "suspended_books.json").write_text("[]")
    with pytest.raises(ControlStateError):
        ctl.suspended()


@pytest.mark.integration
def test_controls_files_readable_by_apexlive(tmp_path: Path) -> None:
    sys.path.insert(0, str(LIVE_SRC))
    try:
        from apexlive import controls as live_controls  # type: ignore[import-not-found]
    finally:
        sys.path.remove(str(LIVE_SRC))
    shadow = tmp_path / "shadow"
    shutil.copytree(FIXTURES, shadow / "ledgers")
    ctl = FileRiskControl(shadow)
    ctl.engage("x")
    ctl.suspend("P1_NZDJPY_SQZ_H4_STD", reason="y", state="DISABLE")
    assert live_controls.read_kill_switch(shadow).active
    susp = live_controls.read_suspended_books(shadow)
    assert susp["P1_NZDJPY_SQZ_H4_STD"].state == "DISABLE"
