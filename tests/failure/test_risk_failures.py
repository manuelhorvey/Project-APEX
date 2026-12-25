"""Failure-mode tests for the Independent Risk Authority (fail-closed guarantees)."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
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
    Position,
    RiskVerdict,
    RiskVetoError,
    Side,
)
from apex.observability import AlertDispatcher, AlertEvent
from apex.portfolio import PortfolioState
from apex.risk import (
    ExtendedRiskLimits,
    FileKillSwitch,
    FileRiskStateStore,
    IndependentRiskAuthority,
    RiskAuthorityClient,
    RiskReasonCode,
    RiskStateCorruptionError,
    verify_decision_signature,
)

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    jpy = Instrument("USDJPY", AssetClass.FX, "USD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-fail",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={
            "EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20),
            "USDJPY": SymbolSpec("USDJPY", "USDJPYc", jpy, 1.2, 0.0, 30),
        },
    )


def _intent(
    symbol: str = "EURUSD",
    *,
    side: Side = Side.LONG,
    entry: float = 1.1000,
    stop: float = 1.0980,
    target: float | None = 1.1050,
    ts: datetime = NOW,
) -> OrderIntent:
    return OrderIntent(
        intent_id="fail-int-1",
        strategy_id="T09",
        symbol=symbol,
        side=side,
        order_type=OrderType.MARKET,
        lots=1.0,
        entry_price=entry,
        stop_price=stop,
        target_price=target,
        risk_usd=2.0,
        created_at=ts,
    )


class _AlertSink:
    def __init__(self) -> None:
        self.events: list[AlertEvent] = []

    def send(self, event: AlertEvent) -> None:
        self.events.append(event)


@pytest.mark.failure
def test_missing_symbol_spec_and_missing_fx_rate_fail_closed(tmp_path: Path) -> None:
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW),
        state_store=FileRiskStateStore(tmp_path / "state.json"),
        default_fx_to_usd={},  # Deliberately missing USDJPY rate
        clock=lambda: NOW,
    )
    pstate = PortfolioState(NOW, 500.0, 500.0)

    # Unoffered symbol -> REJECTED
    d_sym = auth.evaluate(_intent("UNKNOWN"), pstate)
    assert d_sym.verdict is RiskVerdict.REJECTED
    assert d_sym.reasons == (RiskReasonCode.SYMBOL_NOT_OFFERED.value,)

    # Missing FX rate for JPY quote currency -> REJECTED
    d_fx = auth.evaluate(
        _intent("USDJPY", entry=150.0, stop=149.5, target=151.5),
        pstate,
    )
    assert d_fx.verdict is RiskVerdict.REJECTED
    assert d_fx.reasons == (RiskReasonCode.MISSING_FX_RATE.value,)

    # Missing FX rate on an existing open position -> REJECTED
    open_jpy = Position("p1", "T01", "USDJPY", Side.LONG, 0.5, 150.0, NOW, 149.5)
    d_open_fx = auth.evaluate(
        _intent("EURUSD"),
        PortfolioState(NOW, 500.0, 500.0, open_positions=(open_jpy,)),
    )
    assert d_open_fx.verdict is RiskVerdict.REJECTED
    assert d_open_fx.reasons == (RiskReasonCode.MISSING_FX_RATE.value,)


@pytest.mark.failure
def test_corrupted_state_file_halts_on_startup_and_mid_session(tmp_path: Path) -> None:
    state_path = tmp_path / "risk_state.json"
    state_path.write_text("{corrupted json!!!", encoding="utf-8")

    sink = _AlertSink()
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW),
        state_store=FileRiskStateStore(state_path),
        alerts=AlertDispatcher([sink]),
        clock=lambda: NOW,
    )
    assert auth.is_state_corrupted is True
    d = auth.evaluate(_intent(), PortfolioState(NOW, 500.0, 500.0))
    assert d.verdict is RiskVerdict.HALTED
    assert d.reasons == (RiskReasonCode.STATE_CORRUPTED_HALT.value,)
    assert len(sink.events) >= 1

    # Tampered hash mid-session must also halt immediately
    state_path2 = tmp_path / "risk_state_2.json"
    store2 = FileRiskStateStore(state_path2)
    auth2 = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks2.json", clock=lambda: NOW),
        state_store=store2,
        clock=lambda: NOW,
    )
    assert (
        auth2.evaluate(_intent(), PortfolioState(NOW, 500.0, 500.0)).is_approved is True
    )

    # Tamper with persisted equity without recomputing state_hash
    raw = json.loads(state_path2.read_text(encoding="utf-8"))
    raw["payload"]["risk_state"]["equity_usd"] = 999999.0
    state_path2.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(RiskStateCorruptionError, match="tamper"):
        store2.load()

    d_tampered = auth2.evaluate(_intent(), PortfolioState(NOW, 500.0, 500.0))
    assert d_tampered.verdict is RiskVerdict.HALTED
    assert d_tampered.reasons == (RiskReasonCode.STATE_CORRUPTED_HALT.value,)


@pytest.mark.failure
def test_corrupted_kill_switch_file_fails_closed(tmp_path: Path) -> None:
    ks_path = tmp_path / "kill_switch.json"
    ks_path.write_text(
        '{"payload": {"global_halted": false}, "state_hash": "bad"}', encoding="utf-8"
    )
    ks = FileKillSwitch(ks_path, clock=lambda: NOW)
    st = ks.status()
    assert st.global_halted is True
    assert "KILL_SWITCH_CORRUPTED" in st.reason

    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=ks,
        clock=lambda: NOW,
    )
    d = auth.evaluate(_intent(), PortfolioState(NOW, 500.0, 500.0))
    assert d.verdict is RiskVerdict.HALTED
    assert d.reasons == (RiskReasonCode.KILL_SWITCH_GLOBAL.value,)


@pytest.mark.failure
def test_clock_anomalies_halt_fail_closed(tmp_path: Path) -> None:
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW),
        extended_limits=ExtendedRiskLimits(max_clock_skew_seconds=60.0),
        clock=lambda: NOW,
        enforce_wall_clock=True,
    )

    # 1. Naive portfolio timestamp -> HALTED
    naive_ts = datetime(2026, 6, 1, 12, 0)
    d_naive = auth.evaluate(_intent(), PortfolioState(naive_ts, 500.0, 500.0))
    assert d_naive.verdict is RiskVerdict.HALTED
    assert d_naive.reasons == (RiskReasonCode.CLOCK_ANOMALY_HALT.value,)

    # 2. Wall-clock skew > 60s -> HALTED
    stale_ts = NOW - timedelta(seconds=180)
    d_skew = auth.evaluate(_intent(ts=stale_ts), PortfolioState(stale_ts, 500.0, 500.0))
    assert d_skew.verdict is RiskVerdict.HALTED
    assert d_skew.reasons == (RiskReasonCode.CLOCK_ANOMALY_HALT.value,)

    # 3. Intent timestamp skewed from portfolio timestamp -> HALTED
    d_intent_skew = auth.evaluate(
        _intent(ts=NOW - timedelta(seconds=120)),
        PortfolioState(NOW, 500.0, 500.0),
    )
    assert d_intent_skew.verdict is RiskVerdict.HALTED
    assert d_intent_skew.reasons == (RiskReasonCode.CLOCK_ANOMALY_HALT.value,)

    # 4. Backward clock regression across calls -> HALTED
    auth_replay = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks2.json", clock=lambda: NOW),
        extended_limits=ExtendedRiskLimits(max_clock_skew_seconds=60.0),
        clock=lambda: NOW,
        enforce_wall_clock=False,
    )
    t_later = NOW + timedelta(hours=2)
    assert auth_replay.evaluate(
        _intent(ts=t_later), PortfolioState(t_later, 500.0, 500.0)
    ).is_approved
    d_back = auth_replay.evaluate(_intent(ts=NOW), PortfolioState(NOW, 500.0, 500.0))
    assert d_back.verdict is RiskVerdict.HALTED
    assert d_back.reasons == (RiskReasonCode.CLOCK_ANOMALY_HALT.value,)


@pytest.mark.failure
def test_invalid_stop_target_and_zero_equity_rejected(tmp_path: Path) -> None:
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW),
        clock=lambda: NOW,
    )
    pstate = PortfolioState(NOW, 500.0, 500.0)

    # Stop on wrong side for LONG
    d_stop = auth.evaluate(_intent(entry=1.10, stop=1.11, target=1.15), pstate)
    assert d_stop.verdict is RiskVerdict.REJECTED
    assert d_stop.reasons == (RiskReasonCode.INVALID_STOP.value,)

    # Target on wrong side for SHORT
    d_short_tp = auth.evaluate(
        _intent(side=Side.SHORT, entry=1.10, stop=1.102, target=1.105), pstate
    )
    assert d_short_tp.verdict is RiskVerdict.REJECTED
    assert d_short_tp.reasons == (RiskReasonCode.MIN_RR_VIOLATION.value,)

    # Zero equity
    d_eq = auth.evaluate(_intent(), PortfolioState(NOW, 0.0, 500.0))
    assert d_eq.verdict is RiskVerdict.REJECTED
    assert d_eq.reasons == (RiskReasonCode.INSUFFICIENT_EQUITY.value,)


@pytest.mark.failure
def test_concurrent_access_and_signature_tamper_detection(tmp_path: Path) -> None:
    store = FileRiskStateStore(tmp_path / "concurrent_state.json")
    ks = FileKillSwitch(tmp_path / "concurrent_ks.json", clock=lambda: NOW)
    key = b"concurrent-signing-key-32-bytes!"
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=ks,
        state_store=store,
        clock=lambda: NOW,
        signing_key=key,
    )
    pstate = PortfolioState(NOW, 500.0, 500.0)

    def _worker(idx: int) -> bool:
        intent = replace(_intent(), intent_id=f"conc-{idx}")
        dec = auth.evaluate(intent, pstate)
        return dec.is_approved and verify_decision_signature(
            dec, intent=intent, authority_id=auth.authority_id, signing_key=key
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(24)))

    assert all(results)
    snap = store.load_snapshot()
    assert snap.revision == 24

    # Tampered decision signature fails verification
    legit_intent = _intent()
    legit = auth.evaluate(legit_intent, pstate)
    tampered = replace(legit, approved_lots=999.0)
    assert (
        verify_decision_signature(
            tampered,
            intent=legit_intent,
            authority_id=auth.authority_id,
            signing_key=key,
        )
        is False
    )

    # Unreachable IPC client fails closed
    client = RiskAuthorityClient(tmp_path / "missing.sock", timeout_seconds=0.5)
    with pytest.raises(RiskVetoError, match="unreachable"):
        client.evaluate(_intent(), pstate)


@pytest.mark.failure
def test_state_store_validation_and_ipc_error_paths(tmp_path: Path) -> None:
    import io

    from apex.risk import (
        compute_payload_hash,
        dispatch_rpc_request,
        portfolio_state_from_dict,
        portfolio_state_to_dict,
        serve_stdio,
    )
    from apex.risk.ipc import main as risk_cli_main

    # Missing state file fails closed on load
    missing_store = FileRiskStateStore(tmp_path / "does_not_exist.json")
    with pytest.raises(RiskStateCorruptionError, match="not found"):
        missing_store.load()

    # Schema version mismatch fails closed
    bad_schema_path = tmp_path / "bad_schema.json"
    bad_payload: dict[str, object] = {"schema_version": 999, "revision": 1}
    bad_schema_path.write_text(
        json.dumps(
            {"payload": bad_payload, "state_hash": compute_payload_hash(bad_payload)}
        ),
        encoding="utf-8",
    )
    with pytest.raises(RiskStateCorruptionError, match="schema_version"):
        FileRiskStateStore(bad_schema_path).load()

    # Bad revision fails closed
    bad_rev_path = tmp_path / "bad_rev.json"
    bad_rev: dict[str, object] = {"schema_version": 1, "revision": 0}
    bad_rev_path.write_text(
        json.dumps({"payload": bad_rev, "state_hash": compute_payload_hash(bad_rev)}),
        encoding="utf-8",
    )
    with pytest.raises(RiskStateCorruptionError, match="revision"):
        FileRiskStateStore(bad_rev_path).load()

    # IPC RPC error handling & open positions round-trip
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW),
        clock=lambda: NOW,
    )
    assert (
        dispatch_rpc_request(auth, {"method": "unknown_op", "params": {}})["ok"]
        is False
    )
    assert (
        dispatch_rpc_request(auth, {"method": "evaluate", "params": "bad"})["ok"]
        is False
    )
    assert (
        dispatch_rpc_request(auth, {"method": "evaluate", "params": {}})["ok"] is False
    )
    susp = dispatch_rpc_request(
        auth,
        {
            "method": "suspend_strategy",
            "params": {"strategy_id": "T09", "reason": "test"},
        },
    )
    assert susp["ok"] is True

    # PortfolioState with open positions round-trips cleanly
    pos = Position("p1", "T01", "EURUSD", Side.LONG, 0.5, 1.10, NOW, 1.098, 1.106)
    ps = PortfolioState(NOW, 500.0, 500.0, open_positions=(pos,))
    assert portfolio_state_from_dict(portfolio_state_to_dict(ps)) == ps

    # Stdio handles invalid JSON and non-object JSON gracefully
    out = io.StringIO()
    serve_stdio(auth, stdin=io.StringIO("not-json\n[]\n\n"), stdout=out)
    resps = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(resps) == 2
    assert resps[0]["ok"] is False
    assert resps[1]["ok"] is False

    # CLI halt command
    assert (
        risk_cli_main(["--state-dir", str(tmp_path), "halt", "--reason", "drill"]) == 0
    )
