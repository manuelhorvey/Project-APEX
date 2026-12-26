"""Integration & parity tests: apex.risk vs apexbt.risk, restart recovery, IPC."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import (
    AssetClass,
    Instrument,
    OrderIntent,
    OrderType,
    RiskVerdict,
    Side,
)
from apex.portfolio import PortfolioState
from apex.risk import (
    DailyDrawdownTracker,
    ExtendedRiskLimits,
    FileKillSwitch,
    FileRiskStateStore,
    IndependentRiskAuthority,
    RiskAuthorityClient,
    RiskAuthorityServer,
    RiskReasonCode,
    RollingDrawdownBreaker,
    RollingDrawdownWindow,
    compute_atr,
    compute_ewma_vol_scale,
    serve_stdio,
    verify_decision_signature,
)
from apex.risk.ipc import (
    intent_to_dict,
    portfolio_state_to_dict,
)
from apex.risk.ipc import main as risk_cli_main

T0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)


def _cent_profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    jpy = Instrument("USDJPY", AssetClass.FX, "USD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-fixture",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={
            "EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20),
            "USDJPY": SymbolSpec("USDJPY", "USDJPYc", jpy, 1.2, 0.0, 30),
        },
    )


def _make_authority(
    tmp_path: Path, *, max_eff_lev: float = 100.0
) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_cent_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: T0),
        state_store=FileRiskStateStore(tmp_path / "risk_state.json"),
        extended_limits=ExtendedRiskLimits(
            include_costs_in_risk_budget=False,
            max_currency_risk_pct=10.0,
            max_correlated_risk_pct=10.0,
            max_margin_utilization_pct=100.0,
            max_effective_leverage=max_eff_lev,
        ),
        default_fx_to_usd={"USDJPY": 150.0, "EURUSD": 1.10},
        clock=lambda: T0,
    )


@pytest.mark.integration
def test_parity_sizing_and_owner_rules_against_apexbt_golden(tmp_path: Path) -> None:
    """Verify exact numerical and reason-code parity with apexbt.risk golden outputs."""
    auth = _make_authority(tmp_path)
    pstate = PortfolioState(timestamp=T0, equity_usd=500.0, peak_equity_usd=500.0)

    # Golden 1: EURUSD basic ($500 * 1% = $5, stop=0.0020 -> 2.50 lots)
    d1 = auth.evaluate(
        OrderIntent(
            "g1",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            10.0,
            1.1000,
            1.0980,
            1.1050,
            5.0,
            T0,
        ),
        pstate,
    )
    assert d1.is_approved is True
    assert d1.approved_lots == 2.5

    # Golden 2: EURUSD round down (stop=0.0033 -> raw 1.51515 -> 1.51 lots)
    d2 = auth.evaluate(
        OrderIntent(
            "g2",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            10.0,
            1.1000,
            1.0967,
            1.1085,
            5.0,
            T0,
        ),
        pstate,
    )
    assert d2.is_approved is True
    assert d2.approved_lots == 1.51

    # Golden 3: USDJPY FX conversion (USDJPY=150 -> stop=0.50 -> 1.50 lots)
    d3 = auth.evaluate(
        OrderIntent(
            "g3",
            "T09",
            "USDJPY",
            Side.LONG,
            OrderType.MARKET,
            10.0,
            150.0,
            149.5,
            151.5,
            5.0,
            T0,
        ),
        pstate,
    )
    assert d3.is_approved is True
    assert d3.approved_lots == 1.5

    # Golden 4: Min-lot exceeds budget (stop=1.0 -> min 0.01 lot = $10 > $5)
    d4 = auth.evaluate(
        OrderIntent(
            "g4",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            1.0,
            2.0,
            1.0,
            5.0,
            10.0,
            T0,
        ),
        pstate,
    )
    assert d4.verdict is RiskVerdict.REJECTED
    assert d4.reasons == (RiskReasonCode.MIN_LOT_EXCEEDS_BUDGET.value,)

    # Golden 5: Min R:R violation (2.0 < 2.5)
    d5 = auth.evaluate(
        OrderIntent(
            "g5",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            1.0,
            1.1000,
            1.0980,
            1.1040,
            2.0,
            T0,
        ),
        pstate,
    )
    assert d5.verdict is RiskVerdict.REJECTED
    assert d5.reasons == (RiskReasonCode.MIN_RR_VIOLATION.value,)

    # Golden 6: Stops level violation (0.00010 < 20 * 0.00001 = 0.00020)
    d6 = auth.evaluate(
        OrderIntent(
            "g6",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            1.0,
            1.1000,
            1.0999,
            1.1005,
            1.0,
            T0,
        ),
        pstate,
    )
    assert d6.verdict is RiskVerdict.REJECTED
    assert d6.reasons == (RiskReasonCode.STOPS_LEVEL_VIOLATION.value,)


@pytest.mark.integration
def test_parity_drawdown_atr_ewma_against_apexbt_golden() -> None:
    """Verify parity for DailyDrawdownTracker, RollingDrawdownBreaker, ATR, EWMA."""
    # Daily DD golden: [(0.0, False), (0.026, True), (0.0, False)]
    dt = DailyDrawdownTracker(halt_pct=0.025, reset_hour_utc=22)
    t1 = datetime(2026, 6, 1, 15, 0, tzinfo=UTC)
    t2 = datetime(2026, 6, 1, 22, 5, tzinfo=UTC)
    assert dt.update(T0, 500.0) == (0.0, False)
    dd1, h1 = dt.update(t1, 487.0)
    assert dd1 == pytest.approx(0.026)
    assert h1 is True
    assert dt.update(t2, 487.0) == (0.0, False)

    # Rolling DD golden:
    # [(0, 500, False, None), (2, 479, True, 5), (4, 495, False, None),
    #  (10, 469, True, 20), (31, 469, False, None)]
    rb = RollingDrawdownBreaker(
        windows=(RollingDrawdownWindow(5, 0.04), RollingDrawdownWindow(20, 0.06)),
        enabled=True,
        action="hard",
    )
    expected = [
        (0, 500.0, False, None),
        (2, 479.0, True, 5),
        (4, 495.0, False, None),
        (10, 469.0, True, 20),
        (31, 469.0, False, None),
    ]
    for day_off, eq, exp_halted, exp_days in expected:
        halted, win = rb.update(T0 + timedelta(days=day_off), eq)
        assert halted is exp_halted
        assert (win.days if win else None) == exp_days

    # ATR & EWMA golden
    highs = [1.10, 1.12, 1.13, 1.11, 1.15]
    lows = [1.09, 1.10, 1.11, 1.09, 1.12]
    closes = [1.095, 1.11, 1.12, 1.10, 1.14]
    assert compute_atr(highs, lows, closes, period=3) == pytest.approx(
        0.0333333333, abs=1e-9
    )
    assert compute_ewma_vol_scale(closes, enabled=True) == pytest.approx(
        0.421338427, abs=1e-9
    )


@pytest.mark.integration
def test_restart_recovery_preserves_daily_and_rolling_halts(tmp_path: Path) -> None:
    """A newly started IndependentRiskAuthority must recover persisted DD halts."""
    auth1 = _make_authority(tmp_path)
    intent_t0 = OrderIntent(
        "r1",
        "T09",
        "EURUSD",
        Side.LONG,
        OrderType.MARKET,
        1.0,
        1.10,
        1.098,
        1.105,
        2.0,
        T0,
    )
    assert (
        auth1.evaluate(intent_t0, PortfolioState(T0, 500.0, 500.0)).is_approved is True
    )

    # Day 2: drop to $469 -> 6.2% rolling 5D breach. Daily tracker resets on the
    # new trading day, so the default action is 0.5x soft-scale rather than halt.
    t_day2 = T0 + timedelta(days=2)
    intent_d2 = OrderIntent(
        "r2",
        "T09",
        "EURUSD",
        Side.LONG,
        OrderType.MARKET,
        10.0,
        1.10,
        1.098,
        1.105,
        2.0,
        t_day2,
    )
    d_throttled = auth1.evaluate(intent_d2, PortfolioState(t_day2, 469.0, 500.0))
    assert d_throttled.is_approved is True
    assert RiskReasonCode.ROLLING_5D_DD_THROTTLE.value in d_throttled.reasons
    assert d_throttled.approved_lots == pytest.approx(1.17)

    # Restart on next trading day: 5D peak $500 persists and soft-scale remains.
    t_day3 = T0 + timedelta(days=3)
    auth2 = _make_authority(tmp_path)
    intent_d3 = OrderIntent(
        "r3",
        "T09",
        "EURUSD",
        Side.LONG,
        OrderType.MARKET,
        10.0,
        1.10,
        1.098,
        1.105,
        2.0,
        t_day3,
    )
    d_after_restart = auth2.evaluate(intent_d3, PortfolioState(t_day3, 469.0, 500.0))
    assert d_after_restart.is_approved is True
    assert RiskReasonCode.ROLLING_5D_DD_THROTTLE.value in d_after_restart.reasons
    # $469 * 1% * 0.5 / 0.0020 = 1.1725 -> 1.17 lots
    assert d_after_restart.approved_lots == pytest.approx(1.17)


@pytest.mark.integration
def test_unix_socket_ipc_stdio_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify standalone IPC server/client, stdio JSON-RPC, and CLI commands."""
    signing_key = b"ipc-test-signing-key-32-bytes!!!"
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_cent_profile(),
        kill_switch=FileKillSwitch(tmp_path / "kill_switch.json", clock=lambda: T0),
        state_store=FileRiskStateStore(tmp_path / "risk_state.json"),
        extended_limits=ExtendedRiskLimits(include_costs_in_risk_budget=False),
        default_fx_to_usd={"USDJPY": 150.0},
        clock=lambda: T0,
        signing_key=signing_key,
    )

    sock_path = tmp_path / "risk.sock"
    server = RiskAuthorityServer(auth, sock_path)
    server.start_background()
    try:
        client = RiskAuthorityClient(sock_path, fx_to_usd={"USDJPY": 150.0})
        ping_resp = client.call("ping")
        assert ping_resp["ok"] is True

        intent = OrderIntent(
            "ipc-1",
            "T09",
            "EURUSD",
            Side.LONG,
            OrderType.MARKET,
            1.0,
            1.10,
            1.098,
            1.105,
            2.0,
            T0,
        )
        pstate = PortfolioState(T0, 500.0, 500.0)
        decision = client.evaluate(intent, pstate)
        assert decision.is_approved is True
        assert decision.approved_lots == 1.0
        assert verify_decision_signature(
            decision,
            intent=intent,
            authority_id=auth.authority_id,
            signing_key=signing_key,
        )

        # Engage halt via IPC and confirm next evaluation is HALTED
        halt_resp = client.call("halt_all", {"reason": "ipc_test"})
        assert halt_resp["ok"] is True
        halted_dec = client.evaluate(intent, pstate)
        assert halted_dec.verdict is RiskVerdict.HALTED
        assert halted_dec.reasons == (RiskReasonCode.KILL_SWITCH_GLOBAL.value,)
    finally:
        server.stop()

    # Stdio JSON-RPC round-trip
    req_line = json.dumps(
        {
            "method": "status",
            "params": {},
        }
    )
    eval_line = json.dumps(
        {
            "method": "evaluate",
            "params": {
                "intent": intent_to_dict(
                    OrderIntent(
                        "stdio-1",
                        "T09",
                        "EURUSD",
                        Side.LONG,
                        OrderType.MARKET,
                        1.0,
                        1.10,
                        1.098,
                        1.105,
                        2.0,
                        T0,
                    )
                ),
                "portfolio_state": portfolio_state_to_dict(
                    PortfolioState(T0, 500.0, 500.0)
                ),
            },
        }
    )
    out_buf = io.StringIO()
    rc = serve_stdio(
        auth, stdin=io.StringIO(req_line + "\n" + eval_line + "\n"), stdout=out_buf
    )
    assert rc == 0
    lines = [
        json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()
    ]
    assert len(lines) == 2
    assert lines[0]["ok"] is True
    assert lines[1]["result"]["verdict"] == RiskVerdict.HALTED.value

    # CLI subcommands
    assert (
        risk_cli_main(
            ["--state-dir", str(tmp_path), "clear-halt", "--reason", "resume"]
        )
        == 0
    )
    assert (
        risk_cli_main(
            [
                "--state-dir",
                str(tmp_path),
                "suspend",
                "--strategy-id",
                "T09",
                "--reason",
                "audit",
            ]
        )
        == 0
    )
    assert (
        risk_cli_main(
            [
                "--state-dir",
                str(tmp_path),
                "resume",
                "--strategy-id",
                "T09",
                "--reason",
                "done",
            ]
        )
        == 0
    )
    assert risk_cli_main(["--state-dir", str(tmp_path), "status"]) == 0
    captured = capsys.readouterr().out
    assert '"global_halted": false' in captured
