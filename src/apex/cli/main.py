"""Typed CLI entrypoint for Project APEX (Layer 8 composition root).

Commands: status, check-config, verify-ledgers, backup, anchor, kill-switch,
suspend, resume, registry. Operational commands act on an explicit --shadow-dir
(or APEX_SHADOW_DIR); there is no default pointing at the running production
shadow directory. Nothing in this CLI can place orders.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apex import __version__
from apex.cli.calendar import add_calendar_commands, run_calendar_command
from apex.config import ApexSettings, load_config_file
from apex.domain import ApexError, ConfigError, ExecutionInterlockError, GovernanceError
from apex.execution import (
    ExecutionInterlock,
    ExecutionMode,
    flatten_persisted_oms_positions,
)
from apex.governance import LifecycleStatus
from apex.governance.audit import HashChainedAuditTrail
from apex.governance.registry import FileModelRegistry, TransitionRequest
from apex.monitoring.anchor import (
    AnchorBackend,
    AnchorError,
    LocalFileAnchorBackend,
    SecretGistAnchorBackend,
    anchor_ledgers,
    verify_shadow_anchors,
)
from apex.monitoring.controls import (
    ControlStateError,
    FileRiskControl,
    ShadowKillSwitchAdapter,
)
from apex.monitoring.ledger import HashChainedLedgerStore, verify_ledger_file
from apex.monitoring.supervisor import FeedLivenessCheck, HeartbeatCheck
from apex.observability import configure_logging, get_logger
from apex.risk import KillSwitch
from apex.runtime import (
    RuntimeConfig,
    load_runtime_config,
    run_demo_loop,
    run_replay,
    run_shadow_loop,
)

__all__ = ["build_parser", "main"]

EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_USAGE_OR_CONFIG = 2


def _shadow_dir_arg(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--shadow-dir",
        type=Path,
        default=None,
        help="Shadow output directory (default: $APEX_SHADOW_DIR; required).",
    )


def _add_calendar_args(p: argparse.ArgumentParser) -> None:
    """Attach local calendar-snapshot override flags to a runtime command."""
    p.add_argument(
        "--calendar-snapshot",
        type=Path,
        default=None,
        metavar="PATH",
        help="Local JSON or CSV economic-calendar snapshot path.",
    )
    p.add_argument(
        "--calendar-format",
        choices=("auto", "json", "csv"),
        default=None,
        help="Calendar snapshot format. Omit to keep the runtime config value.",
    )
    p.add_argument(
        "--calendar-csv-source-id",
        default=None,
        help="CSV calendar source id. Required for CSV snapshots; never invented.",
    )
    p.add_argument(
        "--calendar-csv-refreshed-at",
        default=None,
        help="Timezone-aware ISO-8601 CSV snapshot refresh time. Never invented.",
    )
    p.add_argument(
        "--calendar-stale-after-seconds",
        type=float,
        default=None,
        help="Seconds after which a calendar snapshot is treated as stale.",
    )
    p.add_argument(
        "--calendar-fail-safe-mode",
        choices=("TREAT_AS_ACTIVE", "RAISE"),
        default=None,
        help="Fail-safe policy when the calendar snapshot is missing or stale.",
    )


def _resolve_shadow_dir(args: argparse.Namespace) -> Path:
    if args.shadow_dir is not None:
        return Path(args.shadow_dir)
    env = os.environ.get("APEX_SHADOW_DIR", "")
    if env:
        return Path(env)
    raise ConfigError("--shadow-dir or APEX_SHADOW_DIR is required")


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level apex argument parser."""
    parser = argparse.ArgumentParser(
        prog="apex",
        description="Project APEX production CLI.",
    )
    parser.add_argument("--version", action="version", version=f"apex {__version__}")
    sub = parser.add_subparsers(dest="command")

    check_cmd = sub.add_parser(
        "check-config", help="Validate a versioned YAML/JSON configuration file."
    )
    check_cmd.add_argument("path", type=Path, help="Path to YAML or JSON config file.")

    status = sub.add_parser(
        "status", help="Display runtime safety mode, risk limits and shadow health."
    )
    status.add_argument("--shadow-dir", type=Path, default=None)
    status.add_argument("--json", action="store_true", help="Emit JSON.")

    verify = sub.add_parser(
        "verify-ledgers", help="Verify ledger hash chains and anchors."
    )
    _shadow_dir_arg(verify)
    verify.add_argument("--anchor-dir", type=Path, default=None)
    verify.add_argument(
        "--gist", action="store_true", help="Verify against secret gist."
    )
    verify.add_argument("--gist-id", default=None)

    for name, helptext in (
        ("backup", "Back up ledgers and anchor their head hashes."),
        ("anchor", "Alias of backup: publish a heads-manifest anchor."),
    ):
        b = sub.add_parser(name, help=helptext)
        _shadow_dir_arg(b)
        b.add_argument("--backend", choices=["local", "gist"], default="local")
        b.add_argument("--anchor-dir", type=Path, default=None)
        b.add_argument("--gist-id", default=None)

    ks = sub.add_parser("kill-switch", help="Engage or release the global kill switch.")
    ks.add_argument("action", choices=["engage", "release", "status"])
    _shadow_dir_arg(ks)
    ks.add_argument("--reason", default="")
    ks.add_argument("--actor", default="cli")
    ks.add_argument(
        "--flatten",
        action="store_true",
        help=(
            "Flatten recorded simulated/paper positions after engaging the halt. "
            "Live broker execution remains hard-locked."
        ),
    )

    susp = sub.add_parser("suspend", help="Suspend new entries for one strategy.")
    susp.add_argument("strategy_id")
    _shadow_dir_arg(susp)
    susp.add_argument("--reason", required=True)
    susp.add_argument("--state", choices=["SUSPEND", "DISABLE"], default="SUSPEND")

    res = sub.add_parser("resume", help="Manually resume a suspended strategy.")
    res.add_argument("strategy_id")
    _shadow_dir_arg(res)
    res.add_argument("--reason", required=True)
    res.add_argument("--actor", default="cli")

    reg = sub.add_parser("registry", help="Model registry list and transitions.")
    reg.add_argument("--registry", type=Path, required=True)
    reg.add_argument("--audit", type=Path, default=None)
    rsub = reg.add_subparsers(dest="registry_command", required=True)
    rl = rsub.add_parser("list", help="List registered models.")
    rl.add_argument(
        "--status", choices=[s.value for s in LifecycleStatus], default=None
    )
    rt = rsub.add_parser("transition", help="Apply a governed lifecycle transition.")
    rt.add_argument("model_id")
    rt.add_argument("--to", required=True, choices=[s.value for s in LifecycleStatus])
    rt.add_argument("--approver", required=True)
    rt.add_argument("--criterion", action="append", default=[])
    rt.add_argument("--evidence", action="append", default=[])
    rt.add_argument("--override-stage-skip", action="store_true")
    rt.add_argument("--override-reason", default="")
    rt.add_argument("--owner-approval-ref", default="")

    rs = sub.add_parser(
        "run-shadow",
        help="Run the config-driven APEX shadow pipeline (no live orders).",
    )
    rs.add_argument("--config", type=Path, required=True)
    rs.add_argument("--once", action="store_true", help="Run one cycle and exit.")
    rs.add_argument("--max-cycles", type=int, default=1)
    rs.add_argument("--poll-interval", type=float, default=0.0)
    rs.add_argument("--json", action="store_true")
    _add_calendar_args(rs)

    rd = sub.add_parser(
        "run-demo",
        help="Run the guarded APEX MT5 DEMO trading runner (requires all 4 guards).",
    )
    rd.add_argument("--config", type=Path, required=True)
    rd.add_argument("--once", action="store_true", help="Run one cycle and exit.")
    rd.add_argument("--max-cycles", type=int, default=1)
    rd.add_argument("--poll-interval", type=float, default=0.0)
    rd.add_argument("--json", action="store_true")
    _add_calendar_args(rd)

    rep = sub.add_parser(
        "replay",
        help="Replay historical bars through the production APEX pipeline.",
    )
    rep.add_argument("--config", type=Path, required=True)
    rep.add_argument("--from", dest="start", required=True, help="Start ISO date/ts")
    rep.add_argument("--to", dest="end", required=True, help="End ISO date/ts")
    rep.add_argument("--json", action="store_true")
    _add_calendar_args(rep)
    add_calendar_commands(sub)
    return parser


def _print(obj: object) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, sort_keys=True, default=str) + "\n")


def _backend(args: argparse.Namespace, shadow_dir: Path) -> AnchorBackend:
    if getattr(args, "backend", "local") == "gist" or getattr(args, "gist", False):
        return SecretGistAnchorBackend(
            gist_id=args.gist_id,
            gist_id_file=shadow_dir / "anchor_gist_id.txt",
        )
    anchor_dir = args.anchor_dir
    if anchor_dir is None:
        raise ConfigError("--anchor-dir is required for the local anchor backend")
    return LocalFileAnchorBackend(anchor_dir)


def _cmd_status(args: argparse.Namespace) -> int:
    settings = ApexSettings()
    interlock = ExecutionInterlock(settings.execution_safety)
    logger = get_logger("apex.cli")
    out: dict[str, Any] = {
        "version": __version__,
        "environment": settings.environment.value,
        "execution_mode": str(interlock.mode),
        "risk_limits": settings.risk.model_dump(),
    }
    out["calendar"] = {
        "snapshot_path": settings.calendar.snapshot_path,
        "fail_safe_mode": settings.calendar.fail_safe_mode,
        "stale_after_seconds": settings.calendar.stale_after_seconds,
    }
    shadow = args.shadow_dir or (
        Path(os.environ["APEX_SHADOW_DIR"])
        if os.environ.get("APEX_SHADOW_DIR")
        else None
    )
    unhealthy = False
    if shadow is not None:
        ledgers = sorted((shadow / "ledgers").glob("*.jsonl"))
        ledger_status = {p.stem: verify_ledger_file(p).valid for p in ledgers}
        now = __import__("datetime").datetime.now(__import__("datetime").UTC)
        hb = HeartbeatCheck(shadow / "heartbeat.json")(now)
        feeds = FeedLivenessCheck(shadow / "heartbeat.json")(now)
        out["shadow_dir"] = str(shadow)
        out["ledgers"] = ledger_status
        out["heartbeat"] = {"status": hb.status.value, "detail": hb.detail}
        out["feeds"] = {"status": feeds.status.value, "detail": feeds.detail}
        out["controls"] = FileRiskControl(shadow).snapshot()
        unhealthy = (
            not all(ledger_status.values())
            or hb.status.value == "UNHEALTHY"
            or feeds.status.value == "UNHEALTHY"
            or bool(out["controls"]["kill_switch"]["active"])
        )
    if args.json:
        _print(out)
    else:
        logger.info(
            "APEX %s status: env=%s execution_mode=%s",
            __version__,
            settings.environment,
            interlock.mode,
        )
        if shadow is not None:
            _print(out)
    return EXIT_CHECK_FAILED if unhealthy else EXIT_OK


def _cmd_verify(args: argparse.Namespace) -> int:
    shadow = _resolve_shadow_dir(args)
    ledgers = sorted((shadow / "ledgers").glob("*.jsonl"))
    results = {}
    ok = bool(ledgers)
    for p in ledgers:
        v = verify_ledger_file(p)
        results[p.stem] = {
            "valid": v.valid,
            "records": v.record_count,
            "error": v.error,
        }
        ok = ok and v.valid
    out: dict[str, Any] = {"ledgers": results}
    if args.anchor_dir is not None or args.gist:
        av = verify_shadow_anchors(shadow, _backend(args, shadow))
        out["anchors"] = {
            "ok": av.ok,
            "anchors_checked": av.anchors_checked,
            "errors": list(av.errors),
        }
        ok = ok and av.ok
    out["ok"] = ok
    _print(out)
    return EXIT_OK if ok else EXIT_CHECK_FAILED


def _cmd_backup(args: argparse.Namespace) -> int:
    shadow = _resolve_shadow_dir(args)
    manifest = anchor_ledgers(shadow, _backend(args, shadow))
    _print(
        {
            "anchored_at_utc": manifest["anchored_at_utc"],
            "ledger_count": manifest["ledger_count"],
            "backend_ref": manifest["backend_ref"],
        }
    )
    return EXIT_OK


def _flatten_shadow_positions(
    shadow_dir: Path, *, reason: str, actor: str
) -> dict[str, Any]:
    """Flatten persisted simulated positions; refuse any live-broker path."""
    settings = ApexSettings()
    interlock = ExecutionInterlock(settings.execution_safety)
    live_unlocked = interlock.mode is ExecutionMode.LIVE_BROKER
    if live_unlocked or settings.execution_safety.live_broker_enabled:
        msg = (
            "kill-switch --flatten refused: live broker execution is not available "
            "for flattening while ExecutionInterlock is unlocked or "
            "live_broker_enabled is True. Wave 2 flattens simulated positions only."
        )
        raise ExecutionInterlockError(msg)

    report = flatten_persisted_oms_positions(
        shadow_dir / "oms_state.json",
        reason=reason,
        actor=actor,
    )
    portfolio_ledger = shadow_dir / "ledgers" / "PORTFOLIO.jsonl"
    ledger_written = False
    if portfolio_ledger.exists():
        HashChainedLedgerStore(portfolio_ledger).append_record(
            "kill_switch_flatten",
            {
                "reason": reason,
                "actor": actor,
                "positions_flattened": len(report.positions_flattened),
                "position_ids": [p.position_id for p in report.positions_flattened],
                "execution_mode": str(interlock.mode),
                "live_broker_unlocked": False,
                "timestamp_utc": datetime.now(UTC).isoformat(),
            },
        )
        ledger_written = True
    return {
        "requested": True,
        "execution_mode": str(interlock.mode),
        "live_broker_unlocked": False,
        "live_broker_report": (
            "Live broker execution is hard-locked; flattened simulated/paper "
            "positions recorded in OMS state."
        ),
        "positions_flattened": len(report.positions_flattened),
        "position_ids": [p.position_id for p in report.positions_flattened],
        "remaining_positions": report.remaining_positions,
        "oms_state_path": report.oms_state_path,
        "oms_audit_written": report.audit_event_written,
        "portfolio_ledger_written": ledger_written,
    }


def _cmd_kill(args: argparse.Namespace) -> int:
    shadow_dir = _resolve_shadow_dir(args)
    adapter = ShadowKillSwitchAdapter(shadow_dir)
    ks: KillSwitch = adapter
    if args.action == "status":
        st = ks.status()
        _print(
            {
                "global_halted": st.global_halted,
                "reason": st.reason,
                "updated_at": st.updated_at.isoformat(),
                "suspended_strategies": sorted(st.suspended_strategies),
            }
        )
        return EXIT_OK
    flatten_report: dict[str, Any] | None = None
    if args.action == "engage":
        st = adapter.halt_all(args.reason, actor=args.actor, flatten=args.flatten)
        if args.flatten:
            flatten_report = _flatten_shadow_positions(
                shadow_dir, reason=args.reason, actor=args.actor
            )
    else:
        st = adapter.release(args.reason, actor=args.actor)
    payload: dict[str, Any] = {
        "kill_switch": {
            "global_halted": st.global_halted,
            "reason": st.reason,
            "updated_at": st.updated_at.isoformat(),
            "suspended_strategies": sorted(st.suspended_strategies),
        },
        "ledgers_recorded": adapter.last_ledgers_recorded,
    }
    if flatten_report is not None:
        payload["flatten"] = flatten_report
    _print(payload)
    return EXIT_OK


def _cmd_registry(args: argparse.Namespace) -> int:
    audit_path = args.audit or args.registry.with_suffix(".audit.jsonl")
    reg = FileModelRegistry(args.registry, HashChainedAuditTrail(audit_path))
    if args.registry_command == "list":
        models = (
            reg.list_by_status(LifecycleStatus(args.status))
            if args.status
            else reg.list_all()
        )
        _print(
            [
                {
                    "model_id": m.model_id,
                    "version": m.version,
                    "status": m.status.value,
                    "pinned_files": len(m.pinned_files),
                }
                for m in models
            ]
        )
        return EXIT_OK
    updated = reg.transition(
        TransitionRequest(
            model_id=args.model_id,
            to_status=LifecycleStatus(args.to),
            approver=args.approver,
            acceptance_criteria=tuple(args.criterion),
            evidence_refs=tuple(args.evidence),
            override_stage_skip=args.override_stage_skip,
            override_reason=args.override_reason,
            owner_approval_ref=args.owner_approval_ref,
        )
    )
    _print({"model_id": updated.model_id, "status": updated.status.value})
    return EXIT_OK


def _require_timezone_aware_iso8601(raw: str, *, flag: str) -> str:
    """Return raw if it is timezone-aware ISO-8601; never invent a timezone."""
    text = raw.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        msg = f"{flag} must be timezone-aware ISO-8601, got {raw!r}"
        raise ConfigError(msg) from exc
    if parsed.tzinfo is None:
        msg = f"{flag} must be timezone-aware ISO-8601; refusing to invent a timezone"
        raise ConfigError(msg)
    return raw


def _apply_calendar_cli_overrides(
    cfg: RuntimeConfig, args: argparse.Namespace
) -> RuntimeConfig:
    """Apply provided calendar CLI flags onto frozen RuntimeConfig.calendar."""
    updates: dict[str, object] = {}
    if args.calendar_snapshot is not None:
        updates["snapshot_path"] = str(args.calendar_snapshot)
        updates["implicit_default"] = False
        updates["enabled"] = True
    if args.calendar_format is not None:
        updates["snapshot_format"] = args.calendar_format
    if args.calendar_csv_source_id is not None:
        updates["csv_source_id"] = args.calendar_csv_source_id
    if args.calendar_csv_refreshed_at is not None:
        updates["csv_refreshed_at"] = _require_timezone_aware_iso8601(
            args.calendar_csv_refreshed_at, flag="--calendar-csv-refreshed-at"
        )
    if args.calendar_stale_after_seconds is not None:
        if args.calendar_stale_after_seconds <= 0.0:
            msg = "--calendar-stale-after-seconds must be > 0"
            raise ConfigError(msg)
        updates["stale_after_seconds"] = args.calendar_stale_after_seconds
    if args.calendar_fail_safe_mode is not None:
        updates["fail_safe_mode"] = args.calendar_fail_safe_mode
    if not updates:
        return cfg
    calendar = cfg.calendar.model_copy(update=updates)
    return cfg.model_copy(update={"calendar": calendar})


def _parse_utc_datetime(raw: str) -> datetime:
    text = raw.strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        return datetime.fromisoformat(f"{text}T00:00:00+00:00")
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _cmd_run_shadow(args: argparse.Namespace) -> int:
    cfg = _apply_calendar_cli_overrides(load_runtime_config(args.config), args)
    if cfg.broker_mode == "demo":
        msg = (
            "apex run-shadow refuses broker_mode='demo'; "
            "use 'apex run-demo' for guarded demo execution."
        )
        raise ConfigError(msg)
    max_cycles = 1 if args.once else args.max_cycles
    reports = run_shadow_loop(
        cfg,
        max_cycles=max_cycles,
        poll_interval_s=args.poll_interval,
    )
    last = reports[-1] if reports else None
    out = {
        "cycles_run": len(reports),
        "equity_usd": last.equity_usd if last is not None else cfg.initial_equity_usd,
        "halted": last.halted if last is not None else False,
        "reconciliation_ok": last.reconciliation_ok if last is not None else True,
        "orders_submitted": sum(len(r.orders_submitted) for r in reports),
        "fills": sum(len(r.fills) for r in reports),
    }
    _print(out)
    return (
        EXIT_CHECK_FAILED
        if (last is not None and not last.reconciliation_ok)
        else EXIT_OK
    )


def _cmd_run_demo(args: argparse.Namespace) -> int:
    cfg = _apply_calendar_cli_overrides(load_runtime_config(args.config), args)
    if cfg.broker_mode != "demo":
        msg = (
            "apex run-demo requires broker_mode='demo' in the runtime config; "
            f"got {cfg.broker_mode!r}."
        )
        raise ConfigError(msg)
    max_cycles = 1 if args.once else args.max_cycles
    reports = run_demo_loop(
        cfg,
        max_cycles=max_cycles,
        poll_interval_s=args.poll_interval,
    )
    last = reports[-1] if reports else None
    out = {
        "broker_mode": cfg.broker_mode,
        "cycles_run": len(reports),
        "equity_usd": last.equity_usd if last is not None else cfg.initial_equity_usd,
        "halted": last.halted if last is not None else False,
        "reconciliation_ok": last.reconciliation_ok if last is not None else True,
        "orders_submitted": sum(len(r.orders_submitted) for r in reports),
        "fills": sum(len(r.fills) for r in reports),
    }
    _print(out)
    return (
        EXIT_CHECK_FAILED
        if (last is not None and not last.reconciliation_ok)
        else EXIT_OK
    )


def _cmd_replay(args: argparse.Namespace) -> int:
    cfg = _apply_calendar_cli_overrides(load_runtime_config(args.config), args)
    start = _parse_utc_datetime(args.start)
    end = _parse_utc_datetime(args.end)
    summary = run_replay(cfg, start=start, end=end)
    _print(
        {
            "start": summary.start.isoformat(),
            "end": summary.end.isoformat(),
            "cycles_run": summary.cycles_run,
            "total_signals": summary.total_signals,
            "total_intents": summary.total_intents,
            "total_orders": summary.total_orders,
            "total_fills": summary.total_fills,
            "dq_blocks": summary.dq_blocks,
            "risk_rejections": summary.risk_rejections,
            "halted_cycles": summary.halted_cycles,
            "initial_equity_usd": summary.initial_equity_usd,
            "final_equity_usd": summary.final_equity_usd,
            "reconciliation_failures": summary.reconciliation_failures,
        }
    )
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the APEX CLI and return a POSIX exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    configure_logging()
    logger = get_logger("apex.cli")

    try:
        if args.command == "check-config":
            try:
                settings = load_config_file(args.path)
            except ConfigError as exc:
                logger.error("Configuration validation failed: %s", exc)
                return EXIT_USAGE_OR_CONFIG
            logger.info(
                "Configuration valid (env=%s, broker=%s)",
                settings.environment,
                settings.broker_profile,
            )
            return EXIT_OK
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "verify-ledgers":
            return _cmd_verify(args)
        if args.command in ("backup", "anchor"):
            return _cmd_backup(args)
        if args.command == "kill-switch":
            return _cmd_kill(args)
        if args.command == "suspend":
            adapter = ShadowKillSwitchAdapter(_resolve_shadow_dir(args))
            st = adapter.suspend_strategy(
                args.strategy_id, args.reason, state=args.state
            )
            _print(
                {
                    "strategy_id": args.strategy_id,
                    "changed": adapter.last_changed,
                    "suspended_strategies": sorted(st.suspended_strategies),
                }
            )
            return EXIT_OK
        if args.command == "resume":
            adapter = ShadowKillSwitchAdapter(_resolve_shadow_dir(args))
            st = adapter.resume_strategy(
                args.strategy_id, args.reason, actor=args.actor
            )
            _print(
                {
                    "strategy_id": args.strategy_id,
                    "resumed": adapter.last_changed,
                    "suspended_strategies": sorted(st.suspended_strategies),
                }
            )
            return EXIT_OK
        if args.command == "registry":
            return _cmd_registry(args)
        if args.command == "calendar":
            code, payload = run_calendar_command(args)
            _print(payload)
            return code
        if args.command == "run-shadow":
            return _cmd_run_shadow(args)
        if args.command == "run-demo":
            return _cmd_run_demo(args)
        if args.command == "replay":
            return _cmd_replay(args)
    except ConfigError as exc:
        logger.error("%s", exc)
        return EXIT_USAGE_OR_CONFIG
    except (
        GovernanceError,
        ControlStateError,
        AnchorError,
        ApexError,
        ExecutionInterlockError,
    ) as exc:
        logger.error("%s: %s", type(exc).__name__, exc)
        return EXIT_CHECK_FAILED

    parser.print_help()
    return EXIT_OK
