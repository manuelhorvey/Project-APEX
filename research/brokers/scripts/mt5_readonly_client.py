"""Minimal Linux client for the APEX read-only MT5 bridge (127.0.0.1:18812).

Research only. The bridge exposes a whitelist of read-only MetaTrader5 functions;
this client additionally refuses every trading call locally. The password is read
from the environment by the Wine-side bridge and is never handled here.

Requires ``rpyc`` (available in the bridge environment
``/workspace/mt5/bridge/.venv``). Timestamps returned by MT5 are broker SERVER
time; see ``research/brokers/server-timezone.md``.
"""

from __future__ import annotations

import datetime as dt
import os

DEFAULT_HOST = os.environ.get("APEX_MT5_BRIDGE_HOST", "127.0.0.1")
DEFAULT_PORT = int(os.environ.get("APEX_MT5_BRIDGE_PORT", "18812"))
DEFAULT_BATCH_PORT = int(os.environ.get("APEX_MT5_BATCH_BRIDGE_PORT", "18813"))
DEFAULT_TIMEOUT_S = float(os.environ.get("APEX_MT5_BRIDGE_TIMEOUT", "30.0"))

TRADING_PREFIXES = ("order_send", "order_check", "market_book")


class BridgeError(RuntimeError):
    """Raised when the bridge cannot be reached or returns an error."""


def _plain(obj: object) -> object:
    """Copy rpyc netrefs into ordinary Python containers."""
    if isinstance(obj, dict) or hasattr(obj, "items"):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


class ReadOnlyBridgeClient:
    """Read-only subset of the MetaTrader5 API over the RPyC bridge."""

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        import rpyc  # local import: optional dependency

        self._conn = rpyc.connect(
            host,
            port,
            config={
                "allow_public_attrs": True,
                "allow_pickle": False,
                "sync_request_timeout": 900,
            },
        )
        self._root = self._conn.root
        if self._root.ping() != "apex-mt5-bridge":
            raise BridgeError(f"unexpected service on {host}:{port}")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> ReadOnlyBridgeClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def initialize_from_env(self) -> dict[str, object]:
        login = os.environ.get("APEX_MT5_LOGIN", "436921728")
        server = os.environ.get("APEX_MT5_SERVER", "Exness-MT5Trial9")
        res = _plain(self._root.initialize(login=int(login), server=server))
        if not res.get("ok"):
            raise BridgeError(f"initialize failed: {res}")
        return dict(res)

    def call(self, name: str, *args: object, **kwargs: object) -> object:
        if name.startswith(TRADING_PREFIXES):
            raise PermissionError(
                f"{name} is disabled: the APEX MT5 bridge is read-only"
            )
        return _plain(self._root.call(name, list(args), dict(kwargs)))

    def last_error(self) -> object:
        return self.call("last_error")

    def account_info(self) -> dict[str, object]:
        return dict(self.call("account_info"))

    def terminal_info(self) -> dict[str, object]:
        return dict(self.call("terminal_info"))

    def symbol_info(self, symbol: str) -> dict[str, object] | None:
        res = self.call("symbol_info", symbol)
        return None if res is None else dict(res)

    def symbol_info_tick(self, symbol: str) -> dict[str, object] | None:
        res = self.call("symbol_info_tick", symbol)
        return None if res is None else dict(res)

    def symbol_select(self, symbol: str, enable: bool = True) -> bool:
        return bool(self.call("symbol_select", symbol, enable))

    def rates_frame(self, payload: object) -> object:
        import pandas as pd

        if payload is None:
            return None
        if isinstance(payload, dict) and payload.get("__ndarray__"):
            df = pd.DataFrame(payload["rows"], columns=payload["columns"])
        else:
            df = pd.DataFrame(payload)
        if "time" in df.columns and len(df):
            # Epoch seconds interpreted as UTC give the SERVER wall clock labelled UTC.
            df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        return df

    def copy_rates_range(
        self, symbol: str, timeframe: str, start: dt.datetime, end: dt.datetime
    ) -> object:
        """Bars in [start, end] where start/end are SERVER wall-clock times."""
        payload = self.call(
            "copy_rates_range",
            symbol,
            timeframe,
            int(start.replace(tzinfo=dt.UTC).timestamp()),
            int(end.replace(tzinfo=dt.UTC).timestamp()),
        )
        return self.rates_frame(payload)

    def copy_rates_from_pos(
        self, symbol: str, timeframe: str, start_pos: int, count: int
    ) -> object:
        payload = self.call("copy_rates_from_pos", symbol, timeframe, start_pos, count)
        return self.rates_frame(payload)
