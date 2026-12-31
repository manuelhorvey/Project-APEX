"""Durable hash-chained order audit log: persistence, tamper detection, replay."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from apex.execution import DefaultOrderManagementSystem
from apex.execution.order_audit import (
    OrderAuditLog,
    reconstruct_open_positions,
)
from apex.risk import FileKillSwitch
from apex.runtime import DemoExecutionCoordinator

_spec = importlib.util.spec_from_file_location(
    "_mt5_demo_helpers", Path(__file__).with_name("test_mt5_demo_order_adapter.py")
)
assert _spec is not None and _spec.loader is not None
_helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_helpers)
_build_stack = _helpers._build_stack
_FakeMt5Backend = _helpers._FakeMt5Backend
NOW = _helpers.NOW
_make_intent = _helpers._make_intent
_sign = _helpers._sign


def test_log_survives_process_exit_and_detects_tampering(tmp_path: Path) -> None:
    path = tmp_path / "orders.jsonl"
    code = (
        "from apex.execution.order_audit import OrderAuditLog;"
        f"log = OrderAuditLog({str(path)!r});"
        "log.append('A', {'x': 1}); log.append('B', {'x': 2})"
    )
    subprocess.run([sys.executable, "-c", code], check=True)  # noqa: S603
    log = OrderAuditLog(path)
    assert log.verify().ok
    assert [r["event_type"] for r in log.read()] == ["A", "B"]
    log.append("C", {"x": 3})
    assert [r["seq"] for r in log.read()] == [0, 1, 2]

    lines = path.read_text(encoding="utf-8").splitlines()
    rec = json.loads(lines[1])
    rec["payload"]["x"] = 99
    lines[1] = json.dumps(rec)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = OrderAuditLog(path).verify()
    assert not result.ok
    assert "record_hash mismatch" in (result.error or "")


def _run_lifecycle(
    tmp_path: Path,
) -> tuple[Path, DemoExecutionCoordinator, str]:
    audit = OrderAuditLog(tmp_path / "audit.jsonl")
    backend = _FakeMt5Backend()
    adapter, _, verifier = _build_stack(backend)
    adapter._audit_log = audit
    oms = DefaultOrderManagementSystem(
        adapter, verifier, clock=lambda: NOW, audit_log=audit
    )
    ks = FileKillSwitch(tmp_path / "ks.json")
    from apex.reconciliation import DefaultReconciler

    coord = DemoExecutionCoordinator(
        oms=oms,
        adapter=adapter,
        reconciler=DefaultReconciler(kill_switch=ks),
        kill_switch=ks,
        audit_log=audit,
    )
    entry = _make_intent(intent_id="audit-entry", stop_price=89960.0)
    placed = coord.submit_entry(entry, _sign(entry))
    assert placed.broker_order_id is not None
    ticket = placed.broker_order_id
    mod = _make_intent(intent_id="audit-mod", stop_price=89965.0)
    coord.modify_protection(
        ticket,
        stop_price=89965.0,
        target_price=90104.5,
        intent=mod,
        decision=_sign(mod),
    )
    assert ticket is not None
    return audit.path, coord, ticket


def test_lifecycle_events_recorded_before_and_after_broker_calls(
    tmp_path: Path,
) -> None:
    path, coord, ticket = _run_lifecycle(tmp_path)
    log = OrderAuditLog(path)
    assert log.verify().ok
    events = [r["event_type"] for r in log.read()]
    assert "COORDINATOR_ENTRY_REQUESTED" in events
    assert "ORDER_CREATED" in events
    before = events.index("BROKER_CALL_BEFORE")
    after = events.index("BROKER_CALL_AFTER")
    assert before < after
    assert "POSITION_MODIFY_CONFIRMED" in events

    rebuilt = reconstruct_open_positions(log.read())
    assert ticket in rebuilt
    assert rebuilt[ticket].symbol == "BTCUSD"
    assert rebuilt[ticket].stop_price == 89965.0

    from apex.domain import Side

    close = _make_intent(intent_id="audit-close", side=Side.SHORT, reduce_only=True)
    coord.close_position(ticket, intent=close, decision=_sign(close))
    log2 = OrderAuditLog(path)
    assert log2.verify().ok
    assert reconstruct_open_positions(log2.read()) == {}


def test_origins_and_partial_close_reconstruct_from_log(tmp_path: Path) -> None:
    from apex.execution.order_audit import reconstruct_origins

    path, _coord, ticket = _run_lifecycle(tmp_path)
    log = OrderAuditLog(path)
    origins = reconstruct_origins(log.read())
    by_ticket = origins[f"ticket:{ticket}"]
    assert by_ticket.strategy_id == "demo-micro-test"
    assert by_ticket.intent_id == "audit-entry"
    assert origins[by_ticket.comment].ticket == ticket
    assert by_ticket.comment.startswith("apex:")

    records = log.read()
    # Simulate a partial reduce-only close of half the position from the log.
    before: dict[str, object] = {
        "event_type": "BROKER_CALL_BEFORE",
        "payload": {
            "method": "close_position",
            "order_id": "close-partial",
            "reduce_only": True,
            "request": {"position": int(ticket), "volume": 0.004},
        },
    }
    verified: dict[str, object] = {
        "event_type": "ORDER_POST_SUBMIT_VERIFIED",
        "payload": {
            "order_id": "close-partial",
            "status": "FILLED",
            "reduce_only": True,
            "broker_order_id": "9",
            "fills": [],
        },
    }
    rebuilt = reconstruct_open_positions([*records, before, verified])
    assert rebuilt[ticket].lots == 0.006


def test_deleted_record_breaks_chain(tmp_path: Path) -> None:
    path = tmp_path / "orders.jsonl"
    log = OrderAuditLog(path)
    for i in range(3):
        log.append("E", {"i": i})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")
    assert not OrderAuditLog(path).verify().ok
