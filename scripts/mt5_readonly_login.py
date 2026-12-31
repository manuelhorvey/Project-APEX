#!/workspace/mt5/bridge/.venv/bin/python
"""Log the MT5 demo terminal in through the read-only bridge.

Uses APEX_MT5_INVESTOR_PASSWORD from the environment and login/server from
/workspace/mt5/bridge/apex_mt5.env when those variables are unset.
Never prints the password.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Protocol, cast


class _Client(Protocol):
    def terminal_info(self) -> object: ...
    def account_info(self) -> object: ...
    def initialize_from_env(self) -> object: ...


def _load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        if key in {"APEX_MT5_LOGIN", "APEX_MT5_SERVER"} and not os.environ.get(key):
            os.environ[key] = value.strip().strip('"').strip("'")


def _as_dict(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    return {
        "connected": getattr(value, "connected", None),
        "login": getattr(value, "login", None),
        "equity": getattr(value, "equity", None),
        "trade_mode": getattr(value, "trade_mode", None),
        "trade_allowed": getattr(value, "trade_allowed", None),
    }


def _snapshot(client: object) -> dict[str, object]:
    terminal = _as_dict(cast("_Client", client).terminal_info())
    account = _as_dict(cast("_Client", client).account_info())
    equity = account.get("equity")
    try:
        equity_f = float(str(equity)) if equity is not None else 0.0
    except (TypeError, ValueError):
        equity_f = 0.0
    return {
        "connected": terminal.get("connected") is True,
        "login": account.get("login"),
        "trade_mode": account.get("trade_mode"),
        "equity": equity_f,
        "trade_allowed": terminal.get("trade_allowed"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bridge-dir", type=Path, default=Path("/workspace/mt5/bridge")
    )
    parser.add_argument("--timeout-seconds", type=float, default=45.0)
    parser.add_argument("--expected-login", type=int, default=436921728)
    args = parser.parse_args()

    _load_env_file(args.bridge_dir / "apex_mt5.env")
    if not os.environ.get("APEX_MT5_INVESTOR_PASSWORD"):
        print("ERROR: APEX_MT5_INVESTOR_PASSWORD is not set.", file=sys.stderr)
        return 1
    if not os.environ.get("APEX_MT5_LOGIN"):
        print("ERROR: APEX_MT5_LOGIN is not set.", file=sys.stderr)
        return 1

    sys.path.insert(0, str(args.bridge_dir))
    import apex_mt5  # type: ignore[import-not-found]

    client = apex_mt5.MT5Client()
    deadline = time.monotonic() + args.timeout_seconds
    last: dict[str, object] = {"connected": False, "equity": 0.0, "login": None}
    logged_in = False
    while time.monotonic() < deadline:
        try:
            last = _snapshot(client)
            if (
                last["connected"]
                and float(str(last["equity"])) > 0.0
                and int(str(last["login"] or 0)) == args.expected_login
            ):
                print(
                    "mt5 login ok "
                    f"connected=true login={last['login']} "
                    f"trade_mode={last['trade_mode']} equity={last['equity']:.2f}"
                )
                return 0
            if not logged_in:
                result = cast("_Client", client).initialize_from_env()
                logged_in = True
                ok = bool(result.get("ok")) if isinstance(result, dict) else False
                stage = result.get("stage") if isinstance(result, dict) else "unknown"
                print(f"mt5 login attempt ok={ok} stage={stage}")
        except Exception as exc:
            print(f"mt5 login probe failed: {type(exc).__name__}", file=sys.stderr)
        time.sleep(2.0)

    print(
        "ERROR: MT5 demo login not verified "
        f"connected={last.get('connected')} login={last.get('login')} "
        f"equity={last.get('equity')}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
