"""Live safety controls: global kill switch and per-book suspension flags (paper only).

All state is persisted under <shadow_dir>/controls/ as atomic JSON files and mirrored
as hash-chained audit events in the affected shadow ledgers (without rewriting history).
Resuming a killed or suspended book always requires an explicit manual CLI action.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apexlive.ledger import HashChainLedger

CONTROLS_SUBDIR = "controls"
KILL_SWITCH_FILE = "kill_switch.json"
SUSPENDED_BOOKS_FILE = "suspended_books.json"


@dataclass(frozen=True, slots=True)
class KillSwitchState:
    active: bool
    flatten_paper_positions: bool = False
    reason: str = ""
    updated_at_utc: str | None = None
    actor: str = "system"


@dataclass(frozen=True, slots=True)
class BookSuspension:
    config_id: str
    suspended: bool
    state: str  # "SUSPEND" | "DISABLE"
    reason: str
    alarms: tuple[str, ...] = ()
    suspended_at_utc: str | None = None
    source: str = "monitor"


def _controls_dir(shadow_dir: Path) -> Path:
    d = Path(shadow_dir) / CONTROLS_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_kill_switch(shadow_dir: Path) -> KillSwitchState:
    p = Path(shadow_dir) / CONTROLS_SUBDIR / KILL_SWITCH_FILE
    if not p.exists():
        return KillSwitchState(active=False)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return KillSwitchState(
            active=bool(raw.get("active", False)),
            flatten_paper_positions=bool(raw.get("flatten_paper_positions", False)),
            reason=str(raw.get("reason", "")),
            updated_at_utc=raw.get("updated_at_utc"),
            actor=str(raw.get("actor", "unknown")),
        )
    except Exception as exc:
        return KillSwitchState(
            active=True,
            flatten_paper_positions=False,
            reason=f"Corrupted kill_switch.json (fail-closed): {exc}",
            actor="fail_closed",
        )


def _record_event_to_ledgers(
    shadow_dir: Path,
    event_type: str,
    payload: dict[str, Any],
    config_ids: list[str] | None = None,
) -> list[str]:
    ledgers_dir = Path(shadow_dir) / "ledgers"
    if not ledgers_dir.exists():
        return []
    targets = (
        [ledgers_dir / f"{cid}.jsonl" for cid in config_ids]
        if config_ids is not None
        else sorted(ledgers_dir.glob("*.jsonl"))
    )
    recorded: list[str] = []
    for lp in targets:
        if not lp.exists() or lp.stem == "CHALLENGERS_M3_M4":
            continue
        ledger = HashChainLedger(lp)
        if not ledger.has_header:
            continue
        ledger.append_event(event_type, {"config_id": lp.stem, **payload})
        recorded.append(lp.stem)
    return recorded


def activate_kill_switch(
    shadow_dir: Path,
    *,
    reason: str,
    flatten: bool = False,
    actor: str = "cli",
) -> tuple[KillSwitchState, list[str]]:
    """Activate global kill switch immediately and record event in all shadow ledgers."""
    now = datetime.now(UTC).isoformat()
    state = KillSwitchState(
        active=True,
        flatten_paper_positions=bool(flatten),
        reason=reason,
        updated_at_utc=now,
        actor=actor,
    )
    _atomic_write_json(_controls_dir(shadow_dir) / KILL_SWITCH_FILE, asdict(state))
    ledgers = _record_event_to_ledgers(
        shadow_dir,
        "kill_switch",
        {
            "action": "ACTIVATE",
            "flatten_paper_positions": bool(flatten),
            "reason": reason,
            "actor": actor,
            "timestamp_utc": now,
        },
    )
    return state, ledgers


def clear_kill_switch(
    shadow_dir: Path,
    *,
    reason: str,
    actor: str = "cli",
) -> tuple[KillSwitchState, list[str]]:
    """Manually clear global kill switch and record resumption event in all shadow ledgers."""
    now = datetime.now(UTC).isoformat()
    state = KillSwitchState(
        active=False,
        flatten_paper_positions=False,
        reason=reason,
        updated_at_utc=now,
        actor=actor,
    )
    _atomic_write_json(_controls_dir(shadow_dir) / KILL_SWITCH_FILE, asdict(state))
    ledgers = _record_event_to_ledgers(
        shadow_dir,
        "kill_switch",
        {
            "action": "CLEAR",
            "flatten_paper_positions": False,
            "reason": reason,
            "actor": actor,
            "timestamp_utc": now,
        },
    )
    return state, ledgers


def read_suspended_books(shadow_dir: Path) -> dict[str, BookSuspension]:
    p = Path(shadow_dir) / CONTROLS_SUBDIR / SUSPENDED_BOOKS_FILE
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        out: dict[str, BookSuspension] = {}
        for cid, v in raw.items():
            if not isinstance(v, dict) or not v.get("suspended", False):
                continue
            out[str(cid)] = BookSuspension(
                config_id=str(cid),
                suspended=True,
                state=str(v.get("state", "SUSPEND")),
                reason=str(v.get("reason", "")),
                alarms=tuple(str(a) for a in v.get("alarms", [])),
                suspended_at_utc=v.get("suspended_at_utc"),
                source=str(v.get("source", "monitor")),
            )
        return out
    except Exception:
        return {}


def is_book_suspended(shadow_dir: Path, config_id: str) -> BookSuspension | None:
    return read_suspended_books(shadow_dir).get(config_id)


def suspend_book(
    shadow_dir: Path,
    config_id: str,
    *,
    state: str,
    reason: str,
    alarms: list[str] | None = None,
    source: str = "monitor",
) -> tuple[BookSuspension, bool]:
    """Set a per-book suspension/disable flag. Idempotent: returns (suspension, changed)."""
    norm_state = state.upper()
    if norm_state not in ("SUSPEND", "DISABLE"):
        raise ValueError(f"Unsupported suspension state {state!r}; expected SUSPEND or DISABLE")
    existing = read_suspended_books(shadow_dir)
    prev = existing.get(config_id)
    if prev is not None and prev.state == norm_state:
        return prev, False

    now = datetime.now(UTC).isoformat()
    susp = BookSuspension(
        config_id=config_id,
        suspended=True,
        state=norm_state,
        reason=reason,
        alarms=tuple(alarms or ()),
        suspended_at_utc=now,
        source=source,
    )
    existing[config_id] = susp
    _atomic_write_json(
        _controls_dir(shadow_dir) / SUSPENDED_BOOKS_FILE,
        {cid: asdict(val) for cid, val in sorted(existing.items())},
    )
    _record_event_to_ledgers(
        shadow_dir,
        "book_suspension",
        {
            "action": norm_state,
            "reason": reason,
            "alarms": list(susp.alarms),
            "source": source,
            "timestamp_utc": now,
        },
        config_ids=[config_id],
    )
    return susp, True


def resume_book(
    shadow_dir: Path,
    config_id: str,
    *,
    reason: str,
    actor: str = "cli",
) -> bool:
    """Manually clear a per-book suspension/disable flag and record resume in its ledger."""
    existing = read_suspended_books(shadow_dir)
    if config_id not in existing:
        return False
    prev = existing.pop(config_id)
    _atomic_write_json(
        _controls_dir(shadow_dir) / SUSPENDED_BOOKS_FILE,
        {cid: asdict(val) for cid, val in sorted(existing.items())},
    )
    _record_event_to_ledgers(
        shadow_dir,
        "book_suspension",
        {
            "action": "RESUME",
            "previous_state": prev.state,
            "reason": reason,
            "actor": actor,
            "timestamp_utc": datetime.now(UTC).isoformat(),
        },
        config_ids=[config_id],
    )
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Project APEX live shadow safety controls CLI.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/workspace/apex-shadow"),
        help="Shadow output directory containing ledgers/ and controls/.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Show kill switch and per-book suspension status.")

    p_act = sub.add_parser("activate", help="Activate global kill switch across all books.")
    p_act.add_argument("--reason", required=True)
    p_act.add_argument(
        "--flatten",
        action="store_true",
        help="Also flatten open paper positions on the next cycle.",
    )

    p_clr = sub.add_parser("clear", help="Manually clear global kill switch.")
    p_clr.add_argument("--reason", required=True)

    p_susp = sub.add_parser("suspend-book", help="Suspend or disable a single shadow book.")
    p_susp.add_argument("--config-id", required=True)
    p_susp.add_argument("--state", choices=["SUSPEND", "DISABLE"], default="SUSPEND")
    p_susp.add_argument("--reason", required=True)

    p_res = sub.add_parser("resume-book", help="Manually resume a suspended/disabled shadow book.")
    p_res.add_argument("--config-id", required=True)
    p_res.add_argument("--reason", required=True)

    args = parser.parse_args(argv)
    if args.cmd == "status":
        ks = read_kill_switch(args.output_dir)
        susps = read_suspended_books(args.output_dir)
        print(
            json.dumps(
                {
                    "kill_switch": asdict(ks),
                    "suspended_books": {k: asdict(v) for k, v in susps.items()},
                },
                indent=2,
            )
        )
        return 0
    if args.cmd == "activate":
        ks, ledgers = activate_kill_switch(
            args.output_dir, reason=args.reason, flatten=args.flatten
        )
        print(json.dumps({"kill_switch": asdict(ks), "ledgers_recorded": ledgers}, indent=2))
        return 0
    if args.cmd == "clear":
        ks, ledgers = clear_kill_switch(args.output_dir, reason=args.reason)
        print(json.dumps({"kill_switch": asdict(ks), "ledgers_recorded": ledgers}, indent=2))
        return 0
    if args.cmd == "suspend-book":
        susp, changed = suspend_book(
            args.output_dir,
            args.config_id,
            state=args.state,
            reason=args.reason,
            source="cli",
        )
        print(json.dumps({"suspension": asdict(susp), "changed": changed}, indent=2))
        return 0
    if args.cmd == "resume-book":
        resumed = resume_book(args.output_dir, args.config_id, reason=args.reason)
        print(json.dumps({"config_id": args.config_id, "resumed": resumed}, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
