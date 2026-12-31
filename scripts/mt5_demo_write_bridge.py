"""Standalone Wine-side entrypoint for the isolated MT5 DEMO write bridge.

Shipped DISABLED. Refuses to start unless ALL of the following are explicitly
provided in the environment:
- APEX_DEMO_ORDERS_ENABLED=1
- APEX_MT5_DEMO_ALLOWLIST_LOGINS=<comma-separated integer logins>
- APEX_RISK_SIGNING_KEY=<non-empty HMAC-SHA256 key shared with IndependentRiskAuthority>

Binds to 127.0.0.1:18813 by default and refuses port 18812 so the read-only
shadow data bridge is never affected.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path

from apex.execution import (
    DEFAULT_WRITE_BRIDGE_HOST,
    DEFAULT_WRITE_BRIDGE_PORT,
    READ_ONLY_BRIDGE_PORT,
    Mt5DemoWriteBridgeServer,
    Mt5DemoWriteBridgeService,
    Mt5WriteBridgeConfig,
    RiskDecisionVerifier,
)


def parse_allowed_logins(raw: str) -> frozenset[int]:
    """Parse comma-separated integer MT5 demo login IDs."""
    items = [part.strip() for part in raw.split(",") if part.strip()]
    if not items:
        msg = "APEX_MT5_DEMO_ALLOWLIST_LOGINS must list at least one demo login."
        raise ValueError(msg)
    return frozenset(int(item) for item in items)


def build_config_from_env(
    *,
    host: str = DEFAULT_WRITE_BRIDGE_HOST,
    port: int = DEFAULT_WRITE_BRIDGE_PORT,
) -> tuple[Mt5WriteBridgeConfig, bytes]:
    """Validate mandatory startup env vars and return (config, signing_key)."""
    if os.environ.get("APEX_DEMO_ORDERS_ENABLED", "").strip() != "1":
        msg = (
            "Refusing to start MT5 demo write bridge: "
            "APEX_DEMO_ORDERS_ENABLED must be set to '1'."
        )
        raise SystemExit(msg)

    if port == READ_ONLY_BRIDGE_PORT:
        msg = (
            f"Refusing to bind write bridge to read-only port {READ_ONLY_BRIDGE_PORT}."
        )
        raise SystemExit(msg)

    raw_logins = os.environ.get("APEX_MT5_DEMO_ALLOWLIST_LOGINS", "")
    allowed_logins = parse_allowed_logins(raw_logins)

    signing_key_str = os.environ.get("APEX_RISK_SIGNING_KEY", "").strip()
    if not signing_key_str:
        msg = (
            "Refusing to start MT5 demo write bridge: "
            "APEX_RISK_SIGNING_KEY must be set."
        )
        raise SystemExit(msg)

    max_age = float(os.environ.get("APEX_RISK_DECISION_MAX_AGE_SECONDS", "300"))
    cfg = Mt5WriteBridgeConfig(
        host=host,
        port=port,
        allowed_logins=allowed_logins,
        max_decision_age_seconds=max_age,
    )
    return cfg, signing_key_str.encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    """Start the MT5 DEMO write bridge server (runs in Wine Windows Python)."""
    parser = argparse.ArgumentParser(
        description="APEX isolated MT5 DEMO write bridge (default 127.0.0.1:18813)."
    )
    parser.add_argument("--host", default=DEFAULT_WRITE_BRIDGE_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_WRITE_BRIDGE_PORT)
    parser.add_argument(
        "--wine-patch-dir",
        default=r"Z:\workspace\mt5\bridge\win",
        help="Directory containing patch_wine_mt5.py when running under Wine.",
    )
    args = parser.parse_args(argv)

    config, signing_key = build_config_from_env(host=args.host, port=args.port)

    patch_dir = Path(args.wine_patch_dir)
    if patch_dir.exists() and str(patch_dir) not in sys.path:
        sys.path.insert(0, str(patch_dir))
    with contextlib.suppress(ImportError):
        import patch_wine_mt5  # type: ignore[import-not-found]  # noqa: F401

    import MetaTrader5 as mt5  # type: ignore[import-not-found]

    terminal_path = os.environ.get(
        "APEX_MT5_TERMINAL",
        r"Z:\workspace\mt5\terminal-data\terminal64.exe",
    )
    if not mt5.initialize(path=terminal_path, portable=True, timeout=60000):
        sys.stderr.write(
            f"[apex-demo-write-bridge] mt5.initialize failed: {mt5.last_error()}\n"
        )
        return 1

    verifier = RiskDecisionVerifier(
        signing_key,
        max_decision_age_seconds=config.max_decision_age_seconds,
        authority_id=config.authority_id,
    )
    service = Mt5DemoWriteBridgeService(mt5, config, verifier)
    server = Mt5DemoWriteBridgeServer(service)
    sys.stdout.write(
        f"[apex-demo-write-bridge] listening on {config.host}:{config.port} "
        f"(allowed_logins={sorted(config.allowed_logins)})\n"
    )
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        mt5.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
