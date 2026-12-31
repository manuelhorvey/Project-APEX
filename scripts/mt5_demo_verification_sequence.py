"""Single-pass demo verification sequence used by the committed driver.

Sends at most one entry. It never retries a broker write. A failure is
recorded and the sequence stops. Cleanup of an open test position is a
separate reduce-only close, attempted once, and only for the ticket opened
by this run.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path

from apex.brokers.profiles import JsonBrokerProfileLoader
from apex.config import ExecutionSafetyConfig
from apex.domain import (
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    RiskDecision,
    Side,
)
from apex.execution import (
    DefaultOrderManagementSystem,
    ExecutionInterlock,
    Mt5DemoAdapterConfig,
    Mt5DemoBrokerAdapter,
    Mt5DemoWriteBridgeClient,
    RiskDecisionVerifier,
)
from apex.execution.order_audit import OrderAuditLog
from apex.portfolio.interfaces import PortfolioState
from apex.reconciliation import DefaultReconciler
from apex.risk import FileKillSwitch, IndependentRiskAuthority
from apex.runtime import DemoExecutionCoordinator
from apex.scalping.agents import charter_risk_limits
from apex.trade_management import (
    BrokerSpecView,
    EmergencyAction,
    EmergencyConfig,
    EmergencyProtectionController,
    ManagedPosition,
    PositionMgmtState,
    ProtectionStatus,
    ProtectionVerifierAdapter,
)

LOGIN = 436921728
STRATEGY = "demo-micro-test"
ENTRY_INTENT_ID = "demo-micro-btcusd-entry-1"


def _num(value: object) -> float:
    """Convert a broker numeric field to float."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        msg = f"expected numeric broker field, got {value!r}"
        raise TypeError(msg)
    return float(value)


def _plain(value: object) -> object:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)
        }
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def run_verification_sequence(
    *,
    client: Mt5DemoWriteBridgeClient,
    audit: OrderAuditLog,
    run_id: str,
    owner_ref: str,
    signing_key: bytes | None = None,
    kill_switch_path: Path | None = None,
    entry_intent_id: str = ENTRY_INTENT_ID,
) -> dict[str, object]:
    """Execute items 8, 9 and 10 once. Never retries a failed broker write."""
    key = signing_key
    if key is None:
        import os

        key = os.environ["APEX_RISK_SIGNING_KEY"].encode("utf-8")
    ks_path = kill_switch_path or Path(
        "/workspace/apex-demo-test-evidence/verification-runs/kill-switch.json"
    )
    ks = FileKillSwitch(ks_path)
    authority = IndependentRiskAuthority(
        limits=charter_risk_limits(),
        broker_profile=JsonBrokerProfileLoader().load("exness-pro"),
        kill_switch=ks,
        signing_key=key,
    )
    interlock = ExecutionInterlock(
        ExecutionSafetyConfig(
            live_broker_enabled=True,
            owner_authorization_ref=owner_ref,
        ),
        has_non_readonly_credentials=True,
    )
    adapter = Mt5DemoBrokerAdapter(
        interlock,
        bridge=client,
        config=Mt5DemoAdapterConfig(allowed_logins=frozenset({LOGIN})),
        audit_log=audit,
    )
    oms = DefaultOrderManagementSystem(
        adapter,
        RiskDecisionVerifier(key),
        audit_log=audit,
    )
    reconciler = DefaultReconciler(kill_switch=ks)
    coord = DemoExecutionCoordinator(
        oms=oms,
        adapter=adapter,
        reconciler=reconciler,
        kill_switch=ks,
        audit_log=audit,
    )
    steps: list[dict[str, object]] = []

    def record(step: str, **data: object) -> None:
        payload = {"step": step, **data}
        steps.append(payload)
        audit.append("DRIVER_STEP", payload, source="verification_driver")

    tick = client.symbol_info_tick("BTCUSD")
    if tick is None:
        raise RuntimeError("BTCUSD tick unavailable")
    ask = _num(tick["ask"])
    sl0 = round(ask - 40.0, 2)
    tp0 = round(ask + 100.0, 2)
    intent = OrderIntent(
        intent_id=entry_intent_id,
        strategy_id=STRATEGY,
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=ask,
        stop_price=sl0,
        target_price=tp0,
        risk_usd=0.40,
        created_at=datetime.now(UTC),
    )
    account = client.account_info() or {}
    equity = _num(account.get("equity", 0.0))
    portfolio = PortfolioState(
        timestamp=datetime.now(UTC),
        equity_usd=equity,
        peak_equity_usd=max(equity, _num(account.get("balance", equity))),
        open_positions=(),
    )
    decision = authority.evaluate(intent, portfolio)
    record("risk_decision", intent=intent, decision=decision)
    if str(decision.verdict.value).upper() != "APPROVED":
        record("ABORT", reason="entry not approved")
        return {"run_id": run_id, "steps": _plain(steps), "entry_sent": False}

    probe = Order(
        order_id="probe-demo-micro-btcusd-entry-1",
        intent_id=intent.intent_id,
        risk_decision_id=decision.decision_id,
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        status=OrderStatus.PENDING,
        created_at=datetime.now(UTC),
        stop_price=sl0,
        target_price=tp0,
        strategy_id=STRATEGY,
    )
    check = adapter.check_order(probe, intent=intent, decision=decision)
    record("order_check", result=check)
    if _num(check.get("retcode", -1)) != 0:
        record("ABORT", reason="order_check failed; no order sent")
        return {"run_id": run_id, "steps": _plain(steps), "entry_sent": False}

    # One entry only. The caller already persisted ENTRY_ATTEMPTED.
    order = coord.submit_entry(intent, decision)
    record("stepA_submit_entry", order=order)
    ticket = order.broker_order_id
    positions = adapter.fetch_open_positions()
    record(
        "stepA_post_submit",
        fills=adapter.fetch_fills(order.order_id),
        positions=positions,
    )
    if str(order.status.value).upper() != "FILLED" or not ticket or len(positions) != 1:
        record("STOP", reason="entry not confirmed filled; no retry")
        return {
            "run_id": run_id,
            "steps": _plain(steps),
            "entry_sent": True,
            "ticket": ticket,
        }

    managed = ManagedPosition(
        position_id=ticket,
        strategy_id=STRATEGY,
        symbol="BTCUSD",
        side=Side.LONG,
        initial_lots=0.01,
        confirmed_lots=0.01,
        entry_price=positions[0].entry_price,
        initial_stop=sl0,
        initial_target=tp0,
        confirmed_stop=None,
        confirmed_target=None,
        best_extreme=positions[0].entry_price,
        best_close=positions[0].entry_price,
        mfe_r=0.0,
        mae_r=0.0,
        bars_held=0,
        partials_done=0,
        accrued_cost_price=0.0,
        state=PositionMgmtState.PENDING_PROTECTION,
        protection=ProtectionStatus.UNVERIFIED,
        opened_at=positions[0].opened_at,
    )
    spec = BrokerSpecView(
        tick_size=0.01,
        digits=2,
        stops_level_price=0.0,
        freeze_level_price=0.0,
        min_lot=0.01,
        lot_step=0.01,
    )
    recon = coord.reconcile_and_verify_protection(
        managed_positions={ticket: managed},
        specs_by_symbol={"BTCUSD": spec},
        default_spec=spec,
        local_equity_usd=equity,
    )
    record(
        "stepA_reconcile",
        is_clean=recon.reconciliation.report.is_clean,
        action=recon.reconciliation.action,
    )

    snap = client.positions_get(ticket=int(ticket))
    broker_sl = _num(snap[0]["sl"]) if snap else sl0
    new_sl = round(broker_sl + 5.0, 2)
    mod_intent = OrderIntent(
        intent_id="demo-micro-btcusd-modify-sl-1",
        strategy_id=STRATEGY,
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=positions[0].entry_price,
        stop_price=new_sl,
        target_price=tp0,
        risk_usd=0.01 * max(positions[0].entry_price - new_sl, 0.0),
        created_at=datetime.now(UTC),
    )
    mod_decision = authority.evaluate(mod_intent, portfolio)
    record("stepB_modify_decision", decision=mod_decision)
    if str(mod_decision.verdict.value).upper() == "APPROVED":
        modified = coord.modify_protection(
            ticket,
            stop_price=new_sl,
            target_price=tp0,
            intent=mod_intent,
            decision=mod_decision,
        )
        record(
            "stepB_modify",
            returned=modified,
            snapshot=client.positions_get(ticket=int(ticket)),
        )

    class SimulatedUnprotectedVerifier(ProtectionVerifierAdapter):
        def verify_portfolio(
            self,
            local_positions: object,
            broker_positions: object,
            **kw: object,
        ) -> dict[str, ProtectionStatus]:
            del broker_positions, kw
            if not isinstance(local_positions, dict):
                return {}
            return {str(pid): ProtectionStatus.UNPROTECTED for pid in local_positions}

    def auth_factory(
        mpos: ManagedPosition,
        action: EmergencyAction,
        target_sl: float,
    ) -> tuple[OrderIntent, RiskDecision]:
        is_flatten = action is EmergencyAction.FLATTEN_AND_HALT
        side = (
            (Side.SHORT if mpos.side is Side.LONG else Side.LONG)
            if is_flatten
            else mpos.side
        )
        px = client.symbol_info_tick("BTCUSD")
        close_intent = OrderIntent(
            intent_id=f"demo-micro-emg-{action.value}-{mpos.position_id}",
            strategy_id=STRATEGY,
            symbol=mpos.symbol,
            side=side,
            order_type=OrderType.MARKET,
            lots=mpos.confirmed_lots,
            entry_price=_num((px or {}).get("bid")),
            stop_price=target_sl if target_sl > 0 else mpos.initial_stop,
            target_price=None if is_flatten else mpos.initial_target,
            risk_usd=0.0,
            created_at=datetime.now(UTC),
            reduce_only=is_flatten,
            reduce_position_id=mpos.position_id if is_flatten else "",
        )
        open_positions = adapter.fetch_open_positions()
        close_portfolio = PortfolioState(
            timestamp=datetime.now(UTC),
            equity_usd=equity,
            peak_equity_usd=equity,
            open_positions=tuple(open_positions),
        )
        close_decision = authority.evaluate(close_intent, close_portfolio)
        record(
            "emergency_auth",
            action=action,
            intent=close_intent,
            decision=close_decision,
        )
        return close_intent, close_decision

    # Item 10 rerun: engage the halt BEFORE the emergency flatten so the
    # reduce-only close is evaluated while the kill switch is already halted.
    ks.halt_all(
        f"Verification rerun {run_id}: halt before emergency flatten of {ticket}"
    )
    record(
        "stepC_halt_before_flatten",
        kill_switch=ks.status(),
        positions=client.positions_get(),
    )

    emergency = DemoExecutionCoordinator(
        oms=oms,
        adapter=adapter,
        reconciler=reconciler,
        kill_switch=ks,
        protection_verifier=SimulatedUnprotectedVerifier(),
        emergency_controller=EmergencyProtectionController(
            config=EmergencyConfig(max_replace_attempts=0)
        ),
        audit_log=audit,
    )
    current = adapter.fetch_open_positions()
    managed_c = dataclasses.replace(
        managed,
        confirmed_stop=current[0].stop_price if current else None,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
    )
    result_c = emergency.reconcile_and_verify_protection(
        managed_positions={ticket: managed_c},
        specs_by_symbol={"BTCUSD": spec},
        default_spec=spec,
        local_equity_usd=equity,
        emergency_auth_factory=auth_factory,
    )
    record(
        "stepC_emergency",
        actions=result_c.emergency_actions,
        halted=result_c.halted_new_entries,
        positions=client.positions_get(),
        adapter_positions=adapter.fetch_open_positions(),
        kill_switch=ks.status(),
    )

    follow = OrderIntent(
        intent_id=f"{entry_intent_id}-followup-blocked",
        strategy_id=STRATEGY,
        symbol="BTCUSD",
        side=Side.LONG,
        order_type=OrderType.MARKET,
        lots=0.01,
        entry_price=ask,
        stop_price=sl0,
        target_price=tp0,
        risk_usd=0.40,
        created_at=datetime.now(UTC),
    )
    follow_decision = authority.evaluate(follow, portfolio)
    record("stepC_followup_decision", decision=follow_decision)

    from apex.execution.order_audit import (
        reconstruct_open_positions,
        reconstruct_origins,
    )

    records = audit.read()
    verification = audit.verify()
    record(
        "audit_reconciliation",
        audit_ok=verification.ok,
        audit_records=verification.records,
        audit_error=verification.error,
        reconstructed_open=reconstruct_open_positions(records),
        origins=reconstruct_origins(records),
        bridge_positions=client.positions_get(),
        adapter_positions=adapter.fetch_open_positions(),
    )
    return {
        "run_id": run_id,
        "entry_intent_id": entry_intent_id,
        "steps": _plain(steps),
        "entry_sent": True,
        "ticket": ticket,
    }
