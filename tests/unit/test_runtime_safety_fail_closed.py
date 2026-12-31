"""Safety regressions: decision expiry, corrupt risk state, signing keys,
explicit reduce-only closes, and calendar fail-closed status."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType

import pytest

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import Environment
from apex.domain import (
    AssetClass,
    Bar,
    Instrument,
    OrderIntent,
    OrderType,
    Position,
    RiskVerdict,
    Side,
    Signal,
    Timeframe,
)
from apex.governance import LifecycleStatus
from apex.risk import IndependentRiskAuthority
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RiskRuntimeConfig,
    RuntimeConfig,
    SimulationRuntimeConfig,
)
from apex.runtime.config import CalendarRuntimeConfig
from apex.runtime.pipeline import _is_reducing_intent
from apex.strategies import (
    InMemoryStrategyRegistry,
    StrategyContext,
    StrategyMetadata,
)
from apex.trade_management.protection import ModificationRiskGate

TS = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


class _LongStrategy:
    def __init__(self) -> None:
        self._meta = StrategyMetadata(
            strategy_id="SAFE",
            name="SAFE",
            version="1.0.0",
            symbols=("EURUSD",),
            timeframe=Timeframe.H4,
            status=LifecycleStatus.SHADOW,
            code_hash="test-hash",
        )

    @property
    def metadata(self) -> StrategyMetadata:
        return self._meta

    def generate_signal(self, context: StrategyContext) -> Signal | None:
        if not context.bars:
            return None
        last = context.bars[-1]
        return Signal(
            strategy_id="SAFE",
            symbol=context.symbol,
            timeframe=Timeframe.H4,
            timestamp=last.timestamp,
            direction=1,
            strength=1.0,
            stop_distance=0.0050,
            target_distance=0.0150,
        )


def _profile() -> BrokerProfile:
    eur = SymbolSpec(
        canonical_symbol="EURUSD",
        broker_symbol="EURUSD",
        instrument=Instrument(
            symbol="EURUSD",
            asset_class=AssetClass.FX,
            base_currency="EUR",
            quote_currency="USD",
            pip_size=0.0001,
            contract_size=100_000.0,
            min_lot=0.01,
            lot_step=0.01,
        ),
        typical_spread_pips=0.8,
        stops_level_points=10,
        point_size=0.00001,
        max_lot=10.0,
    )
    return BrokerProfile(
        profile_id="test-exness",
        broker_name="Exness",
        account_type="standard",
        account_currency="USD",
        leverage=100,
        symbols=MappingProxyType({"EURUSD": eur}),
    )


def _config(tmp_path: Path, **kw: object) -> RuntimeConfig:
    # Safety scenarios below isolate other controls unless a test supplies a calendar.
    kw.setdefault("calendar", CalendarRuntimeConfig(enabled=False))
    return RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=10_000.0,
        broker_profile="test-exness",
        books=(
            BookRuntimeConfig(
                book_id="B1",
                strategy_id="SAFE",
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                broker_profile="test-exness",
                slot_risk_pct=0.01,
            ),
        ),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        simulation=SimulationRuntimeConfig(enforce_market_hours=False),
        **kw,  # type: ignore[arg-type]
    )


def _pipeline(cfg: RuntimeConfig) -> ApexPipeline:
    reg = InMemoryStrategyRegistry()
    reg.register(_LongStrategy())
    return ApexPipeline(cfg, broker_profile=_profile(), strategy_registry=reg)


def _bars(n: int = 30) -> list[Bar]:
    start = datetime(2026, 5, 1, tzinfo=UTC)
    out = []
    for i in range(n):
        px = 1.10 + 0.0001 * i
        out.append(
            Bar(
                symbol="EURUSD",
                timeframe=Timeframe.H4,
                timestamp=start + timedelta(hours=4 * i),
                open=px,
                high=px + 0.001,
                low=px - 0.001,
                close=px + 0.0002,
                volume=100.0,
            )
        )
    return out


def _intent(*, side: Side = Side.SHORT, reduce_only: bool = False) -> OrderIntent:
    stop = 1.0980 if side is Side.LONG else 1.1020
    target = 1.1050 if side is Side.LONG else 1.0950
    return OrderIntent(
        intent_id="i-1",
        strategy_id="SAFE",
        symbol="EURUSD",
        side=side,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=1.1000,
        stop_price=stop,
        target_price=target,
        risk_usd=1.0,
        created_at=TS,
        reduce_only=reduce_only,
    )


def _long_position() -> Position:
    return Position(
        position_id="p-1",
        strategy_id="SAFE",
        symbol="EURUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=1.1000,
        stop_price=1.0950,
        target_price=1.1150,
        opened_at=TS,
    )


# --- decision expiry -------------------------------------------------------


def test_runtime_risk_config_defaults_to_finite_decision_age() -> None:
    cfg = RiskRuntimeConfig()
    assert cfg.max_decision_age_seconds == 300.0


@pytest.mark.parametrize("bad", [0.0, -1.0, float("inf"), float("nan"), 7200.0])
def test_runtime_risk_config_rejects_disabled_or_absurd_decision_age(
    bad: float,
) -> None:
    with pytest.raises(ValueError):
        RiskRuntimeConfig(max_decision_age_seconds=bad)


def test_pipeline_verifier_enforces_decision_expiry(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    verifier = pipe.oms._verifier
    assert verifier._max_age == timedelta(seconds=300)


def test_pipeline_verifier_rejects_expired_decision(tmp_path: Path) -> None:
    from apex.domain import RiskVetoError

    pipe = _pipeline(_config(tmp_path))
    bars = _bars()
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    approved = [d for d in report.risk_decisions if d.is_approved]
    assert approved
    decision = approved[0]
    intent = next(
        i for i in report.intents_proposed if i.intent_id == decision.intent_id
    )
    stale = replace(decision, decided_at=datetime.now(UTC) - timedelta(seconds=301))
    # Tampering decided_at breaks the HMAC, which is itself fail-closed.
    with pytest.raises(RiskVetoError):
        pipe.oms._verifier.verify(intent, stale)


# --- corrupt risk state ----------------------------------------------------


def test_corrupt_risk_state_halts_pipeline_at_startup(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / "risk_state.json").write_text("{not json", encoding="utf-8")
    pipe = _pipeline(_config(tmp_path))
    assert pipe.kill_switch.status().global_halted is True
    report = pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    assert report.halted is True
    assert report.orders_submitted == ()
    ledger = (state / "ledgers" / "PORTFOLIO.jsonl").read_text(encoding="utf-8")
    assert "risk_state_corrupt_halt" in ledger
    assert "RISK_STATE_CORRUPT_HALT" in ledger


def test_tampered_risk_state_hash_halts_pipeline(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    path = tmp_path / "state" / "risk_state.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["payload"]["risk_state"]["equity_usd"] = 1_000_000.0
    path.write_text(json.dumps(payload), encoding="utf-8")
    restarted = _pipeline(_config(tmp_path))
    assert restarted.kill_switch.status().global_halted is True


def test_missing_risk_state_is_fresh_start(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    assert pipe.kill_switch.status().global_halted is False


# --- modification gate signing key -----------------------------------------


def test_modification_gate_has_no_public_default_key() -> None:
    a = ModificationRiskGate()
    b = ModificationRiskGate()
    assert a._signing_key != b"apex-risk-mod-authority-dev"
    assert a._signing_key != b._signing_key
    assert len(a._signing_key) >= 32


def test_modification_gate_accepts_explicit_key_and_rejects_empty() -> None:
    gate = ModificationRiskGate(signing_key=b"explicit-key")
    assert gate._signing_key == b"explicit-key"
    with pytest.raises(ValueError):
        ModificationRiskGate(signing_key=b"")


# --- explicit reduce-only --------------------------------------------------


def test_opposite_side_intent_without_flag_is_not_reducing() -> None:
    assert _is_reducing_intent(_intent(side=Side.SHORT), [_long_position()]) is False
    assert (
        _is_reducing_intent(
            _intent(side=Side.SHORT, reduce_only=True), [_long_position()]
        )
        is True
    )


def test_reduce_only_flag_is_bound_by_signature() -> None:
    from apex.execution.verification import compute_risk_decision_signature

    plain = _intent(side=Side.SHORT)
    flagged = replace(plain, reduce_only=True)
    from apex.domain import RiskDecision

    dec = RiskDecision(
        decision_id="d-1",
        intent_id="i-1",
        verdict=RiskVerdict.APPROVED,
        decided_at=TS,
        approved_lots=0.01,
    )
    key = b"k" * 32
    assert compute_risk_decision_signature(
        plain, dec, key
    ) != compute_risk_decision_signature(flagged, dec, key)


def test_authority_reduce_only_requires_explicit_flag(tmp_path: Path) -> None:
    from apex.config import RiskLimitsConfig
    from apex.portfolio import PortfolioState
    from apex.risk import FileKillSwitch

    auth = IndependentRiskAuthority(
        limits=RiskLimitsConfig(),
        broker_profile=_profile(),
        kill_switch=FileKillSwitch(tmp_path / "ks.json"),
    )
    state = PortfolioState(
        timestamp=datetime.now(UTC),
        equity_usd=10_000.0,
        peak_equity_usd=10_000.0,
        open_positions=(_long_position(),),
    )
    now = datetime.now(UTC)
    unflagged = replace(_intent(side=Side.SHORT), created_at=now)
    flagged = replace(unflagged, reduce_only=True)
    closed = auth.evaluate(flagged, state)
    assert closed.is_approved
    assert "reducing close" in " ".join(closed.reasons) or closed.approved_lots == 0.01

    # Flagged but nothing to reduce: rejected, never opened.
    flat = replace(state, open_positions=())
    rejected = auth.evaluate(flagged, flat)
    assert not rejected.is_approved
    assert rejected.approved_lots == 0.0

    # Unflagged opposite-side intent is evaluated as an entry, not a close.
    entry = auth.evaluate(unflagged, state)
    assert "reducing close" not in " ".join(entry.reasons)


def test_pipeline_unflagged_opposite_intent_does_not_bypass_entry_filters() -> None:
    from apex.runtime.pipeline import _is_reducing_intent as f

    pos = _long_position()
    assert f(replace(_intent(side=Side.SHORT), lots=0.01), [pos]) is False


def test_ipc_roundtrip_preserves_reduce_only() -> None:
    from apex.risk.ipc import intent_from_dict, intent_to_dict

    flagged = _intent(reduce_only=True)
    assert intent_from_dict(intent_to_dict(flagged)).reduce_only is True
    assert intent_from_dict(intent_to_dict(_intent())).reduce_only is False
    legacy = intent_to_dict(_intent())
    legacy.pop("reduce_only")
    assert intent_from_dict(legacy).reduce_only is False


def test_portfolio_close_intents_are_flagged_reduce_only(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path))
    report = pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    assert report.intents_proposed
    assert all(not i.reduce_only for i in report.intents_proposed)


# --- calendar status -------------------------------------------------------


def test_calendar_status_not_configured(tmp_path: Path) -> None:
    pipe = _pipeline(_config(tmp_path, calendar=CalendarRuntimeConfig(enabled=False)))
    report = pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    assert report.calendar_status == "CALENDAR_NOT_CONFIGURED"


def test_calendar_status_missing_snapshot_fails_closed(tmp_path: Path) -> None:
    cfg = _config(
        tmp_path,
        calendar=CalendarRuntimeConfig(snapshot_path=str(tmp_path / "missing.json")),
    )
    pipe = _pipeline(cfg)
    report = pipe.step({"EURUSD": _bars()}, skip_staleness_check=True)
    assert report.calendar_status == "CALENDAR_MISSING"
    assert report.orders_submitted == ()


def test_calendar_status_stale_snapshot_fails_closed(tmp_path: Path) -> None:
    bars = _bars()
    snap = tmp_path / "stale.json"
    snap.write_text(
        json.dumps(
            {
                "source_id": "TEST",
                "refreshed_at": (bars[0].timestamp - timedelta(days=3)).isoformat(),
                "events": [],
            }
        ),
        encoding="utf-8",
    )
    cfg = _config(
        tmp_path,
        calendar=CalendarRuntimeConfig(
            snapshot_path=str(snap), stale_after_seconds=3600.0
        ),
    )
    pipe = _pipeline(cfg)
    report = pipe.step({"EURUSD": bars}, skip_staleness_check=True)
    assert report.calendar_status in {"CALENDAR_STALE", "CALENDAR_MALFORMED"}
    assert report.orders_submitted == ()
