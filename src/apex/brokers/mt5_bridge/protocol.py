"""Length-prefixed JSON wire framing and transport contracts for the MT5 bridge."""

from __future__ import annotations

import contextlib
import importlib
import json
import socket
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from apex.domain import BrokerError

__all__ = [
    "HEADER_STRUCT",
    "MAX_FRAME_BYTES",
    "BridgeTimeoutError",
    "BridgeTransport",
    "BridgeTransportError",
    "RpcRequest",
    "RpcResponse",
    "RpycBridgeTransport",
    "TcpBridgeTransport",
    "decode_frame",
    "encode_frame",
    "read_frame",
    "write_frame",
]

HEADER_STRUCT = struct.Struct("!I")
MAX_FRAME_BYTES: int = 16 * 1024 * 1024  # 16 MiB


class BridgeTransportError(BrokerError):
    """Raised when the MT5 bridge transport fails or disconnects."""


class BridgeTimeoutError(BridgeTransportError, TimeoutError):
    """Raised when an MT5 bridge RPC request exceeds its timeout."""


@dataclass(frozen=True, slots=True)
class RpcRequest:
    """Framed RPC request sent to the read-only MT5 bridge."""

    action: str
    method: str = ""
    args: tuple[object, ...] = ()
    kwargs: Mapping[str, object] = field(default_factory=dict)
    request_id: str = ""

    def to_payload(self) -> dict[str, object]:
        """Serialize request to a JSON-compatible dictionary."""
        return {
            "action": self.action,
            "method": self.method,
            "args": list(self.args),
            "kwargs": dict(self.kwargs),
            "request_id": self.request_id,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> RpcRequest:
        """Deserialize and validate a request dictionary."""
        action = payload.get("action")
        if not isinstance(action, str) or not action:
            msg = "RPC request missing non-empty string 'action'"
            raise BridgeTransportError(msg)
        method = payload.get("method", "")
        if not isinstance(method, str):
            msg = "RPC request 'method' must be a string"
            raise BridgeTransportError(msg)
        raw_args = payload.get("args", [])
        if not isinstance(raw_args, list):
            msg = "RPC request 'args' must be a list"
            raise BridgeTransportError(msg)
        raw_kwargs = payload.get("kwargs", {})
        if not isinstance(raw_kwargs, dict):
            msg = "RPC request 'kwargs' must be an object"
            raise BridgeTransportError(msg)
        req_id = payload.get("request_id", "")
        return cls(
            action=action,
            method=method,
            args=tuple(raw_args),
            kwargs=raw_kwargs,
            request_id=str(req_id),
        )


@dataclass(frozen=True, slots=True)
class RpcResponse:
    """Framed RPC response returned by the read-only MT5 bridge."""

    ok: bool
    result: object = None
    error: str = ""
    error_code: str = ""
    request_id: str = ""

    def to_payload(self) -> dict[str, object]:
        """Serialize response to a JSON-compatible dictionary."""
        return {
            "ok": self.ok,
            "result": self.result,
            "error": self.error,
            "error_code": self.error_code,
            "request_id": self.request_id,
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> RpcResponse:
        """Deserialize and validate a response dictionary."""
        ok = payload.get("ok")
        if not isinstance(ok, bool):
            msg = "RPC response missing boolean 'ok'"
            raise BridgeTransportError(msg)
        return cls(
            ok=ok,
            result=payload.get("result"),
            error=str(payload.get("error", "")),
            error_code=str(payload.get("error_code", "")),
            request_id=str(payload.get("request_id", "")),
        )


def encode_frame(
    payload: Mapping[str, object], *, max_bytes: int = MAX_FRAME_BYTES
) -> bytes:
    """Encode a JSON object into a 4-byte big-endian length-prefixed frame."""
    body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(body) > max_bytes:
        msg = f"Encoded frame size {len(body)} exceeds maximum {max_bytes} bytes"
        raise BridgeTransportError(msg)
    return HEADER_STRUCT.pack(len(body)) + body


def decode_frame(
    frame: bytes,
    *,
    max_bytes: int = MAX_FRAME_BYTES,
) -> dict[str, object]:
    """Decode a single length-prefixed JSON frame with strict bounds checks."""
    if len(frame) < HEADER_STRUCT.size:
        msg = f"Truncated frame header: got {len(frame)} bytes"
        raise BridgeTransportError(msg)
    (length,) = HEADER_STRUCT.unpack_from(frame, 0)
    if length == 0 or length > max_bytes:
        msg = f"Invalid frame length {length} (max {max_bytes})"
        raise BridgeTransportError(msg)
    expected_total = HEADER_STRUCT.size + length
    if len(frame) != expected_total:
        actual = len(frame) - HEADER_STRUCT.size
        msg = f"Frame size mismatch: header says {length} bytes, got {actual}"
        raise BridgeTransportError(msg)
    try:
        parsed = json.loads(frame[HEADER_STRUCT.size :].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        msg = f"Malformed JSON frame payload: {exc}"
        raise BridgeTransportError(msg) from exc
    if not isinstance(parsed, dict):
        msg = "Decoded frame payload must be a JSON object"
        raise BridgeTransportError(msg)
    return parsed


def _recv_exact(sock: socket.socket, n_bytes: int) -> bytes:
    chunks: list[bytes] = []
    remaining = n_bytes
    while remaining > 0:
        try:
            chunk = sock.recv(remaining)
        except TimeoutError as exc:
            msg = "Timed out waiting for MT5 bridge frame"
            raise BridgeTimeoutError(msg) from exc
        except OSError as exc:
            msg = f"Socket read error on MT5 bridge: {exc}"
            raise BridgeTransportError(msg) from exc
        if not chunk:
            msg = "MT5 bridge closed connection mid-frame"
            raise BridgeTransportError(msg)
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def write_frame(
    sock: socket.socket,
    payload: Mapping[str, object],
    *,
    max_bytes: int = MAX_FRAME_BYTES,
) -> None:
    """Write a length-prefixed JSON frame to a connected socket."""
    frame = encode_frame(payload, max_bytes=max_bytes)
    try:
        sock.sendall(frame)
    except TimeoutError as exc:
        msg = "Timed out writing frame to MT5 bridge"
        raise BridgeTimeoutError(msg) from exc
    except OSError as exc:
        msg = f"Socket write error on MT5 bridge: {exc}"
        raise BridgeTransportError(msg) from exc


def read_frame(
    sock: socket.socket,
    *,
    max_bytes: int = MAX_FRAME_BYTES,
) -> dict[str, object]:
    """Read and decode one length-prefixed JSON frame from a connected socket."""
    header = _recv_exact(sock, HEADER_STRUCT.size)
    (length,) = HEADER_STRUCT.unpack(header)
    if length == 0 or length > max_bytes:
        msg = f"Invalid incoming frame length {length} (max {max_bytes})"
        raise BridgeTransportError(msg)
    body = _recv_exact(sock, length)
    return decode_frame(header + body, max_bytes=max_bytes)


class BridgeTransport(Protocol):
    """Transport abstraction for sending framed RPCs to the MT5 bridge."""

    def send_request(self, request: RpcRequest, timeout_s: float) -> RpcResponse:
        """Send one request and return its response within `timeout_s`."""
        ...

    def close(self) -> None:
        """Release underlying connection resources."""
        ...


class TcpBridgeTransport:
    """TCP socket `BridgeTransport` using length-prefixed JSON frames."""

    def __init__(self, host: str = "127.0.0.1", port: int = 18812) -> None:
        self._host = host
        self._port = port
        self._sock: socket.socket | None = None

    def _ensure_connected(self, timeout_s: float) -> socket.socket:
        if self._sock is not None:
            self._sock.settimeout(timeout_s)
            return self._sock
        try:
            sock = socket.create_connection((self._host, self._port), timeout=timeout_s)
            sock.settimeout(timeout_s)
        except TimeoutError as exc:
            msg = f"Timed out connecting to MT5 bridge {self._host}:{self._port}"
            raise BridgeTimeoutError(msg) from exc
        except OSError as exc:
            msg = f"Failed to connect to MT5 bridge {self._host}:{self._port}: {exc}"
            raise BridgeTransportError(msg) from exc
        self._sock = sock
        return sock

    def send_request(self, request: RpcRequest, timeout_s: float) -> RpcResponse:
        """Send one framed RPC over TCP and read the framed response."""
        sock = self._ensure_connected(timeout_s)
        try:
            write_frame(sock, request.to_payload())
            raw = read_frame(sock)
            return RpcResponse.from_payload(raw)
        except BridgeTransportError:
            self.close()
            raise

    def close(self) -> None:
        """Close the TCP socket if open."""
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None


class RpycBridgeTransport:
    """Optional RPyC `BridgeTransport` talking to the live Wine RPyC bridge server."""

    def __init__(self, host: str = "127.0.0.1", port: int = 18812) -> None:
        self._host = host
        self._port = port
        self._conn: Any = None

    def _ensure_connected(self, timeout_s: float) -> object:
        if self._conn is not None:
            return self._conn
        try:
            rpyc: Any = importlib.import_module("rpyc")
        except ImportError as exc:
            msg = "RPyC transport requires optional dependency 'rpyc'"
            raise BridgeTransportError(msg) from exc
        try:
            self._conn = rpyc.connect(
                self._host,
                self._port,
                config={"sync_request_timeout": timeout_s},
            )
        except TimeoutError as exc:
            msg = f"Timed out connecting to RPyC MT5 bridge {self._host}:{self._port}"
            raise BridgeTimeoutError(msg) from exc
        except Exception as exc:
            msg = (
                f"Failed to connect to RPyC MT5 bridge {self._host}:{self._port}: {exc}"
            )
            raise BridgeTransportError(msg) from exc
        return self._conn

    def send_request(self, request: RpcRequest, timeout_s: float) -> RpcResponse:
        """Dispatch an `RpcRequest` over an RPyC connection."""
        conn: Any = self._ensure_connected(timeout_s)
        try:
            root = conn.root
            if request.action == "ping":
                return RpcResponse(
                    ok=True,
                    result=root.ping(),
                    request_id=request.request_id,
                )
            if request.action == "timeframes":
                return RpcResponse(
                    ok=True,
                    result=dict(root.timeframes()),
                    request_id=request.request_id,
                )
            if request.action == "login_status":
                return RpcResponse(
                    ok=True,
                    result=dict(root.login_status()),
                    request_id=request.request_id,
                )
            if request.action == "call":
                res = root.call(
                    request.method,
                    list(request.args),
                    dict(request.kwargs),
                )
                return RpcResponse(
                    ok=True,
                    result=res,
                    request_id=request.request_id,
                )
            return RpcResponse(
                ok=False,
                error=f"Unsupported RPyC action {request.action!r}",
                error_code="UNSUPPORTED_ACTION",
                request_id=request.request_id,
            )
        except PermissionError as exc:
            return RpcResponse(
                ok=False,
                error=str(exc),
                error_code="READ_ONLY_VIOLATION",
                request_id=request.request_id,
            )
        except TimeoutError as exc:
            self.close()
            msg = f"RPyC MT5 bridge request timed out: {exc}"
            raise BridgeTimeoutError(msg) from exc
        except Exception as exc:
            self.close()
            msg = f"RPyC MT5 bridge request failed: {exc}"
            raise BridgeTransportError(msg) from exc

    def close(self) -> None:
        """Close the RPyC connection if open."""
        if self._conn is not None:
            with contextlib.suppress(Exception):
                self._conn.close()
            self._conn = None
