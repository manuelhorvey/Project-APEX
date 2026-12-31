"""One-time MT5 DEMO micro-order verification driver (runbook mt5-demo-micro-order-verification).

Exactly ONE entry order: BTCUSD BUY 0.01 lot, SL = ask - 40, TP = ask + 100.
No retries of the entry. Every anomaly path re-reads broker state first.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path

from apex.brokers.profiles import JsonBrokerProfileLoader
from apex.config import ExecutionSafetyConfig
from apex.domain import OrderIntent, OrderType, RiskDecision, RiskVetoError, Side
from apex.execution import (
    DefaultOrderManagementSystem,
    ExecutionInterlock,
    Mt5DemoAdapterConfig,
    Mt5DemoBrokerAdapter,
    Mt5DemoWriteBridgeClient,
    RiskDecisionVerifier,
)
from apex.execution.store import verify_audit_chain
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

OUT = Path("/workspace/apex-demo-test-evidence/run")
LOGIN = 436921728
OWNER_REF = "owner-approval-2026-12-31T09:16Z-btcusd-0.01-test"
STRATEGY = "demo-micro-test"
KEY = (OUT / ".signing_key").read_text().strip().encode()

ev: dict = {"started_at_utc": datetime.now(UTC).isoformat(), "steps": [], "owner_authorization_ref": OWNER_REF}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def plain(o):
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return {f.name: plain(getattr(o, f.name)) for f in dataclasses.fields(o)}
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, dict):
        return {str(k): plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [plain(v) for v in o]
    if hasattr(o, "items") and not isinstance(o, (str, bytes)):
        return {str(k): plain(v) for k, v in o.items()}
    return o


def log(step: str, **data) -> None:
    rec = {"t_utc": now_iso(), "step": step, **plain(data)}
    ev["steps"].append(rec)
    (OUT / "evidence.json").write_text(json.dumps(ev, indent=2, default=str))
    print(json.dumps(rec, default=str)[:1500], flush=True)


def deal_time(d):
    return datetime.fromtimestamp(int(d["time"]), UTC).isoformat()


client = Mt5DemoWriteBridgeClient(host="127.0.0.1", port=18813)


def broker_state() -> dict:
    a = client.account_info() or {}
    return {
        "login": a.get("login"),
        "trade_mode": a.get("trade_mode"),
        "balance": a.get("balance"),
        "equity": a.get("equity"),
        "positions": client.positions_get(),
        "orders": client.orders_get(),
    }


def history_since(t0: datetime) -> dict:
    f = int((t0 - timedelta(minutes=5)).timestamp())
    t = int((datetime.now(UTC) + timedelta(minutes=5)).timestamp())
    return {
        "deals": client.history_deals_get(f, t),
        "orders": client.history_orders_get(f, t),
    }


# ---------------- preflight ----------------
pre = broker_state()
term = client.terminal_info() or {}
log("preflight", ping=client.ping(), state=pre, terminal_trade_allowed=term.get("trade_allowed"),
    terminal_connected=term.get("connected"), env_flag=os.environ.get("APEX_DEMO_ORDERS_ENABLED"))
if pre["trade_mode"] != 0 or pre["login"] != LOGIN:
    log("ABORT", reason="account not demo or login mismatch")
    sys.exit(2)
if pre["positions"] or pre["orders"]:
    log("ABORT", reason="account already has positions or pending orders")
    sys.exit(2)
if not term.get("trade_allowed"):
    log("ABORT", reason="AlgoTrading disabled in terminal")
    sys.exit(2)

ks_path = OUT / "demo_test_kill_switch.json"
ks = FileKillSwitch(ks_path)
limits = charter_risk_limits()
log("charter_limits", limits=limits.model_dump())
authority = IndependentRiskAuthority(
    limits=limits,
    broker_profile=JsonBrokerProfileLoader().load("exness-pro"),
    kill_switch=ks,
    signing_key=KEY,
)
interlock = ExecutionInterlock(
    ExecutionSafetyConfig(live_broker_enabled=True, owner_authorization_ref=OWNER_REF),
    has_non_readonly_credentials=True,
)
adapter = Mt5DemoBrokerAdapter(
    interlock, bridge=client, config=Mt5DemoAdapterConfig(allowed_logins=frozenset({LOGIN}))
)
oms = DefaultOrderManagementSystem(adapter, RiskDecisionVerifier(KEY))
reconciler = DefaultReconciler(kill_switch=ks)
coord = DemoExecutionCoordinator(oms=oms, adapter=adapter, reconciler=reconciler, kill_switch=ks)

SPEC = BrokerSpecView(tick_size=0.01, digits=2, stops_level_price=0.0, freeze_level_price=0.0,
                      min_lot=0.01, lot_step=0.01)


def portfolio(positions=()) -> PortfolioState:
    a = client.account_info() or {}
    eq = float(a.get("equity", 0.0))
    return PortfolioState(timestamp=datetime.now(UTC), equity_usd=eq, peak_equity_usd=max(eq, float(a.get("balance", eq))),
                          open_positions=tuple(positions))


def decide(intent: OrderIntent, positions=()) -> RiskDecision:
    d = authority.evaluate(intent, portfolio(positions))
    log("risk_decision", intent=intent, decision=d)
    return d


entry_sent = False
ticket: str | None = None
t_start = datetime.now(UTC)
try:
    # ---------------- Step A: checkpoint 8 ----------------
    tick = client.symbol_info_tick("BTCUSD")
    ask = float(tick["ask"]); bid = float(tick["bid"])
    sl0 = round(ask - 40.0, 2)
    tp0 = round(ask + 100.0, 2)
    equity = float((client.account_info() or {}).get("equity", 0.0))
    risk_usd = 0.01 * 1.0 * 40.0
    log("stepA_quote", tick=tick, spread=round(ask - bid, 2), planned_sl=sl0, planned_tp=tp0,
        planned_risk_usd=risk_usd, equity=equity, risk_pct_equity=round(100 * risk_usd / equity, 4))
    if risk_usd > 0.01 * equity:
        raise SystemExit("planned risk exceeds 1% of equity")
    intent = OrderIntent(
        intent_id="demo-micro-btcusd-entry-1", strategy_id=STRATEGY, symbol="BTCUSD", side=Side.LONG,
        order_type=OrderType.MARKET, lots=0.01, entry_price=ask, stop_price=sl0, target_price=tp0,
        risk_usd=risk_usd, created_at=datetime.now(UTC),
    )
    decision = decide(intent)
    if decision.verdict.value.lower() != "approved" or abs(decision.approved_lots - 0.01) > 1e-12:
        log("ABORT", reason="risk authority did not approve 0.01 lots", decision=decision)
        sys.exit(3)

    from apex.domain import Order, OrderStatus
    probe_order = Order(
        order_id="probe-demo-micro-btcusd-entry-1", intent_id=intent.intent_id,
        risk_decision_id=decision.decision_id, symbol="BTCUSD", side=Side.LONG, order_type=OrderType.MARKET,
        lots=0.01, status=OrderStatus.PENDING, created_at=datetime.now(UTC), stop_price=sl0, target_price=tp0,
        strategy_id=STRATEGY,
    )
    chk = adapter.check_order(probe_order, intent=intent, decision=decision)
    log("stepA_order_check", result=chk)
    if int(chk.get("retcode", -1)) != 0:
        log("ABORT", reason="order_check did not return retcode 0; no order sent")
        sys.exit(3)

    # re-check broker state right before the single entry
    st = broker_state()
    if st["positions"] or st["orders"]:
        log("ABORT", reason="positions/orders appeared before entry", state=st)
        sys.exit(3)

    t_send = time.perf_counter()
    t_send_utc = now_iso()
    entry_sent = True  # set before the call: never re-send even if the call errors
    order = coord.submit_entry(intent, decision)
    latency_ms = (time.perf_counter() - t_send) * 1000
    log("stepA_submit_entry", sent_at_utc=t_send_utc, latency_ms=round(latency_ms, 1), order=order)
    ticket = order.broker_order_id
    fills = adapter.fetch_fills(order.order_id)
    positions = adapter.fetch_open_positions()
    raw_positions = client.positions_get()
    log("stepA_post_submit", fills=fills, adapter_positions=positions, raw_positions=raw_positions,
        raw_orders=client.orders_get(), history=history_since(t_start))

    if order.status.value != "filled" or not ticket or len(positions) != 1:
        log("stepA_not_filled_or_ambiguous", state=broker_state())
        raise RuntimeError("entry not confirmed filled; stopping without retry")

    managed = ManagedPosition(
        position_id=ticket, strategy_id=STRATEGY, symbol="BTCUSD", side=Side.LONG,
        initial_lots=0.01, confirmed_lots=0.01, entry_price=positions[0].entry_price,
        initial_stop=sl0, initial_target=tp0, confirmed_stop=None, confirmed_target=None,
        best_extreme=positions[0].entry_price, best_close=positions[0].entry_price, mfe_r=0.0, mae_r=0.0,
        bars_held=0, partials_done=0, accrued_cost_price=0.0, state=PositionMgmtState.PENDING_PROTECTION,
        protection=ProtectionStatus.UNVERIFIED, opened_at=positions[0].opened_at,
    )
    res = coord.reconcile_and_verify_protection(
        managed_positions={ticket: managed}, specs_by_symbol={"BTCUSD": SPEC}, default_spec=SPEC,
        local_equity_usd=float((client.account_info() or {}).get("equity", 0.0)),
    )
    audit = oms.audit_events()
    log("stepA_reconcile", reconciliation_report=res.reconciliation.report,
        reconciliation_action=res.reconciliation.action, protection_statuses=dict(res.protection_statuses),
        emergency_actions=res.emergency_actions, halted=res.halted_new_entries,
        oms_positions=oms.list_positions(),
        audit_events=[{"seq": e.sequence, "type": e.event_type, "t": e.timestamp, "hash": e.event_hash} for e in audit],
        audit_chain_valid=verify_audit_chain(audit))

    # ---------------- Step B: checkpoint 9 ----------------
    snap_before = client.positions_get(ticket=int(ticket))
    broker_sl_before = float(snap_before[0]["sl"]) if snap_before else None
    broker_tp = float(snap_before[0]["tp"]) if snap_before else None
    entry_fill = positions[0].entry_price
    ver = ProtectionVerifierAdapter().verify_position(
        managed, __import__("apex.trade_management", fromlist=["broker_view_from_domain_position"]).broker_view_from_domain_position(positions[0], datetime.now(UTC)),
        spec=SPEC,
    )
    log("stepB_initial_sl", raw_snapshot=snap_before, broker_sl=broker_sl_before, planned_sl=sl0,
        broker_tp=broker_tp, protection=ver)
    new_sl = round(broker_sl_before + 5.0, 2)
    assert new_sl > broker_sl_before, "modification must tighten"
    mod_intent = OrderIntent(
        intent_id="demo-micro-btcusd-modify-sl-1", strategy_id=STRATEGY, symbol="BTCUSD", side=Side.LONG,
        order_type=OrderType.MARKET, lots=0.01, entry_price=entry_fill, stop_price=new_sl,
        target_price=broker_tp if broker_tp else tp0, risk_usd=0.01 * max(entry_fill - new_sl, 0.0),
        created_at=datetime.now(UTC),
    )
    mod_decision = decide(mod_intent)
    if mod_decision.verdict.value.lower() != "approved":
        log("stepB_modify_not_approved", decision=mod_decision)
    else:
        t_mod = time.perf_counter()
        modified = coord.modify_protection(ticket, stop_price=new_sl, target_price=broker_tp if broker_tp else tp0,
                                           intent=mod_intent, decision=mod_decision)
        mod_latency = (time.perf_counter() - t_mod) * 1000
        snap_after = client.positions_get(ticket=int(ticket))
        indep = adapter.fetch_open_positions()
        log("stepB_modify", new_sl=new_sl, latency_ms=round(mod_latency, 1), returned_position=modified,
            raw_snapshot_after=snap_after, adapter_positions_after=indep)

    # ---------------- Step C: checkpoint 10 ----------------
    cur = adapter.fetch_open_positions()
    if len(cur) != 1 or cur[0].position_id != ticket:
        log("stepC_unexpected_state", positions=cur)
        raise RuntimeError("expected exactly the one test position before emergency flatten")
    p = cur[0]
    managed_c = dataclasses.replace(managed, entry_price=p.entry_price, confirmed_stop=p.stop_price,
                                    confirmed_target=p.target_price, state=PositionMgmtState.OPEN_PROTECTED,
                                    protection=ProtectionStatus.PROTECTED)

    class SimulatedUnprotectedVerifier(ProtectionVerifierAdapter):
        """Runbook Step C: simulate ProtectionStatus.UNPROTECTED on the open micro-position."""

        def verify_portfolio(self, local_positions, broker_positions, **kw):  # type: ignore[override]
            return {pid: ProtectionStatus.UNPROTECTED for pid in local_positions}

    def auth_factory(mpos, action, target_sl):
        is_flatten = action is EmergencyAction.FLATTEN_AND_HALT
        side = (Side.SHORT if mpos.side is Side.LONG else Side.LONG) if is_flatten else mpos.side
        px = client.symbol_info_tick("BTCUSD")
        close_px = float(px["bid"])
        ei = OrderIntent(
            intent_id=f"demo-micro-emg-{action.value}-{mpos.position_id}", strategy_id=STRATEGY,
            symbol=mpos.symbol, side=side, order_type=OrderType.MARKET, lots=mpos.confirmed_lots,
            entry_price=close_px, stop_price=(target_sl if target_sl > 0 else mpos.initial_stop),
            target_price=None if is_flatten else mpos.initial_target, risk_usd=0.0,
            created_at=datetime.now(UTC), reduce_only=is_flatten,
        )
        d = authority.evaluate(ei, portfolio(adapter.fetch_open_positions()))
        log("emergency_auth", action=action, intent=ei, decision=d)
        return ei, d

    coord_emg = DemoExecutionCoordinator(
        oms=oms, adapter=adapter, reconciler=reconciler, kill_switch=ks,
        protection_verifier=SimulatedUnprotectedVerifier(),
        emergency_controller=EmergencyProtectionController(config=EmergencyConfig(max_replace_attempts=0)),
    )
    t_emg = time.perf_counter()
    t_emg_utc = now_iso()
    res_c = coord_emg.reconcile_and_verify_protection(
        managed_positions={ticket: managed_c}, specs_by_symbol={"BTCUSD": SPEC}, default_spec=SPEC,
        local_equity_usd=float((client.account_info() or {}).get("equity", 0.0)),
        emergency_auth_factory=auth_factory,
    )
    emg_latency = (time.perf_counter() - t_emg) * 1000
    time.sleep(1.0)
    after_c = broker_state()
    log("stepC_emergency", started_at_utc=t_emg_utc, latency_ms=round(emg_latency, 1),
        protection_statuses=dict(res_c.protection_statuses), emergency_actions=res_c.emergency_actions,
        halted_new_entries=res_c.halted_new_entries, halt_reason=res_c.halt_reason,
        kill_switch=ks.status(), broker_after=after_c, history=history_since(t_start))

    # follow-up entry attempt must be vetoed by the halted kill switch (never reaches broker)
    fu = OrderIntent(
        intent_id="demo-micro-btcusd-followup-blocked", strategy_id=STRATEGY, symbol="BTCUSD", side=Side.LONG,
        order_type=OrderType.MARKET, lots=0.01, entry_price=ask, stop_price=sl0, target_price=tp0,
        risk_usd=risk_usd, created_at=datetime.now(UTC),
    )
    fu_d = RiskDecision(decision_id="unused", intent_id=fu.intent_id, verdict=decision.verdict,
                        decided_at=datetime.now(UTC), approved_lots=0.01)
    if ks.status().global_halted:
        try:
            coord.submit_entry(fu, fu_d)
            log("stepC_followup", blocked=False, note="submit_entry did NOT raise")
        except RiskVetoError as exc:
            log("stepC_followup", blocked=True, error=str(exc))
    else:
        log("stepC_followup", blocked=False, note="kill switch not halted; follow-up not attempted")
    log("final_state", state=broker_state(), account=client.account_info())
except SystemExit:
    raise
except Exception as exc:
    log("EXCEPTION", error=repr(exc), traceback=traceback.format_exc(), broker_state=broker_state(),
        history=history_since(t_start))
finally:
    ev["finished_at_utc"] = now_iso()
    ev["entry_sent"] = entry_sent
    (OUT / "evidence.json").write_text(json.dumps(ev, indent=2, default=str))
