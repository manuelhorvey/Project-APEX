"""Unit tests for soft-only rolling drawdown risk scaling."""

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
    Side,
)
from apex.portfolio import PortfolioState
from apex.risk import (
    ExtendedRiskLimits,
    FileKillSwitch,
    IndependentRiskAuthority,
    RiskReasonCode,
    RollingDrawdownBreaker,
    RollingDrawdownWindow,
    rolling_throttle_reason_code,
)

T0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)


def _windows() -> tuple[RollingDrawdownWindow, RollingDrawdownWindow]:
    return (RollingDrawdownWindow(5, 0.06), RollingDrawdownWindow(20, 0.08))


def _profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-soft-dd",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={"EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20)},
    )


def _intent(
    *,
    ts: datetime,
    lots: float = 10.0,
    side: Side = Side.LONG,
    intent_id: str = "soft-1",
) -> OrderIntent:
    stop = 1.0980 if side is Side.LONG else 1.1020
    target = 1.1050 if side is Side.LONG else 1.0950
    return OrderIntent(
        intent_id=intent_id,
        strategy_id="T09",
        symbol="EURUSD",
        side=side,
        order_type=OrderType.MARKET,
        lots=lots,
        entry_price=1.1000,
        stop_price=stop,
        target_price=target,
        risk_usd=5.0,
        created_at=ts,
        correlation_id="corr-soft",
    )


def _authority(
    tmp_path: Path,
    *,
    limits: RiskLimitsConfig | None = None,
) -> IndependentRiskAuthority:
    return IndependentRiskAuthority(
        limits=limits if limits is not None else RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json", clock=lambda: T0),
        extended_limits=ExtendedRiskLimits(
            include_costs_in_risk_budget=False,
            max_currency_risk_pct=10.0,
            max_correlated_risk_pct=10.0,
            max_margin_utilization_pct=100.0,
            max_effective_leverage=100.0,
        ),
        clock=lambda: T0,
    )


@pytest.mark.unit
def test_soft_defaults_and_reason_mapping() -> None:
    limits = RiskLimitsConfig()
    assert limits.rolling_5d_drawdown_halt_pct == 6.0
    assert limits.rolling_20d_drawdown_halt_pct == 8.0
    assert limits.rolling_drawdown_action == "soft"
    assert limits.rolling_drawdown_soft_risk_multiplier == 0.5
    assert limits.daily_drawdown_halt_pct == 2.5

    assert (
        rolling_throttle_reason_code(RollingDrawdownWindow(5, 0.06))
        is RiskReasonCode.ROLLING_5D_DD_THROTTLE
    )
    assert (
        rolling_throttle_reason_code(RollingDrawdownWindow(20, 0.08))
        is RiskReasonCode.ROLLING_20D_DD_THROTTLE
    )
    assert (
        rolling_throttle_reason_code(RollingDrawdownWindow(10, 0.05))
        is RiskReasonCode.ROLLING_DD_THROTTLE
    )

    with pytest.raises(ValueError, match="soft_risk_multiplier"):
        RollingDrawdownBreaker(soft_risk_multiplier=0.0)
    with pytest.raises(ValueError, match="action"):
        RollingDrawdownBreaker(action="halt")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="rolling_drawdown_action"):
        ExtendedRiskLimits(rolling_drawdown_action="halt")
    with pytest.raises(ValueError, match="rolling_drawdown_soft_risk_multiplier"):
        ExtendedRiskLimits(rolling_drawdown_soft_risk_multiplier=1.5)


@pytest.mark.unit
def test_soft_5d_6pct_activates_half_risk_without_halt() -> None:
    rb = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    halted, window = rb.update(T0, 500.0)
    assert halted is False
    assert window is None
    assert rb.risk_multiplier == 1.0

    halted, window = rb.update(T0 + timedelta(days=2), 470.0)
    assert halted is False
    assert window is not None
    assert window.days == 5
    assert rb.throttled is True
    assert rb.halted is False
    assert rb.risk_multiplier == pytest.approx(0.5)
    assert rb.drawdowns[5] == pytest.approx(0.06)


@pytest.mark.unit
def test_soft_20d_8pct_activates_half_risk_without_halt() -> None:
    rb = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    rb.update(T0, 500.0)
    # Day 6: 5d window no longer contains the day-0 peak; 20d still does.
    halted, window = rb.update(T0 + timedelta(days=6), 460.0)
    assert halted is False
    assert window is not None
    assert window.days == 20
    assert rb.drawdowns[5] == pytest.approx(0.0)
    assert rb.drawdowns[20] == pytest.approx(0.08)
    assert rb.risk_multiplier == pytest.approx(0.5)
    assert rb.breached == (RollingDrawdownWindow(20, 0.08),)


@pytest.mark.unit
def test_soft_scale_does_not_stack_when_both_windows_breach() -> None:
    rb = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    rb.update(T0, 500.0)
    halted, window = rb.update(T0 + timedelta(days=2), 460.0)
    assert halted is False
    assert window is not None
    assert {w.days for w in rb.breached} == {5, 20}
    assert rb.risk_multiplier == pytest.approx(0.5)


@pytest.mark.unit
def test_soft_scale_resets_on_recovery_and_window_rollout() -> None:
    rb = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    rb.update(T0, 500.0)
    rb.update(T0 + timedelta(days=2), 470.0)
    assert rb.risk_multiplier == pytest.approx(0.5)

    halted, window = rb.update(T0 + timedelta(days=3), 500.0)
    assert halted is False
    assert window is None
    assert rb.throttled is False
    assert rb.risk_multiplier == 1.0

    rb_roll = RollingDrawdownBreaker(windows=_windows(), enabled=True)
    rb_roll.update(T0, 500.0)
    rb_roll.update(T0 + timedelta(days=2), 470.0)
    assert rb_roll.risk_multiplier == pytest.approx(0.5)
    halted, window = rb_roll.update(T0 + timedelta(days=8), 470.0)
    assert halted is False
    assert window is None
    assert rb_roll.risk_multiplier == 1.0
    assert rb_roll.drawdowns[5] == pytest.approx(0.0)


@pytest.mark.unit
def test_hard_halt_mode_still_blocks_on_breach() -> None:
    rb = RollingDrawdownBreaker(
        windows=(RollingDrawdownWindow(5, 0.04), RollingDrawdownWindow(20, 0.06)),
        enabled=True,
        action="hard",
    )
    rb.update(T0, 500.0)
    halted, window = rb.update(T0 + timedelta(days=2), 479.0)
    assert halted is True
    assert window is not None
    assert window.days == 5
    assert rb.halted is True
    assert rb.throttled is False
    assert rb.risk_multiplier == 0.0


@pytest.mark.unit
def test_authority_soft_scales_new_entries_and_records_throttle(
    tmp_path: Path,
) -> None:
    auth = _authority(tmp_path)
    first = auth.evaluate(_intent(ts=T0), PortfolioState(T0, 500.0, 500.0))
    assert first.is_approved is True
    assert first.approved_lots == pytest.approx(2.5)
    assert first.reasons == (RiskReasonCode.APPROVED_RESIZED.value,)

    t_5d = T0 + timedelta(days=2)
    throttled = auth.evaluate(
        _intent(ts=t_5d, intent_id="soft-5d"),
        PortfolioState(t_5d, 470.0, 500.0),
    )
    assert throttled.is_approved is True
    assert throttled.verdict is RiskVerdict.APPROVED
    # $470 * 1% * 0.5 / 0.0020 = 1.175 -> 1.17 lots
    assert throttled.approved_lots == pytest.approx(1.17)
    assert RiskReasonCode.APPROVED_RESIZED.value in throttled.reasons
    assert RiskReasonCode.ROLLING_5D_DD_THROTTLE.value in throttled.reasons
    gauges = auth.metrics.snapshot()["gauges"]
    assert isinstance(gauges, dict)
    assert gauges["risk.rolling_risk_multiplier"] == pytest.approx(0.5)


@pytest.mark.unit
def test_authority_daily_2_5pct_ceiling_still_hard_halts(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    auth.evaluate(_intent(ts=T0), PortfolioState(T0, 500.0, 500.0))
    t_same_day = T0 + timedelta(hours=1)
    halted = auth.evaluate(
        _intent(ts=t_same_day, intent_id="daily"),
        PortfolioState(t_same_day, 487.0, 500.0),
    )
    assert halted.verdict is RiskVerdict.HALTED
    assert halted.reasons == (RiskReasonCode.DAILY_DD_HALT.value,)
    assert halted.approved_lots == 0.0


@pytest.mark.unit
def test_authority_hard_halt_mode_opt_in(tmp_path: Path) -> None:
    auth = _authority(
        tmp_path,
        limits=RiskLimitsConfig(
            rolling_5d_drawdown_halt_pct=4.0,
            rolling_20d_drawdown_halt_pct=6.0,
            rolling_drawdown_action="hard",
        ),
    )
    auth.evaluate(_intent(ts=T0), PortfolioState(T0, 500.0, 500.0))
    t_breach = T0 + timedelta(days=2)
    halted = auth.evaluate(
        _intent(ts=t_breach, intent_id="hard"),
        PortfolioState(t_breach, 479.0, 500.0),
    )
    # New trading day resets the daily tracker; 4.2% still hard-halts at 5d 4%.
    assert halted.verdict is RiskVerdict.HALTED
    assert halted.reasons == (RiskReasonCode.ROLLING_5D_DD_HALT.value,)
    t_next = T0 + timedelta(days=3)
    rolling_halt = auth.evaluate(
        _intent(ts=t_next, intent_id="hard-next"),
        PortfolioState(t_next, 479.0, 500.0),
    )
    assert rolling_halt.verdict is RiskVerdict.HALTED
    assert rolling_halt.reasons == (RiskReasonCode.ROLLING_5D_DD_HALT.value,)


@pytest.mark.unit
def test_soft_scale_does_not_mutate_open_positions_or_block_closes(
    tmp_path: Path,
) -> None:
    auth = _authority(tmp_path)
    open_pos = Position(
        position_id="pos-1",
        strategy_id="T09",
        symbol="EURUSD",
        side=Side.LONG,
        lots=1.0,
        entry_price=1.1000,
        opened_at=T0,
        stop_price=1.0980,
    )
    auth.evaluate(_intent(ts=T0, lots=1.0), PortfolioState(T0, 500.0, 500.0))
    t_5d = T0 + timedelta(days=2)
    close = auth.evaluate(
        _intent(ts=t_5d, lots=1.0, side=Side.SHORT, intent_id="close-1"),
        PortfolioState(t_5d, 470.0, 500.0, open_positions=(open_pos,)),
    )
    assert close.is_approved is True
    assert close.approved_lots == pytest.approx(1.0)
    assert close.reasons == (RiskReasonCode.APPROVED.value,)
    assert open_pos.lots == pytest.approx(1.0)
