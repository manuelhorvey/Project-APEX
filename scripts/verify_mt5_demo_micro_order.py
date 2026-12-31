"""Re-runnable MT5 DEMO micro-order verification driver.

Default mode is read-only preflight. Orders are sent only when ALL of these
are present: ``--execute``, ``--owner-approval-ref``, and
``APEX_DEMO_ORDERS_ENABLED=1``. The 2026-12-31 one-time approval is used up;
do not pass ``--execute`` without a fresh owner approval.

No-retry: the run ledger records ``ENTRY_ATTEMPTED`` before the single entry
call. A later invocation that sees that record, an existing evidence file, or
a broker history comment for the fixed entry intent refuses to send again.

Duplicate-safe: the entry intent id is fixed, so the adapter idempotency
comment is stable. Evidence is written to a new file and never overwritten.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

ENTRY_INTENT_ID = "demo-micro-btcusd-entry-1"
LOGIN = 436921728
DEFAULT_STATE_DIR = Path("/workspace/apex-demo-test-evidence/verification-runs")


@dataclass(frozen=True, slots=True)
class GuardResult:
    """Outcome of the duplicate and retry guards."""

    allowed: bool
    reason: str


def ledger_path(state_dir: Path) -> Path:
    """Return the durable run ledger path."""
    return state_dir / "run-ledger.jsonl"


def evidence_path(state_dir: Path, run_id: str) -> Path:
    """Return a unique evidence path for ``run_id``."""
    return state_dir / f"evidence-{run_id}.json"


def read_ledger(state_dir: Path) -> list[dict[str, object]]:
    """Read ledger records, or an empty list when none exist."""
    path = ledger_path(state_dir)
    if not path.exists():
        return []
    records: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            data = json.loads(line)
            if isinstance(data, dict):
                records.append(data)
    return records


def append_ledger(state_dir: Path, event: str, **payload: object) -> None:
    """Append one ledger event and fsync it before returning."""
    state_dir.mkdir(parents=True, exist_ok=True)
    record = {"t_utc": datetime.now(UTC).isoformat(), "event": event, **payload}
    with ledger_path(state_dir).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def entry_already_attempted(
    state_dir: Path,
    intent_id: str = ENTRY_INTENT_ID,
) -> bool:
    """Return True when this entry intent was already attempted.

    A historical record of an earlier, different intent does not count, and an
    ``ENTRY_ATTEMPTED`` record blocks a repeat of the same intent. Records
    without an intent id block every intent.
    """
    for rec in read_ledger(state_dir):
        if rec.get("event") != "ENTRY_ATTEMPTED":
            continue
        recorded = rec.get("intent_id")
        if recorded is None or recorded == intent_id:
            return True
    return False


def expected_entry_comment(intent_id: str = ENTRY_INTENT_ID) -> str:
    """Return the MT5 comment an entry intent produces."""
    raw = f"{intent_id}|demo-micro-test|BTCUSD|LONG"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"apex:apex-{digest}"


def history_has_entry_comment(
    history_orders: object,
    history_deals: object,
    intent_id: str = ENTRY_INTENT_ID,
) -> bool:
    """Return True if broker history contains this entry intent's comment."""
    expected = expected_entry_comment(intent_id)
    for group in (history_orders, history_deals):
        if not isinstance(group, list):
            continue
        for row in group:
            if isinstance(row, dict) and str(row.get("comment", "")) == expected:
                return True
    return False


def guard_new_entry(
    *,
    state_dir: Path,
    run_id: str,
    positions: object,
    orders: object,
    history_orders: object,
    history_deals: object,
    trade_allowed: bool,
    trade_mode: object,
    login: object,
    intent_id: str = ENTRY_INTENT_ID,
) -> GuardResult:
    """Decide whether this invocation may send the single entry order."""
    if login != LOGIN or trade_mode != 0:
        return GuardResult(False, "account is not the expected demo login")
    if not trade_allowed:
        return GuardResult(False, "AlgoTrading is disabled; no order sent")
    if positions:
        return GuardResult(False, "account already has open positions")
    if orders:
        return GuardResult(False, "account already has pending orders")
    if entry_already_attempted(state_dir, intent_id):
        return GuardResult(False, "entry already attempted; refusing duplicate")
    if evidence_path(state_dir, run_id).exists():
        return GuardResult(False, "evidence file for this run id already exists")
    if history_has_entry_comment(history_orders, history_deals, intent_id):
        return GuardResult(False, "broker history already contains the entry comment")
    return GuardResult(True, "guards passed")


def write_evidence(path: Path, payload: dict[str, object]) -> None:
    """Write evidence once. Refuse to overwrite an existing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse driver arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--owner-approval-ref", default="")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument("--port", type=int, default=18813)
    parser.add_argument("--entry-intent-id", default=ENTRY_INTENT_ID)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run preflight, and send the verification sequence only when approved."""
    args = parse_args(argv)
    run_id = args.run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    if not args.execute:
        print(
            json.dumps(
                {
                    "mode": "preflight",
                    "orders": "none",
                    "run_id": run_id,
                    "note": (
                        "pass --execute and --owner-approval-ref only with "
                        "fresh owner approval"
                    ),
                }
            )
        )
        return 0
    if not args.owner_approval_ref:
        print(
            "refusing: --owner-approval-ref is required with --execute",
            file=sys.stderr,
        )
        return 2
    if os.environ.get("APEX_DEMO_ORDERS_ENABLED", "") != "1":
        print("refusing: APEX_DEMO_ORDERS_ENABLED is not 1", file=sys.stderr)
        return 2

    from apex.execution import Mt5DemoWriteBridgeClient
    from apex.execution.order_audit import OrderAuditLog

    client = Mt5DemoWriteBridgeClient(host="127.0.0.1", port=args.port)
    account = client.account_info() or {}
    terminal = client.terminal_info() or {}
    positions = client.positions_get()
    orders = client.orders_get()
    now = datetime.now(UTC)
    start = int((now - timedelta(days=7)).timestamp())
    end = int((now + timedelta(hours=1)).timestamp())
    history_orders = client.history_orders_get(start, end)
    history_deals = client.history_deals_get(start, end)
    guard = guard_new_entry(
        state_dir=args.state_dir,
        run_id=run_id,
        positions=positions,
        orders=orders,
        history_orders=history_orders,
        history_deals=history_deals,
        trade_allowed=bool(terminal.get("trade_allowed")),
        trade_mode=account.get("trade_mode"),
        login=account.get("login"),
        intent_id=args.entry_intent_id,
    )
    audit = OrderAuditLog(args.state_dir / "order-audit.jsonl")
    audit.append(
        "DRIVER_PREFLIGHT",
        {
            "run_id": run_id,
            "allowed": guard.allowed,
            "reason": guard.reason,
            "owner_approval_ref": args.owner_approval_ref,
        },
        source="verification_driver",
    )
    if not guard.allowed:
        append_ledger(args.state_dir, "REFUSED", run_id=run_id, reason=guard.reason)
        print(json.dumps({"sent": False, "reason": guard.reason}))
        return 3

    append_ledger(
        args.state_dir,
        "ENTRY_ATTEMPTED",
        run_id=run_id,
        intent_id=args.entry_intent_id,
        owner_approval_ref=args.owner_approval_ref,
    )
    audit.append(
        "DRIVER_ENTRY_ATTEMPTED",
        {"run_id": run_id, "intent_id": args.entry_intent_id},
        source="verification_driver",
    )
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from mt5_demo_verification_sequence import run_verification_sequence

    result = run_verification_sequence(
        client=client,
        audit=audit,
        run_id=run_id,
        owner_ref=args.owner_approval_ref,
        entry_intent_id=args.entry_intent_id,
    )
    write_evidence(evidence_path(args.state_dir, run_id), result)
    append_ledger(args.state_dir, "RUN_FINISHED", run_id=run_id)
    print(
        json.dumps(
            {
                "sent": True,
                "run_id": run_id,
                "evidence": str(evidence_path(args.state_dir, run_id)),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
