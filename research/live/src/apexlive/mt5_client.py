"""Bridge factory and active health probe for the read-only MT5 bridge.

Loads the Linux client shipped with the MT5 runtime (/workspace/mt5/bridge/apex_mt5.py).
The bridge rejects every trading function; this module never calls one.
Production shadow defaults to port 18812; batch/history exports use port 18813.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

BRIDGE_CLIENT_DIR = Path(os.environ.get("APEX_MT5_CLIENT_DIR", "/workspace/mt5/bridge"))
DEFAULT_BRIDGE_HOST = os.environ.get("APEX_MT5_BRIDGE_HOST", "127.0.0.1")
DEFAULT_BRIDGE_PORT = int(os.environ.get("APEX_MT5_BRIDGE_PORT", "18812"))
DEFAULT_BATCH_BRIDGE_PORT = int(os.environ.get("APEX_MT5_BATCH_BRIDGE_PORT", "18813"))
DEFAULT_BRIDGE_TIMEOUT_S = float(os.environ.get("APEX_MT5_BRIDGE_TIMEOUT", "15.0"))


def _import_apex_mt5() -> Any:
    if str(BRIDGE_CLIENT_DIR) not in sys.path:
        sys.path.insert(0, str(BRIDGE_CLIENT_DIR))
    import apex_mt5  # type: ignore[import-not-found]

    return apex_mt5


def bridge_factory(
    *,
    host: str | None = None,
    port: int | None = None,
    timeout_s: float | None = None,
    max_retries: int = 3,
    backoff_base_s: float = 0.5,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> Any:
    """Connect to the read-only MT5 bridge with a sane timeout and bounded retries."""
    h = host or os.environ.get("APEX_MT5_BRIDGE_HOST", DEFAULT_BRIDGE_HOST)
    p = port if port is not None else int(os.environ.get("APEX_MT5_BRIDGE_PORT", "18812"))
    t = (
        timeout_s
        if timeout_s is not None
        else float(os.environ.get("APEX_MT5_BRIDGE_TIMEOUT", str(DEFAULT_BRIDGE_TIMEOUT_S)))
    )
    mod = _import_apex_mt5()
    last_exc: Exception | None = None
    for attempt in range(max(1, max_retries)):
        try:
            try:
                return mod.connect(host=h, port=p, timeout=t)
            except TypeError:
                return mod.MT5Client(host=h, port=p, timeout=t)
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                sleep_fn(backoff_base_s * (2**attempt))
    raise RuntimeError(
        f"Failed to connect to MT5 bridge {h}:{p} after {max_retries} attempts: {last_exc}"
    )


def check_bridge_health(
    *,
    host: str | None = None,
    port: int | None = None,
    timeout_s: float = 5.0,
    reference_symbol: str = "BTCUSD",
    connector: Callable[..., Any] | None = None,
) -> tuple[bool, str]:
    """Active read probe against the MT5 bridge (detects hung bridges, not just closed ports)."""
    conn_fn = connector or bridge_factory
    client: Any = None
    try:
        client = conn_fn(host=host, port=port, timeout_s=timeout_s, max_retries=1)
        ti = client.terminal_info()
        if not ti:
            return False, "terminal_info returned empty/None"
        if isinstance(ti, dict) and ti.get("connected") is False:
            return False, "terminal reports connected=False"
        tick = client.symbol_info_tick(reference_symbol)
        if tick is None:
            return False, f"symbol_info_tick({reference_symbol}) returned None"
        return True, "ok"
    except Exception as exc:
        return False, str(exc)
    finally:
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX read-only MT5 bridge health check.")
    parser.add_argument("--health-check", action="store_true", required=True)
    parser.add_argument("--host", default=DEFAULT_BRIDGE_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_BRIDGE_PORT)
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("--symbol", default="BTCUSD")
    args = parser.parse_args()
    ok, msg = check_bridge_health(
        host=args.host,
        port=args.port,
        timeout_s=args.timeout,
        reference_symbol=args.symbol,
    )
    print(f"mt5_bridge_health ok={ok} port={args.port} detail={msg}")
    if ok:
        sys.exit(0)
    # A responsive bridge reporting a broker disconnect is distinct from a failed bridge.
    sys.exit(3 if msg == "terminal reports connected=False" else 1)


if __name__ == "__main__":
    main()
