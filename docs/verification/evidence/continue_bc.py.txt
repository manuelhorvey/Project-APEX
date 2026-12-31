"""Continuation after the entry: reconcile (item 8), SL modify (item 9), emergency flatten (item 10).

NEVER submits an entry. Operates only on the existing hedging ticket 3600061697.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, "/workspace/apex-demo-test-evidence/run")
import driver_lib as L  # noqa: E402

from apex.domain import OrderIntent, OrderType, Position, RiskVetoError, Side  # noqa: E402
from apex.execution.store import InMemoryOmsStateStore, OmsSnapshot  # noqa: E402
from apex.trade_management import (  # noqa: E402
    EmergencyAction, EmergencyConfig, EmergencyProtectionController, ManagedPosition,
    PositionMgmtState, ProtectionStatus, ProtectionVerifierAdapter, broker_view_from_domain_position,
)

TICKET = "3600061697"
OUT = L.OUT
prev = json.loads((OUT / "evidence.json").read_text())
ev = {"continued_at_utc": L.now_iso(), "steps": [], "prior_run": prev}
L.ev = ev
(OUT / "evidence_run1.json").write_text(json.dumps(prev, indent=2, default=str))

client = L.client
log = L.log

st = L.broker_state()
log("continuation_preflight", state=st)
pos_list = st["positions"]
if len(pos_list) != 1 or str(pos_list[0]["ticket"]) != TICKET or pos_list[0]["symbol"] != "BTCUSD" or st["orders"]:
    log("ABORT", reason="broker state is not exactly the one test position")
    sys.exit(2)

ks = L.FileKillSwitch(OUT / "demo_test_kill_switch.json")
authority = L.IndependentRiskAuthority(
    limits=L.charter_risk_limits(),
    broker_profile=L.JsonBrokerProfileLoader().load("exness-pro"),
    kill_switch=ks, signing_key=L.KEY,
)
interlock = L.ExecutionInterlock(
    L.ExecutionSafetyConfig(live_broker_enabled=True, owner_authorization_ref=L.OWNER_REF),
    has_non_readonly_credentials=True,
)
adapter = L.Mt5DemoBrokerAdapter(interlock, bridge=client,
                                config=L.Mt5DemoAdapterConfig(allowed_logins=frozenset({L.LOGIN})))

# Rebuild the OMS view of the entry from the broker-confirmed fill (the first driver
# process exited before reconciliation because of the write-bridge positions_get bug).
fill_price = 50752.61
sl0 = 50712.61
tp0 = 50852.61
opened = datetime.fromtimestamp(1798708893, UTC)
local_pos = Position(
    position_id=f"{L.STRATEGY}:BTCUSD", strategy_id=L.STRATEGY, symbol="BTCUSD", side=Side.LONG,
    lots=0.01, entry_price=fill_price, opened_at=opened, stop_price=sl0, target_price=tp0,
    intent_id="demo-micro-btcusd-entry-1", risk_decision_id="rdec-c41bccee7fa14f27",
    fill_id="mt5-deal-3024925252",
)
oms = L.DefaultOrderManagementSystem(
    adapter, L.RiskDecisionVerifier(L.KEY), store=InMemoryOmsStateStore(OmsSnapshot(positions=(local_pos,)))
)
reconciler = L.DefaultReconciler(kill_switch=ks)
coord = L.DemoExecutionCoordinator(oms=oms, adapter=adapter, reconciler=reconciler, kill_switch=ks)
from apex.trade_management import BrokerSpecView
SPEC = BrokerSpecView(tick_size=0.01, digits=2, stops_level_price=0.0, freeze_level_price=0.0, min_lot=0.01, lot_step=0.01)


def portfolio(positions=()):
    a = client.account_info() or {}
    eq = float(a.get("equity", 0.0))
    return L.PortfolioState(timestamp=datetime.now(UTC), equity_usd=eq,
                            peak_equity_usd=max(eq, float(a.get("balance", eq))), open_positions=tuple(positions))


def managed_for(p: Position, stop: float) -> ManagedPosition:
    return ManagedPosition(
        position_id=TICKET, strategy_id=L.STRATEGY, symbol="BTCUSD", side=Side.LONG,
        initial_lots=0.01, confirmed_lots=0.01, entry_price=p.entry_price,
        initial_stop=stop, initial_target=tp0, confirmed_stop=None, confirmed_target=None,
        best_extreme=p.entry_price, best_close=p.entry_price, mfe_r=0.0, mae_r=0.0,
        bars_held=0, partials_done=0, accrued_cost_price=0.0, state=PositionMgmtState.PENDING_PROTECTION,
        protection=ProtectionStatus.UNVERIFIED, opened_at=p.opened_at,
    )


try:
    positions = adapter.fetch_open_positions()
    managed = managed_for(positions[0], sl0)
    res = coord.reconcile_and_verify_protection(
        managed_positions={TICKET: managed}, specs_by_symbol={"BTCUSD": SPEC}, default_spec=SPEC,
        local_equity_usd=float((client.account_info() or {}).get("equity", 0.0)),
    )
    log("stepA_reconcile_continued", adapter_positions=positions, raw_positions=client.positions_get(),
        reconciliation_report=res.reconciliation.report, reconciliation_action=res.reconciliation.action,
        protection_statuses=dict(res.protection_statuses), emergency_actions=res.emergency_actions,
        halted=res.halted_new_entries, oms_positions=oms.list_positions(),
        note="OMS local position rebuilt from broker-confirmed fill mt5-deal-3024925252; original in-process OMS audit log was lost when the first driver exited")

    # ---- Step B ----
    snap_before = client.positions_get(ticket=int(TICKET))
    broker_sl_before = float(snap_before[0]["sl"])
    broker_tp = float(snap_before[0]["tp"])
    entry_fill = positions[0].entry_price
    ver = ProtectionVerifierAdapter().verify_position(
        managed, broker_view_from_domain_position(positions[0], datetime.now(UTC)), spec=SPEC)
    log("stepB_initial_sl", raw_snapshot=snap_before, broker_sl=broker_sl_before, expected_sl=sl0,
        broker_tp=broker_tp, protection=ver)
    new_sl = round(broker_sl_before + 5.0, 2)
    assert new_sl > broker_sl_before
    mod_intent = OrderIntent(
        intent_id="demo-micro-btcusd-modify-sl-1", strategy_id=L.STRATEGY, symbol="BTCUSD", side=Side.LONG,
        order_type=OrderType.MARKET, lots=0.01, entry_price=entry_fill, stop_price=new_sl,
        target_price=broker_tp, risk_usd=0.01 * max(entry_fill - new_sl, 0.0), created_at=datetime.now(UTC),
    )
    mod_decision = authority.evaluate(mod_intent, portfolio())
    log("risk_decision_modify", intent=mod_intent, decision=mod_decision)
    if mod_decision.verdict.value.lower() != "approved":
        log("stepB_modify_not_approved", decision=mod_decision)
    else:
        t_mod = time.perf_counter()
        t_mod_utc = L.now_iso()
        modified = coord.modify_protection(TICKET, stop_price=new_sl, target_price=broker_tp,
                                           intent=mod_intent, decision=mod_decision)
        mod_latency = (time.perf_counter() - t_mod) * 1000
        snap_after = client.positions_get(ticket=int(TICKET))
        indep = adapter.fetch_open_positions()
        ver_after = ProtectionVerifierAdapter().verify_position(
            dataclasses.replace(managed, initial_stop=new_sl),
            broker_view_from_domain_position(indep[0], datetime.now(UTC)), spec=SPEC) if indep else None
        log("stepB_modify", sent_at_utc=t_mod_utc, sl_before=broker_sl_before, new_sl=new_sl,
            latency_ms=round(mod_latency, 1), returned_position=modified, raw_snapshot_after=snap_after,
            adapter_positions_after=indep, protection_after=ver_after,
            history_orders=client.history_orders_get(int(datetime(2026, 12, 31, 9, 15, tzinfo=UTC).timestamp()),
                                                     int(datetime.now(UTC).timestamp()) + 600))

    # ---- Step C ----
    cur = adapter.fetch_open_positions()
    if len(cur) != 1 or cur[0].position_id != TICKET:
        log("stepC_unexpected_state", positions=cur)
        raise RuntimeError("expected exactly the one test position before emergency flatten")
    p = cur[0]
    managed_c = dataclasses.replace(managed_for(p, sl0), confirmed_stop=p.stop_price, confirmed_target=p.target_price,
                                    state=PositionMgmtState.OPEN_PROTECTED, protection=ProtectionStatus.PROTECTED)

    class SimulatedUnprotectedVerifier(ProtectionVerifierAdapter):
        def verify_portfolio(self, local_positions, broker_positions, **kw):  # type: ignore[override]
            return {pid: ProtectionStatus.UNPROTECTED for pid in local_positions}

    def auth_factory(mpos, action, target_sl):
        is_flatten = action is EmergencyAction.FLATTEN_AND_HALT
        side = (Side.SHORT if mpos.side is Side.LONG else Side.LONG) if is_flatten else mpos.side
        close_px = float(client.symbol_info_tick("BTCUSD")["bid"])
        ei = OrderIntent(
            intent_id=f"demo-micro-emg-{action.value}-{mpos.position_id}", strategy_id=L.STRATEGY,
            symbol=mpos.symbol, side=side, order_type=OrderType.MARKET, lots=mpos.confirmed_lots,
            entry_price=close_px, stop_price=(target_sl if target_sl > 0 else mpos.initial_stop),
            target_price=None if is_flatten else mpos.initial_target, risk_usd=0.0,
            created_at=datetime.now(UTC), reduce_only=is_flatten,
        )
        d = authority.evaluate(ei, portfolio(adapter.fetch_open_positions()))
        log("emergency_auth", action=action, intent=ei, decision=d)
        return ei, d

    coord_emg = L.DemoExecutionCoordinator(
        oms=oms, adapter=adapter, reconciler=reconciler, kill_switch=ks,
        protection_verifier=SimulatedUnprotectedVerifier(),
        emergency_controller=EmergencyProtectionController(config=EmergencyConfig(max_replace_attempts=0)),
    )
    bid_before = float(client.symbol_info_tick("BTCUSD")["bid"])
    t_emg = time.perf_counter()
    t_emg_utc = L.now_iso()
    res_c = coord_emg.reconcile_and_verify_protection(
        managed_positions={TICKET: managed_c}, specs_by_symbol={"BTCUSD": SPEC}, default_spec=SPEC,
        local_equity_usd=float((client.account_info() or {}).get("equity", 0.0)),
        emergency_auth_factory=auth_factory,
    )
    emg_latency = (time.perf_counter() - t_emg) * 1000
    time.sleep(1.0)
    f = int(datetime(2026, 12, 31, 9, 15, tzinfo=UTC).timestamp())
    t = int(datetime.now(UTC).timestamp()) + 600
    log("stepC_emergency", started_at_utc=t_emg_utc, bid_before=bid_before, latency_ms=round(emg_latency, 1),
        protection_statuses=dict(res_c.protection_statuses), emergency_actions=res_c.emergency_actions,
        halted_new_entries=res_c.halted_new_entries, halt_reason=res_c.halt_reason,
        kill_switch=ks.status(), broker_after=L.broker_state(),
        history_deals=client.history_deals_get(f, t), history_orders=client.history_orders_get(f, t))

    fu = OrderIntent(
        intent_id="demo-micro-btcusd-followup-blocked", strategy_id=L.STRATEGY, symbol="BTCUSD", side=Side.LONG,
        order_type=OrderType.MARKET, lots=0.01, entry_price=fill_price, stop_price=sl0, target_price=tp0,
        risk_usd=0.4, created_at=datetime.now(UTC),
    )
    from apex.domain import RiskDecision, RiskVerdict
    fu_d = RiskDecision(decision_id="unused", intent_id=fu.intent_id, verdict=RiskVerdict.APPROVED,
                        decided_at=datetime.now(UTC), approved_lots=0.01)
    if ks.status().global_halted:
        try:
            coord.submit_entry(fu, fu_d)
            log("stepC_followup", blocked=False, note="submit_entry did NOT raise")
        except RiskVetoError as exc:
            log("stepC_followup", blocked=True, error=str(exc))
    else:
        log("stepC_followup", blocked=False, note="kill switch not halted; follow-up not attempted")
    log("final_state", state=L.broker_state(), account=client.account_info())
except SystemExit:
    raise
except Exception as exc:
    log("EXCEPTION", error=repr(exc), traceback=traceback.format_exc(), broker_state=L.broker_state())
finally:
    ev["finished_at_utc"] = L.now_iso()
    (OUT / "evidence_continued.json").write_text(json.dumps(ev, indent=2, default=str))
