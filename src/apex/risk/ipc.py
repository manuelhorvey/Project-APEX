"""Standalone IPC server, client, and CLI for the Independent Risk Authority.

Uses Python standard library only (Unix domain sockets + JSON-lines stdio) so
the risk authority can run as an isolated OS process that strategy or execution
processes cannot tamper with or bypass.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import socket
import sys
import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

from apex.domain import (
    OrderIntent,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
)
from apex.portfolio import PortfolioState
from apex.risk.authority import IndependentRiskAuthority
from apex.risk.interfaces import RiskAuthority
from apex.risk.kill_switch import FileKillSwitch

__all__ = [
    "RiskAuthorityClient",
    "RiskAuthorityServer",
    "decision_from_dict",
    "decision_to_dict",
    "dispatch_rpc_request",
    "intent_from_dict",
    "intent_to_dict",
    "main",
    "portfolio_state_from_dict",
    "portfolio_state_to_dict",
    "serve_stdio",
]


def intent_to_dict(intent: OrderIntent) -> dict[str, object]:
    """Serialize `OrderIntent` to a JSON-compatible dictionary."""
    return {
        "intent_id": intent.intent_id,
        "strategy_id": intent.strategy_id,
        "symbol": intent.symbol,
        "side": intent.side.value,
        "order_type": intent.order_type.value,
        "lots": intent.lots,
        "entry_price": intent.entry_price,
        "stop_price": intent.stop_price,
        "target_price": intent.target_price,
        "risk_usd": intent.risk_usd,
        "created_at": intent.created_at.astimezone(UTC).isoformat(),
        "correlation_id": intent.correlation_id,
        "signal_id": intent.signal_id,
        "portfolio_weight": intent.portfolio_weight,
        "reduce_only": bool(intent.reduce_only),
        "reduce_position_id": intent.reduce_position_id,
    }


def intent_from_dict(data: Mapping[str, object]) -> OrderIntent:
    """Deserialize `OrderIntent` from a JSON dictionary."""
    raw_target = data.get("target_price")
    return OrderIntent(
        intent_id=str(data["intent_id"]),
        strategy_id=str(data["strategy_id"]),
        symbol=str(data["symbol"]),
        side=Side(str(data["side"])),
        order_type=OrderType(str(data["order_type"])),
        lots=float(str(data["lots"])),
        entry_price=float(str(data["entry_price"])),
        stop_price=float(str(data["stop_price"])),
        target_price=float(str(raw_target)) if raw_target is not None else None,
        risk_usd=float(str(data["risk_usd"])),
        created_at=datetime.fromisoformat(str(data["created_at"])),
        correlation_id=str(data.get("correlation_id", "")),
        signal_id=str(data.get("signal_id", "")),
        portfolio_weight=float(str(data.get("portfolio_weight", 0.0))),
        reduce_only=data.get("reduce_only", False) is True,
        reduce_position_id=str(data.get("reduce_position_id", "") or ""),
    )


def portfolio_state_to_dict(state: PortfolioState) -> dict[str, object]:
    """Serialize `PortfolioState` to a JSON-compatible dictionary."""
    return {
        "timestamp": state.timestamp.astimezone(UTC).isoformat(),
        "equity_usd": state.equity_usd,
        "peak_equity_usd": state.peak_equity_usd,
        "daily_pnl_usd": state.daily_pnl_usd,
        "rolling_5d_dd_pct": state.rolling_5d_dd_pct,
        "rolling_20d_dd_pct": state.rolling_20d_dd_pct,
        "open_positions": [
            {
                "position_id": p.position_id,
                "strategy_id": p.strategy_id,
                "symbol": p.symbol,
                "side": p.side.value,
                "lots": p.lots,
                "entry_price": p.entry_price,
                "opened_at": p.opened_at.astimezone(UTC).isoformat(),
                "stop_price": p.stop_price,
                "target_price": p.target_price,
                "unrealized_pnl_usd": p.unrealized_pnl_usd,
                "accumulated_swap_usd": p.accumulated_swap_usd,
                "signal_id": p.signal_id,
                "intent_id": p.intent_id,
                "risk_decision_id": p.risk_decision_id,
                "fill_id": p.fill_id,
                "portfolio_weight": p.portfolio_weight,
            }
            for p in state.open_positions
        ],
    }


def portfolio_state_from_dict(data: Mapping[str, object]) -> PortfolioState:
    """Deserialize `PortfolioState` from a JSON dictionary."""
    raw_positions = data.get("open_positions", [])
    if not isinstance(raw_positions, list):
        msg = "open_positions must be a list"
        raise ValueError(msg)
    positions: list[Position] = []
    for item in raw_positions:
        if not isinstance(item, Mapping):
            msg = "Each open_position must be a mapping"
            raise ValueError(msg)
        raw_tp = item.get("target_price")
        positions.append(
            Position(
                position_id=str(item["position_id"]),
                strategy_id=str(item["strategy_id"]),
                symbol=str(item["symbol"]),
                side=Side(str(item["side"])),
                lots=float(str(item["lots"])),
                entry_price=float(str(item["entry_price"])),
                opened_at=datetime.fromisoformat(str(item["opened_at"])),
                stop_price=float(str(item["stop_price"])),
                target_price=float(str(raw_tp)) if raw_tp is not None else None,
                unrealized_pnl_usd=float(str(item.get("unrealized_pnl_usd", 0.0))),
                accumulated_swap_usd=float(str(item.get("accumulated_swap_usd", 0.0))),
                signal_id=str(item.get("signal_id", "")),
                intent_id=str(item.get("intent_id", "")),
                risk_decision_id=str(item.get("risk_decision_id", "")),
                fill_id=str(item.get("fill_id", "")),
                portfolio_weight=float(str(item.get("portfolio_weight", 0.0))),
            )
        )
    return PortfolioState(
        timestamp=datetime.fromisoformat(str(data["timestamp"])),
        equity_usd=float(str(data["equity_usd"])),
        peak_equity_usd=float(str(data["peak_equity_usd"])),
        open_positions=tuple(positions),
        daily_pnl_usd=float(str(data.get("daily_pnl_usd", 0.0))),
        rolling_5d_dd_pct=float(str(data.get("rolling_5d_dd_pct", 0.0))),
        rolling_20d_dd_pct=float(str(data.get("rolling_20d_dd_pct", 0.0))),
    )


def decision_to_dict(decision: RiskDecision) -> dict[str, object]:
    """Serialize `RiskDecision` to a JSON-compatible dictionary."""
    return {
        "decision_id": decision.decision_id,
        "intent_id": decision.intent_id,
        "verdict": decision.verdict.value,
        "decided_at": decision.decided_at.astimezone(UTC).isoformat(),
        "reasons": list(decision.reasons),
        "approved_lots": decision.approved_lots,
        "authority_signature": decision.authority_signature,
    }


def decision_from_dict(data: Mapping[str, object]) -> RiskDecision:
    """Deserialize `RiskDecision` from a JSON dictionary."""
    raw_reasons = data.get("reasons", [])
    if not isinstance(raw_reasons, list):
        msg = "reasons must be a list"
        raise ValueError(msg)
    return RiskDecision(
        decision_id=str(data["decision_id"]),
        intent_id=str(data["intent_id"]),
        verdict=RiskVerdict(str(data["verdict"])),
        decided_at=datetime.fromisoformat(str(data["decided_at"])),
        reasons=tuple(str(r) for r in raw_reasons),
        approved_lots=float(str(data.get("approved_lots", 0.0))),
        authority_signature=str(data.get("authority_signature", "")),
    )


def dispatch_rpc_request(
    authority: IndependentRiskAuthority,
    request: Mapping[str, object],
) -> dict[str, object]:
    """Handle one JSON-RPC request against an `IndependentRiskAuthority`."""
    method = str(request.get("method", ""))
    params = request.get("params", {})
    if not isinstance(params, Mapping):
        return {"ok": False, "error": "params must be a JSON object"}

    try:
        if method == "ping":
            return {
                "ok": True,
                "result": {
                    "authority_id": authority.authority_id,
                    "state_corrupted": authority.is_state_corrupted,
                },
            }
        if method == "status":
            ks = authority.kill_switch.status()
            return {
                "ok": True,
                "result": {
                    "authority_id": authority.authority_id,
                    "state_corrupted": authority.is_state_corrupted,
                    "kill_switch": {
                        "global_halted": ks.global_halted,
                        "reason": ks.reason,
                        "updated_at": ks.updated_at.astimezone(UTC).isoformat(),
                        "suspended_strategies": sorted(ks.suspended_strategies),
                    },
                    "metrics": authority.metrics.snapshot(),
                },
            }
        if method == "evaluate":
            raw_intent = params.get("intent")
            raw_portfolio = params.get("portfolio_state")
            if not isinstance(raw_intent, Mapping) or not isinstance(
                raw_portfolio, Mapping
            ):
                return {
                    "ok": False,
                    "error": "evaluate requires intent and portfolio_state objects",
                }
            intent = intent_from_dict(raw_intent)
            portfolio = portfolio_state_from_dict(raw_portfolio)
            raw_fx = params.get("fx_to_usd")
            fx_map = (
                {str(k): float(str(v)) for k, v in raw_fx.items()}
                if isinstance(raw_fx, Mapping)
                else None
            )
            decision = authority.evaluate_with_context(
                intent, portfolio, fx_to_usd=fx_map
            )
            return {"ok": True, "result": decision_to_dict(decision)}
        if method == "halt_all":
            reason = str(params.get("reason", "ipc_halt"))
            ks = authority.kill_switch.halt_all(reason)
            return {
                "ok": True,
                "result": {
                    "global_halted": ks.global_halted,
                    "reason": ks.reason,
                },
            }
        if method == "release":
            reason = str(params.get("reason", "ipc_release"))
            ks = authority.kill_switch.release(reason)
            return {
                "ok": True,
                "result": {
                    "global_halted": ks.global_halted,
                    "reason": ks.reason,
                },
            }
        if method == "suspend_strategy":
            strategy_id = str(params["strategy_id"])
            reason = str(params.get("reason", "ipc_suspend"))
            ks = authority.kill_switch.suspend_strategy(strategy_id, reason)
            return {
                "ok": True,
                "result": {
                    "suspended_strategies": sorted(ks.suspended_strategies),
                },
            }
        if method == "resume_strategy":
            strategy_id = str(params["strategy_id"])
            reason = str(params.get("reason", "ipc_resume"))
            ks = authority.kill_switch.resume_strategy(strategy_id, reason)
            return {
                "ok": True,
                "result": {
                    "suspended_strategies": sorted(ks.suspended_strategies),
                },
            }
        return {"ok": False, "error": f"Unknown RPC method: {method!r}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def serve_stdio(
    authority: IndependentRiskAuthority,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Serve newline-delimited JSON-RPC requests over stdin/stdout."""
    in_stream = stdin if stdin is not None else sys.stdin
    out_stream = stdout if stdout is not None else sys.stdout
    for line in in_stream:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            req = json.loads(stripped)
            if not isinstance(req, Mapping):
                resp: dict[str, object] = {
                    "ok": False,
                    "error": "Request must be a JSON object",
                }
            else:
                resp = dispatch_rpc_request(authority, req)
        except json.JSONDecodeError as exc:
            resp = {"ok": False, "error": f"Invalid JSON: {exc}"}
        out_stream.write(json.dumps(resp, sort_keys=True) + "\n")
        out_stream.flush()
    return 0


class RiskAuthorityServer:
    """Local Unix-domain-socket IPC server hosting an `IndependentRiskAuthority`."""

    def __init__(
        self,
        authority: IndependentRiskAuthority,
        socket_path: Path,
    ) -> None:
        self._authority = authority
        self._socket_path = socket_path
        self._stop_event = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    @property
    def socket_path(self) -> Path:
        """Return the Unix domain socket path."""
        return self._socket_path

    def start_background(self) -> None:
        """Bind the Unix socket and start serving requests in a daemon thread."""
        self._socket_path.parent.mkdir(parents=True, exist_ok=True)
        self._socket_path.unlink(missing_ok=True)
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(str(self._socket_path))
        sock.listen(16)
        sock.settimeout(0.2)
        self._sock = sock
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._serve_loop,
            name="apex-risk-ipc-server",
            daemon=True,
        )
        self._thread.start()

    def _serve_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop_event.is_set():
            try:
                conn, _ = sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                self._handle_connection(conn)

    def _handle_connection(self, conn: socket.socket) -> None:
        with (
            conn.makefile("r", encoding="utf-8") as reader,
            conn.makefile("w", encoding="utf-8") as writer,
        ):
            line = reader.readline()
            if not line:
                return
            try:
                req = json.loads(line)
                resp = (
                    dispatch_rpc_request(self._authority, req)
                    if isinstance(req, Mapping)
                    else {"ok": False, "error": "Request must be a JSON object"}
                )
            except json.JSONDecodeError as exc:
                resp = {"ok": False, "error": f"Invalid JSON: {exc}"}
            writer.write(json.dumps(resp, sort_keys=True) + "\n")
            writer.flush()

    def stop(self) -> None:
        """Stop serving and remove the Unix socket file."""
        self._stop_event.set()
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self._socket_path.unlink(missing_ok=True)


class RiskAuthorityClient(RiskAuthority):
    """Fail-closed Unix-socket IPC client implementing the `RiskAuthority` protocol."""

    def __init__(
        self,
        socket_path: Path,
        *,
        timeout_seconds: float = 5.0,
        fx_to_usd: Mapping[str, float] | None = None,
    ) -> None:
        self._socket_path = socket_path
        self._timeout = timeout_seconds
        self._fx_to_usd = dict(fx_to_usd) if fx_to_usd is not None else None

    def call(
        self,
        method: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        """Send a single JSON-RPC call over the Unix socket and return the response."""
        payload = (
            json.dumps(
                {"method": method, "params": dict(params or {})},
                sort_keys=True,
            )
            + "\n"
        )
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(self._timeout)
                sock.connect(str(self._socket_path))
                sock.sendall(payload.encode("utf-8"))
                with sock.makefile("r", encoding="utf-8") as reader:
                    line = reader.readline()
            if not line:
                msg = "Empty response from risk authority IPC server"
                raise RiskVetoError(msg)
            resp = json.loads(line)
            if not isinstance(resp, dict):
                msg = "Malformed response from risk authority IPC server"
                raise RiskVetoError(msg)
            return resp
        except (OSError, json.JSONDecodeError) as exc:
            msg = f"Risk authority IPC unreachable (fail-closed): {exc}"
            raise RiskVetoError(msg) from exc

    def evaluate(
        self,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
    ) -> RiskDecision:
        """Request a binding `RiskDecision` from the remote risk-authority process."""
        params: dict[str, object] = {
            "intent": intent_to_dict(intent),
            "portfolio_state": portfolio_state_to_dict(portfolio_state),
        }
        if self._fx_to_usd is not None:
            params["fx_to_usd"] = dict(self._fx_to_usd)
        resp = self.call("evaluate", params)
        if not resp.get("ok"):
            msg = f"Risk authority IPC error: {resp.get('error', 'unknown')}"
            raise RiskVetoError(msg)
        result = resp.get("result")
        if not isinstance(result, Mapping):
            msg = "Risk authority IPC returned invalid decision payload"
            raise RiskVetoError(msg)
        return decision_from_dict(result)


def build_cli_parser() -> argparse.ArgumentParser:
    """Create CLI parser for kill-switch and risk-authority operational commands."""
    parser = argparse.ArgumentParser(
        prog="apex-risk",
        description=(
            "Project APEX Independent Risk Authority CLI & kill-switch control."
        ),
    )
    parser.add_argument(
        "--state-dir",
        type=Path,
        required=True,
        help="Directory holding kill_switch.json and risk_state.json.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show kill-switch status.")

    p_halt = sub.add_parser("halt", help="Engage global kill switch.")
    p_halt.add_argument("--reason", required=True)
    p_halt.add_argument("--actor", default="cli")

    p_clear = sub.add_parser("clear-halt", help="Clear global kill switch.")
    p_clear.add_argument("--reason", required=True)
    p_clear.add_argument("--actor", default="cli")

    p_susp = sub.add_parser("suspend", help="Suspend a single strategy.")
    p_susp.add_argument("--strategy-id", required=True)
    p_susp.add_argument("--reason", required=True)
    p_susp.add_argument("--actor", default="cli")

    p_res = sub.add_parser("resume", help="Resume a suspended strategy.")
    p_res.add_argument("--strategy-id", required=True)
    p_res.add_argument("--reason", required=True)
    p_res.add_argument("--actor", default="cli")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for standalone risk-authority kill-switch management."""
    parser = build_cli_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    ks = FileKillSwitch(args.state_dir / "kill_switch.json")

    if args.command == "status":
        st = ks.status()
    elif args.command == "halt":
        st = ks.halt_all(args.reason, actor=args.actor)
    elif args.command == "clear-halt":
        st = ks.clear_halt(args.reason, actor=args.actor)
    elif args.command == "suspend":
        st = ks.suspend_strategy(args.strategy_id, args.reason, actor=args.actor)
    elif args.command == "resume":
        st = ks.resume_strategy(args.strategy_id, args.reason, actor=args.actor)
    else:  # pragma: no cover — enforced by argparse required subparser
        return 2

    output = {
        "global_halted": st.global_halted,
        "reason": st.reason,
        "updated_at": st.updated_at.astimezone(UTC).isoformat(),
        "suspended_strategies": sorted(st.suspended_strategies),
    }
    sys.stdout.write(json.dumps(output, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
