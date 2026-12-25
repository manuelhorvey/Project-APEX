"""Version-controlled strictly read-only MT5 bridge (client, server, protocol)."""

from __future__ import annotations

from apex.brokers.mt5_bridge.client import MT5ReadOnlyClient, check_bridge_health
from apex.brokers.mt5_bridge.protocol import (
    HEADER_STRUCT,
    MAX_FRAME_BYTES,
    BridgeTimeoutError,
    BridgeTransport,
    BridgeTransportError,
    RpcRequest,
    RpcResponse,
    RpycBridgeTransport,
    TcpBridgeTransport,
    decode_frame,
    encode_frame,
    read_frame,
    write_frame,
)
from apex.brokers.mt5_bridge.server import (
    BRIDGE_BANNER,
    DEFAULT_MT5_TIMEFRAMES,
    MT5BridgeTcpServer,
    ReadOnlyMT5BridgeDispatcher,
    create_wine_rpyc_service,
    to_plain_object,
)
from apex.brokers.mt5_bridge.whitelist import (
    BLOCKED_METHOD_PREFIXES,
    READ_ONLY_RPC_METHODS,
    ReadOnlyViolationError,
    assert_method_allowed,
    is_method_allowed,
)

__all__ = [
    "BLOCKED_METHOD_PREFIXES",
    "BRIDGE_BANNER",
    "DEFAULT_MT5_TIMEFRAMES",
    "HEADER_STRUCT",
    "MAX_FRAME_BYTES",
    "READ_ONLY_RPC_METHODS",
    "BridgeTimeoutError",
    "BridgeTransport",
    "BridgeTransportError",
    "MT5BridgeTcpServer",
    "MT5ReadOnlyClient",
    "ReadOnlyMT5BridgeDispatcher",
    "ReadOnlyViolationError",
    "RpcRequest",
    "RpcResponse",
    "RpycBridgeTransport",
    "TcpBridgeTransport",
    "assert_method_allowed",
    "check_bridge_health",
    "create_wine_rpyc_service",
    "decode_frame",
    "encode_frame",
    "is_method_allowed",
    "read_frame",
    "to_plain_object",
    "write_frame",
]
