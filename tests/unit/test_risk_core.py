"""Unit tests for the Independent Risk Authority package (`apex.risk`)."""

from __future__ import annotations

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
from apex.observability import AlertDispatcher, AlertEvent, MetricsRegistry
from apex.portfolio import PortfolioState
from apex.risk import (
    DailyDrawdownTracker,
    ExtendedRiskLimits,
    FileKillSwitch,
    FileRiskStateStore,
    IndependentRiskAuthority,
    KillSwitchState,
    RiskReasonCode,
    RiskState,
    RollingDrawdownBreaker,
    RollingDrawdownWindow,
    check_correlation_concentration,
    check_currency_exposure,
    check_margin_and_leverage,
    compute_atr,
    compute_ewma_vol_scale,
    compute_notional_usd,
    compute_required_margin_usd,
    default_correlation_group,
    estimate_spread_cost_per_lot_usd,
    min_stop_distance_price,
    resolve_currency_to_usd,
    rolling_reason_code,
    round_volume_down,
    size_fixed_fractional,
    trading_day_key,
    value_per_price_unit_per_lot_usd,
    verify_decision_signature,
)

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def _make_profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    gbp = Instrument("GBPUSD", AssetClass.FX, "GBP", "USD", 0.0001, 1000.0, 0.01, 0.01)
    jpy = Instrument("USDJPY", AssetClass.FX, "USD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    nzdjpy = Instrument("NZDJPY", AssetClass.FX, "NZD", "JPY", 0.01, 1000.0, 0.01, 0.01)
    xau = Instrument("XAUUSD", AssetClass.METAL, "XAU", "USD", 0.01, 1.0, 0.01, 0.01)
    btc = Instrument("BTCUSD", AssetClass.CRYPTO, "BTC", "USD", 1.0, 0.01, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-test",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={
            "EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20),
            "GBPUSD": SymbolSpec("GBPUSD", "GBPUSDc", gbp, 1.2, 0.0, 20),
            "USDJPY": SymbolSpec("USDJPY", "USDJPYc", jpy, 1.2, 0.0, 30),
            "NZDJPY": SymbolSpec("NZDJPY", "NZDJPYc", nzdjpy, 2.0, 0.0, 30),
            "XAUUSD": SymbolSpec("XAUUSD", "XAUUSDc", xau, 2.5, 0.0, 50),
            "BTCUSD": SymbolSpec("BTCUSD", "BTCUSDc", btc, 25.0, 0.0, 0),
        },
    )


def _make_intent(
    *,
    symbol: str = "EURUSD",
    side: Side = Side.LONG,
    lots: float = 2.0,
    entry: float = 1.1000,
    stop: float = 1.0980,
    target: float | None = 1.1050,
    strategy_id: str = "T09",
    ts: datetime = NOW,
) -> OrderIntent:
    return OrderIntent(
        intent_id="int-001",
        strategy_id=strategy_id,
        symbol=symbol,
        side=side,
        order_type=OrderType.MARKET,
        lots=lots,
        entry_price=entry,
        stop_price=stop,
        target_price=target,
        risk_usd=4.0,
        created_at=ts,
        correlation_id="corr-001",
    )


class _RecordingAlertHook:
    def __init__(self) -> None:
        self.events: list[AlertEvent] = []

    def send(self, event: AlertEvent) -> None:
        self.events.append(event)


@pytest.mark.unit
def test_drawdown_helpers_and_trackers() -> None:
    assert compute_atr([1.0], [0.9], [0.95], period=14) == 0.0
    with pytest.raises(ValueError, match="equal length"):
        compute_atr([1.0, 2.0], [0.9], [0.95])

    assert compute_ewma_vol_scale([1.0, 1.1, 1.2], enabled=False) == 1.0
    assert compute_ewma_vol_scale([1.0, 0.0, 1.2], enabled=True) == 0.0

    assert trading_day_key(datetime(2026, 6, 1, 21, 59, tzinfo=UTC), 22) == "2026-05-31"
    assert trading_day_key(datetime(2026, 6, 1, 22, 0, tzinfo=UTC), 22) == "2026-06-01"

    with pytest.raises(ValueError, match="days must be > 0"):
        RollingDrawdownWindow(days=0, limit_pct=0.04)
    with pytest.raises(ValueError, match="limit_pct"):
        RollingDrawdownWindow(days=5, limit_pct=1.0)

    assert (
        rolling_reason_code(RollingDrawdownWindow(5, 0.04))
        is RiskReasonCode.ROLLING_5D_DD_HALT
    )
    assert (
        rolling_reason_code(RollingDrawdownWindow(20, 0.06))
        is RiskReasonCode.ROLLING_20D_DD_HALT
    )
    assert (
        rolling_reason_code(RollingDrawdownWindow(10, 0.05))
        is RiskReasonCode.ROLLING_DD_HALT
    )

    dt = DailyDrawdownTracker(halt_pct=0.025, reset_hour_utc=22)
    dd, halted = dt.update(NOW, 500.0)
    assert dd == 0.0
    assert halted is False
    dd, halted = dt.update(NOW + timedelta(hours=1), 487.0)
    assert halted is True
    assert dd == pytest.approx(0.026)

    # Round-trip serialization
    restored = DailyDrawdownTracker.from_dict(
        dt.to_dict(), halt_pct=0.025, reset_hour_utc=22
    )
    assert restored.halted is True
    assert restored.day_start_equity == 500.0

    # Zero equity halts daily tracker
    dt_zero = DailyDrawdownTracker(halt_pct=0.025, reset_hour_utc=22)
    _, halted_zero = dt_zero.update(NOW, 0.0)
    assert halted_zero is True

    # Disabled rolling breaker never halts
    rb_off = RollingDrawdownBreaker(enabled=False)
    assert rb_off.update(NOW, 500.0) == (False, None)
    assert rb_off.update(NOW + timedelta(days=1), 100.0) == (False, None)
    assert rb_off.halted is False


@pytest.mark.unit
def test_sizing_and_fx_conversion() -> None:
    profile = _make_profile()
    eur_spec = profile.symbols["EURUSD"]
    jpy_spec = profile.symbols["USDJPY"]

    assert resolve_currency_to_usd("USD", {}) == 1.0
    assert resolve_currency_to_usd("USC", {}) == 0.01
    assert resolve_currency_to_usd("EUR", {"EURUSD": 1.1}) == 1.1
    assert resolve_currency_to_usd("JPY", {"USDJPY": 150.0}) == pytest.approx(
        1.0 / 150.0
    )
    assert resolve_currency_to_usd("GBP", {"GBP": 1.25}) == 1.25

    with pytest.raises(RiskVetoError, match="Empty currency"):
        resolve_currency_to_usd("", {})
    with pytest.raises(RiskVetoError, match="Missing FX"):
        resolve_currency_to_usd("CHF", {})
    with pytest.raises(RiskVetoError, match="Non-positive"):
        resolve_currency_to_usd("EUR", {"EURUSD": -1.0})

    assert value_per_price_unit_per_lot_usd(eur_spec, {}) == 1000.0
    assert value_per_price_unit_per_lot_usd(
        jpy_spec, {"USDJPY": 150.0}
    ) == pytest.approx(1000.0 / 150.0)

    assert round_volume_down(1.519, 0.01) == 1.51
    assert round_volume_down(0.0, 0.01) == 0.0
    assert round_volume_down(50.0, 0.01, max_lot=10.0) == 10.0
    with pytest.raises(RiskVetoError, match="lot_step"):
        round_volume_down(1.0, 0.0)

    assert min_stop_distance_price(eur_spec) == pytest.approx(0.0002)
    assert min_stop_distance_price(profile.symbols["BTCUSD"]) == 0.0
    assert estimate_spread_cost_per_lot_usd(eur_spec, 1000.0) > 0.0
    assert compute_notional_usd(1.0, 1.1, eur_spec, {}) == pytest.approx(1100.0)
    assert compute_required_margin_usd(1100.0, 100) == pytest.approx(11.0)
    with pytest.raises(RiskVetoError, match="leverage"):
        compute_required_margin_usd(1000.0, 0)

    # Zero scaling rejected
    res_zero = size_fixed_fractional(
        symbol="EURUSD",
        equity_usd=500.0,
        current_open_risk_usd=0.0,
        stop_distance=0.0020,
        target_distance=0.0050,
        requested_lots=1.0,
        spec=eur_spec,
        profile=profile,
        fx_to_usd={},
        max_risk_per_trade_frac=0.01,
        max_aggregate_risk_frac=0.02,
        strength=0.0,
        include_costs_in_risk_budget=False,
    )
    assert res_zero.approved is False
    assert res_zero.reason_code is RiskReasonCode.ZERO_SCALING


@pytest.mark.unit
def test_exposure_correlation_and_margin_checks() -> None:
    profile = _make_profile()
    fx = {"USDJPY": 150.0, "EURUSD": 1.10, "GBPUSD": 1.25, "NZDJPY": 90.0}

    assert default_correlation_group(profile.symbols["BTCUSD"].instrument) == "CRYPTO"
    assert default_correlation_group(profile.symbols["XAUUSD"].instrument) == "METALS"
    assert default_correlation_group(profile.symbols["USDJPY"].instrument) == "FX_JPY"
    assert (
        default_correlation_group(profile.symbols["EURUSD"].instrument)
        == "FX_USD_MAJORS"
    )

    # Existing EURUSD position risking $5.00 (1% of $500)
    open_eur = Position(
        position_id="pos-1",
        strategy_id="T01",
        symbol="EURUSD",
        side=Side.LONG,
        lots=2.5,
        entry_price=1.1000,
        opened_at=NOW,
        stop_price=1.0980,
    )

    # Adding GBPUSD risking $4.00 pushes USD exposure to $9.00 > $7.50 (1.5% of $500)
    ccy_res = check_currency_exposure(
        candidate_symbol="GBPUSD",
        candidate_spec=profile.symbols["GBPUSD"],
        candidate_risk_usd=4.0,
        open_positions=(open_eur,),
        equity_usd=500.0,
        profile=profile,
        fx_to_usd=fx,
        max_currency_risk_pct=1.5,
    )
    assert ccy_res.passed is False
    assert ccy_res.reason_code is RiskReasonCode.CURRENCY_EXPOSURE_CAP

    # Correlation cluster check (FX_USD_MAJORS: EURUSD + GBPUSD = $9.00 > $7.50)
    corr_res = check_correlation_concentration(
        candidate_symbol="GBPUSD",
        candidate_spec=profile.symbols["GBPUSD"],
        candidate_risk_usd=4.0,
        open_positions=(open_eur,),
        equity_usd=500.0,
        profile=profile,
        fx_to_usd=fx,
        max_correlated_risk_pct=1.5,
    )
    assert corr_res.passed is False
    assert corr_res.reason_code is RiskReasonCode.CORRELATION_CONCENTRATION_CAP

    # Margin/leverage check: 15 lots EURUSD at 1.10 = $16,500 notional -> 33x > 20x cap
    lev_res = check_margin_and_leverage(
        candidate_symbol="EURUSD",
        candidate_spec=profile.symbols["EURUSD"],
        candidate_lots=15.0,
        candidate_entry_price=1.10,
        open_positions=(),
        equity_usd=500.0,
        profile=profile,
        fx_to_usd=fx,
        max_margin_utilization_pct=50.0,
        max_effective_leverage=20.0,
    )
    assert lev_res.passed is False
    assert lev_res.reason_code is RiskReasonCode.LEVERAGE_EXCEEDED

    # Margin cap: 10% of $500 = $50; 6 lots EURUSD -> $66 margin > $50
    margin_res = check_margin_and_leverage(
        candidate_symbol="EURUSD",
        candidate_spec=profile.symbols["EURUSD"],
        candidate_lots=6.0,
        candidate_entry_price=1.10,
        open_positions=(),
        equity_usd=500.0,
        profile=profile,
        fx_to_usd=fx,
        max_margin_utilization_pct=10.0,
        max_effective_leverage=100.0,
    )
    assert margin_res.passed is False
    assert margin_res.reason_code is RiskReasonCode.MARGIN_INSUFFICIENT

    # ExtendedRiskLimits validation
    with pytest.raises(ValueError, match="daily_reset_hour_utc"):
        ExtendedRiskLimits(daily_reset_hour_utc=24)
    with pytest.raises(ValueError, match="max_currency_risk_pct"):
        ExtendedRiskLimits(max_currency_risk_pct=0.0)
    with pytest.raises(ValueError, match="max_margin_utilization_pct"):
        ExtendedRiskLimits(max_margin_utilization_pct=150.0)


@pytest.mark.unit
def test_file_kill_switch_and_audit_trail(tmp_path: Path) -> None:
    ks = FileKillSwitch(tmp_path / "kill_switch.json", clock=lambda: NOW)
    assert ks.status().global_halted is False

    st1 = ks.halt_all("emergency drill", actor="owner")
    assert st1.global_halted is True
    assert st1.reason == "emergency drill"

    st2 = ks.suspend_strategy("T09", "drift detected", actor="monitor")
    assert "T09" in st2.suspended_strategies
    assert st2.global_halted is True

    st3 = ks.clear_halt("drill complete", actor="owner")
    assert st3.global_halted is False
    assert "T09" in st3.suspended_strategies

    st4 = ks.resume_strategy("T09", "verified", actor="owner")
    assert "T09" not in st4.suspended_strategies

    audit = ks.read_audit_log()
    assert [e.action for e in audit] == [
        "HALT_ALL",
        "SUSPEND_STRATEGY",
        "CLEAR_HALT",
        "RESUME_STRATEGY",
    ]
    assert all(len(e.state_hash) == 64 for e in audit)

    with pytest.raises(ValueError, match="non-empty reason"):
        ks.clear_halt("   ")
    with pytest.raises(ValueError, match="non-empty"):
        ks.suspend_strategy("", "reason")


@pytest.mark.unit
def test_file_risk_state_store_roundtrip(tmp_path: Path) -> None:
    store = FileRiskStateStore(tmp_path / "risk_state.json")
    assert store.exists() is False
    ks = KillSwitchState(False, "", NOW, frozenset({"T01"}))
    rs = RiskState(NOW, 500.0, 500.0, 510.0, 520.0, 4.5, ks)
    store.save(rs)
    loaded = store.load()
    assert loaded == rs
    snap1 = store.load_snapshot()
    assert snap1.revision == 1

    store.save(rs)
    snap2 = store.load_snapshot()
    assert snap2.revision == 2
    assert snap2.state_hash != snap1.state_hash


@pytest.mark.unit
def test_independent_risk_authority_approve_resize_veto_and_signatures(
    tmp_path: Path,
) -> None:
    profile = _make_profile()
    ks = FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW)
    store = FileRiskStateStore(tmp_path / "risk_state.json")
    metrics = MetricsRegistry()
    hook = _RecordingAlertHook()
    alerts = AlertDispatcher([hook])
    signing_key = b"unit-test-signing-key-32-bytes!!"

    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=profile,
        kill_switch=ks,
        state_store=store,
        extended_limits=ExtendedRiskLimits(include_costs_in_risk_budget=False),
        default_fx_to_usd={"USDJPY": 150.0},
        metrics=metrics,
        alerts=alerts,
        clock=lambda: NOW,
        signing_key=signing_key,
    )

    pstate = PortfolioState(timestamp=NOW, equity_usd=500.0, peak_equity_usd=500.0)

    # 1. Clean approval (requested 2.0 lots <= budget 2.50 lots)
    intent_ok = _make_intent(lots=2.0)
    d_ok = auth.evaluate(intent_ok, pstate)
    assert d_ok.is_approved is True
    assert d_ok.approved_lots == 2.0
    assert d_ok.reasons == (RiskReasonCode.APPROVED.value,)
    assert verify_decision_signature(
        d_ok,
        intent=intent_ok,
        authority_id=auth.authority_id,
        signing_key=signing_key,
    )

    # 2. Resize down (requested 5.0 lots -> budget allows 2.50 lots)
    d_resize = auth.evaluate(_make_intent(lots=5.0), pstate)
    assert d_resize.is_approved is True
    assert d_resize.approved_lots == 2.5
    assert d_resize.reasons == (RiskReasonCode.APPROVED_RESIZED.value,)

    # 3. Max concurrent positions (4 already open)
    four_pos = tuple(
        Position(f"p-{i}", "T01", "EURUSD", Side.LONG, 0.1, 1.10, NOW, 1.098)
        for i in range(4)
    )
    d_max = auth.evaluate(
        _make_intent(lots=1.0),
        PortfolioState(NOW, 500.0, 500.0, open_positions=four_pos),
    )
    assert d_max.verdict is RiskVerdict.REJECTED
    assert d_max.reasons == (RiskReasonCode.MAX_POSITIONS_REACHED.value,)

    # 4. Per-strategy suspension
    ks.suspend_strategy("T09", "review")
    d_susp = auth.evaluate(_make_intent(strategy_id="T09"), pstate)
    assert d_susp.verdict is RiskVerdict.REJECTED
    assert d_susp.reasons == (RiskReasonCode.STRATEGY_SUSPENDED.value,)

    # 5. Global kill switch -> HALTED + alert emitted
    ks.halt_all("manual stop")
    d_halt = auth.evaluate(_make_intent(strategy_id="OTHER"), pstate)
    assert d_halt.verdict is RiskVerdict.HALTED
    assert d_halt.reasons == (RiskReasonCode.KILL_SWITCH_GLOBAL.value,)
    assert len(hook.events) >= 1

    snap = metrics.snapshot()
    counters = snap["counters"]
    assert isinstance(counters, dict)
    assert counters["risk.decisions.total"] == 5.0
    assert counters["risk.decisions.approved"] == 2.0
    assert counters["risk.decisions.resized"] == 1.0
    assert counters["risk.decisions.rejected"] == 2.0
    assert counters["risk.decisions.halted"] == 1.0


@pytest.mark.unit
def test_authority_exposure_aggregate_and_strict_rr_branches(tmp_path: Path) -> None:
    profile = _make_profile()
    ks = FileKillSwitch(tmp_path / "ks.json", clock=lambda: NOW)
    store = FileRiskStateStore(tmp_path / "state.json")
    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=profile,
        kill_switch=ks,
        state_store=store,
        extended_limits=ExtendedRiskLimits(
            include_costs_in_risk_budget=False,
            require_target_for_rr=True,
            max_currency_risk_pct=1.2,
            max_correlated_risk_pct=1.2,
            max_margin_utilization_pct=50.0,
            max_effective_leverage=20.0,
        ),
        fx_rates_provider=lambda: {"USDJPY": 150.0},
        clock=lambda: NOW,
    )
    assert auth.current_state() is None

    # Strict R:R rejects missing target
    p0 = PortfolioState(NOW, 500.0, 500.0)
    d_no_tp = auth.evaluate(_make_intent(target=None), p0)
    assert d_no_tp.verdict is RiskVerdict.REJECTED
    assert d_no_tp.reasons == (RiskReasonCode.MIN_RR_VIOLATION.value,)
    assert auth.current_state() is not None

    # Aggregate risk cap reached ($10 open risk on $500 = 2.0%)
    big_pos = Position("p1", "T01", "EURUSD", Side.LONG, 5.0, 1.10, NOW, 1.098)
    d_agg = auth.evaluate(
        _make_intent(
            symbol="XAUUSD", entry=2000.0, stop=1998.0, target=2006.0, lots=1.0
        ),
        PortfolioState(NOW, 500.0, 500.0, open_positions=(big_pos,)),
    )
    assert d_agg.verdict is RiskVerdict.REJECTED
    assert d_agg.reasons == (RiskReasonCode.AGGREGATE_RISK_CAP.value,)

    # Currency exposure cap inside evaluate: EURUSD $5 + GBPUSD $2 > $6 cap
    one_pct_pos = Position("p2", "T01", "EURUSD", Side.LONG, 2.5, 1.10, NOW, 1.098)
    d_ccy = auth.evaluate(
        _make_intent(symbol="GBPUSD", entry=1.25, stop=1.248, target=1.256, lots=1.0),
        PortfolioState(NOW, 500.0, 500.0, open_positions=(one_pct_pos,)),
    )
    assert d_ccy.verdict is RiskVerdict.REJECTED
    assert d_ccy.reasons == (RiskReasonCode.CURRENCY_EXPOSURE_CAP.value,)

    # Daily DD halt inside authority.evaluate
    d_dd = auth.evaluate(
        _make_intent(), PortfolioState(NOW + timedelta(minutes=1), 485.0, 500.0)
    )
    assert d_dd.verdict is RiskVerdict.HALTED
    assert d_dd.reasons == (RiskReasonCode.DAILY_DD_HALT.value,)


@pytest.mark.unit
def test_default_correlation_groups_all_asset_classes() -> None:
    wti = Instrument("WTI", AssetClass.ENERGY, "WTI", "USD", 0.01, 10.0, 0.01, 0.01)
    spx = Instrument("SPX500", AssetClass.INDEX, "SPX", "USD", 0.1, 1.0, 0.01, 0.01)
    chf = Instrument("USDCHF", AssetClass.FX, "USD", "CHF", 0.0001, 1000.0, 0.01, 0.01)
    aud = Instrument("AUDUSD", AssetClass.FX, "AUD", "USD", 0.0001, 1000.0, 0.01, 0.01)
    eurgbp = Instrument(
        "EURGBP", AssetClass.FX, "EUR", "GBP", 0.0001, 1000.0, 0.01, 0.01
    )
    assert default_correlation_group(wti) == "ENERGY"
    assert default_correlation_group(spx) == "INDEX"
    assert default_correlation_group(chf) == "FX_CHF"
    assert default_correlation_group(aud) == "FX_ANTIPODEAN"
    assert default_correlation_group(eurgbp) == "FX_EUR_GBP"
