"""Cleanup close of the single test position 3600061697 (reduce-only, ticket-specific).

The emergency flatten could not close it (see evidence). This is NOT a checkpoint pass;
it only returns the demo account to 0 positions / 0 orders as the task requires.
"""
import dataclasses, json, sys, time
from datetime import UTC, datetime
sys.path.insert(0, "/workspace/apex-demo-test-evidence/run")
import driver_lib as L
from apex.domain import OrderIntent, OrderType, Side
from apex.trade_management import BrokerSpecView

OUT = L.OUT
TICKET = "3600061697"
ev = {"started_at_utc": L.now_iso(), "steps": []}
L.ev = ev
client = L.client
log = L.log

st = L.broker_state()
log("cleanup_preflight", state=st)
if len(st["positions"]) != 1 or str(st["positions"][0]["ticket"]) != TICKET or st["orders"]:
    log("ABORT", reason="unexpected broker state; not closing anything")
    sys.exit(2)

ks_path = OUT / "demo_test_kill_switch.json"
ks = L.FileKillSwitch(ks_path)
log("kill_switch_before_cleanup", status=ks.status(), file=ks_path.read_text())
ks.release("Cleanup of one-time demo micro-order test: release dedicated test kill switch so the reduce-only close of ticket 3600061697 can be risk-approved", actor="apex-demo-test-operator")
log("kill_switch_released_for_cleanup", status=ks.status())

authority = L.IndependentRiskAuthority(
    limits=L.charter_risk_limits(), broker_profile=L.JsonBrokerProfileLoader().load("exness-pro"),
    kill_switch=ks, signing_key=L.KEY)
interlock = L.ExecutionInterlock(L.ExecutionSafetyConfig(live_broker_enabled=True, owner_authorization_ref=L.OWNER_REF),
                                has_non_readonly_credentials=True)
adapter = L.Mt5DemoBrokerAdapter(interlock, bridge=client, config=L.Mt5DemoAdapterConfig(allowed_logins=frozenset({L.LOGIN})))
oms = L.DefaultOrderManagementSystem(adapter, L.RiskDecisionVerifier(L.KEY))
coord = L.DemoExecutionCoordinator(oms=oms, adapter=adapter, reconciler=L.DefaultReconciler(kill_switch=ks), kill_switch=ks)

try:
    pos = adapter.fetch_open_positions()
    bid = float(client.symbol_info_tick("BTCUSD")["bid"])
    ci = OrderIntent(
        intent_id="demo-micro-cleanup-close-3600061697", strategy_id=L.STRATEGY, symbol="BTCUSD", side=Side.SHORT,
        order_type=OrderType.MARKET, lots=0.01, entry_price=bid, stop_price=pos[0].stop_price, target_price=None,
        risk_usd=0.0, created_at=datetime.now(UTC), reduce_only=True)
    pstate_positions = tuple(dataclasses.replace(x, strategy_id=L.STRATEGY) for x in pos)
    a = client.account_info()
    d = authority.evaluate(ci, L.PortfolioState(timestamp=datetime.now(UTC), equity_usd=float(a["equity"]),
                                                peak_equity_usd=float(a["balance"]), open_positions=pstate_positions))
    log("cleanup_close_decision", intent=ci, decision=d, bid_before=bid)
    if d.verdict.value.lower() != "approved":
        log("cleanup_close_not_approved")
        sys.exit(3)
    t0 = time.perf_counter(); sent = L.now_iso()
    closed = coord.close_position(TICKET, intent=ci, decision=d)
    lat = (time.perf_counter() - t0) * 1000
    time.sleep(1)
    f = int(datetime(2026, 12, 31, 9, 15, tzinfo=UTC).timestamp()); t = int(datetime.now(UTC).timestamp()) + 600
    log("cleanup_close_result", sent_at_utc=sent, latency_ms=round(lat, 1), order=closed,
        fills=adapter.fetch_fills(closed.order_id), broker_after=L.broker_state(),
        history_deals=client.history_deals_get(f, t), history_orders=client.history_orders_get(f, t),
        account=client.account_info())
finally:
    ks.halt_all("Re-halt after cleanup close: emergency flatten of ticket 3600061697 failed during checkpoint 10; left halted and documented", actor="apex-demo-test-operator")
    log("kill_switch_rehalted", status=ks.status(), file=ks_path.read_text())
    ev["finished_at_utc"] = L.now_iso()
    (OUT / "evidence_cleanup.json").write_text(json.dumps(ev, indent=2, default=str))
