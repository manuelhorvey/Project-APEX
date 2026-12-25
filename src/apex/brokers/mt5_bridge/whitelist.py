"""Strict read-only RPC method whitelist for the APEX MT5 bridge.

Preserves the exact read-only whitelist from the Wine MT5 bridge server.
All order-placement, order-check, and market-book mutation calls are blocked.
"""

from __future__ import annotations

from apex.domain import BrokerError

__all__ = [
    "BLOCKED_METHOD_PREFIXES",
    "READ_ONLY_RPC_METHODS",
    "ReadOnlyViolationError",
    "assert_method_allowed",
    "is_method_allowed",
]

READ_ONLY_RPC_METHODS: frozenset[str] = frozenset(
    {
        "version",
        "last_error",
        "terminal_info",
        "account_info",
        "symbols_total",
        "symbols_get",
        "symbol_info",
        "symbol_info_tick",
        "symbol_select",
        "copy_rates_from",
        "copy_rates_from_pos",
        "copy_rates_range",
        "copy_ticks_from",
        "copy_ticks_range",
        "orders_total",
        "orders_get",
        "positions_total",
        "positions_get",
        "history_orders_total",
        "history_orders_get",
        "history_deals_total",
        "history_deals_get",
        "order_calc_margin",
        "order_calc_profit",
    }
)

BLOCKED_METHOD_PREFIXES: tuple[str, ...] = (
    "order_send",
    "order_check",
    "market_book",
)


class ReadOnlyViolationError(BrokerError, PermissionError):
    """Raised whenever a caller attempts a non-whitelisted or trading MT5 call."""


def is_method_allowed(name: str) -> bool:
    """Return True iff `name` is explicitly permitted by the read-only whitelist."""
    cleaned = name.strip()
    if not cleaned or cleaned.startswith("_"):
        return False
    if cleaned.startswith(BLOCKED_METHOD_PREFIXES):
        return False
    return cleaned in READ_ONLY_RPC_METHODS


def assert_method_allowed(name: str) -> None:
    """Fail closed by raising `ReadOnlyViolationError` for any blocked method."""
    if not is_method_allowed(name):
        msg = f"MT5 method {name!r} is rejected by the strict read-only APEX bridge"
        raise ReadOnlyViolationError(msg)
