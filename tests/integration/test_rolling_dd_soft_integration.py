"""Integration tests for hard rolling drawdown halts and ledger telemetry."""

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
    RiskVerdict,
    Side,
)
from apex.monitoring.ledger import HashChainedLedgerStore, read_ledger_records
from apex.portfolio import PortfolioState
from apex.risk import (
    ExtendedRiskLimits,
    FileKillSwitch,
    FileRiskStateStore,
    IndependentRiskAuthority,
    RiskReasonCode,
)

T0 = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)


def _profile() -> BrokerProfile:
    eur = Instrument("EURUSD", AssetClass.FX, "EUR", "USD", 0.0001, 1000.0, 0.01, 0.01)
    return BrokerProfile(
        profile_id="exness-cent-soft-dd-int",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={"EURUSD": SymbolSpec("EURUSD", "EURUSDc", eur, 1.0, 0.0, 20)},
    )


def _intent(ts: datetime, intent_id: str, lots: float = 10.0) -> OrderIntent:
    return OrderIntent(
        intent_id=intent_id,
        strategy_id="T09",
        symbol="EURUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=lots,
        entry_price=1.10,
        stop_price=1.098,
        target_price=1.105,
        risk_usd=5.0,
        created_at=ts,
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
        state_store=FileRiskStateStore(tmp_path / "risk_state.json"),
        extended_limits=ExtendedRiskLimits(
            include_costs_in_risk_budget=False,
            max_currency_risk_pct=10.0,
            max_correlated_risk_pct=10.0,
            max_margin_utilization_pct=100.0,
            max_effective_leverage=100.0,
        ),
        clock=lambda: T0,
    )


def _ledger_payload(
    decision_reasons: tuple[str, ...],
    approved_lots: float,
    multiplier: float,
) -> dict[str, object]:
    return {
        "verdict": "APPROVED" if approved_lots > 0.0 else "HALTED",
        "approved_lots": approved_lots,
        "reasons": list(decision_reasons),
        "rolling_risk_multiplier": multiplier,
    }


@pytest.mark.integration
def test_restart_preserves_hard_halt_until_recovery(tmp_path: Path) -> None:
    auth1 = _authority(tmp_path)
    assert auth1.evaluate(
        _intent(T0, "i0"), PortfolioState(T0, 500.0, 500.0)
    ).approved_lots == pytest.approx(2.5)

    t_breach = T0 + timedelta(days=2)
    first = auth1.evaluate(
        _intent(t_breach, "i1"), PortfolioState(t_breach, 479.0, 500.0)
    )
    assert first.verdict is RiskVerdict.HALTED
    assert first.reasons == (RiskReasonCode.ROLLING_5D_DD_HALT.value,)
    assert first.approved_lots == 0.0

    t_next = T0 + timedelta(days=3)
    auth2 = _authority(tmp_path)
    persisted = auth2.evaluate(
        _intent(t_next, "i2"), PortfolioState(t_next, 479.0, 500.0)
    )
    assert persisted.verdict is RiskVerdict.HALTED
    assert persisted.reasons == (RiskReasonCode.ROLLING_5D_DD_HALT.value,)
    assert persisted.approved_lots == 0.0

    recovered = auth2.evaluate(
        _intent(t_next + timedelta(hours=1), "i3"),
        PortfolioState(t_next + timedelta(hours=1), 500.0, 500.0),
    )
    assert recovered.is_approved is True
    assert recovered.approved_lots == pytest.approx(2.5)


@pytest.mark.integration
def test_20d_hard_halt_after_5d_peak_rolls_out(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    auth.evaluate(_intent(T0, "p0"), PortfolioState(T0, 500.0, 500.0))

    t_20d = T0 + timedelta(days=6)
    halted = auth.evaluate(_intent(t_20d, "p1"), PortfolioState(t_20d, 469.0, 500.0))
    assert halted.verdict is RiskVerdict.HALTED
    assert halted.reasons == (RiskReasonCode.ROLLING_20D_DD_HALT.value,)
    assert halted.approved_lots == 0.0

    restarted = _authority(tmp_path)
    t_end = T0 + timedelta(days=22)
    released = restarted.evaluate(
        _intent(t_end, "p2"), PortfolioState(t_end, 469.0, 500.0)
    )
    assert released.is_approved is True


@pytest.mark.integration
def test_ledger_records_hard_halt(tmp_path: Path) -> None:
    auth = _authority(tmp_path)
    auth.evaluate(_intent(T0, "l0"), PortfolioState(T0, 500.0, 500.0))
    t_breach = T0 + timedelta(days=2)
    decision = auth.evaluate(
        _intent(t_breach, "l1"), PortfolioState(t_breach, 470.0, 500.0)
    )
    assert decision.verdict is RiskVerdict.HALTED

    ledger = HashChainedLedgerStore(tmp_path / "BOOK.jsonl")
    ledger.write_header({"book_id": "BOOK"})
    halted = decision.verdict is RiskVerdict.HALTED
    ledger.append_record(
        "decision",
        _ledger_payload(
            decision.reasons, decision.approved_lots, 0.0 if halted else 1.0
        ),
    )
    records = read_ledger_records(tmp_path / "BOOK.jsonl")
    decision_records = [r for r in records if r.get("record_type") == "decision"]
    assert len(decision_records) == 1
    recorded = decision_records[0]
    assert recorded["rolling_risk_multiplier"] == pytest.approx(0.0)
    assert recorded["verdict"] == "HALTED"
    assert RiskReasonCode.ROLLING_20D_DD_HALT.value in recorded["reasons"]
    assert recorded["approved_lots"] == pytest.approx(0.0)
    assert ledger.verify_chain() is True


@pytest.mark.integration
def test_window_rollout_releases_5d_halt_after_restart(tmp_path: Path) -> None:
    auth1 = _authority(tmp_path)
    auth1.evaluate(_intent(T0, "r0"), PortfolioState(T0, 500.0, 500.0))
    t_breach = T0 + timedelta(days=2)
    breach = auth1.evaluate(
        _intent(t_breach, "r1"), PortfolioState(t_breach, 475.0, 500.0)
    )
    assert breach.verdict is RiskVerdict.HALTED

    t_roll = T0 + timedelta(days=8)
    auth2 = _authority(tmp_path)
    released = auth2.evaluate(
        _intent(t_roll, "r2"), PortfolioState(t_roll, 475.0, 500.0)
    )
    assert released.is_approved is True
    # 5% drawdown: 5d peak has rolled out; 20d drawdown remains below 6%.
    # $475 * 1% / 0.0020 = 2.375 -> 2.37 lots
    assert released.approved_lots == pytest.approx(2.37)
    assert RiskReasonCode.ROLLING_5D_DD_HALT.value not in released.reasons
    assert RiskReasonCode.ROLLING_20D_DD_HALT.value not in released.reasons
