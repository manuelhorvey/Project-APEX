"""Trade-management invariants (ADR-0007).

Defined in :mod:`apex.domain.trade_management_invariants` and re-exported here
unchanged so ``apex.risk`` can apply the same checks without importing
``apex.trade_management``.
"""

from __future__ import annotations

from apex.domain.trade_management_invariants import (
    check_broker_distance,
    clamp_monotonic_stop,
    cost_buffered_breakeven,
    is_stop_monotonic,
    normalise_partial_lots,
    normalise_stop_price,
    normalise_target_price,
    validate_initial_stop,
)

__all__ = [
    "check_broker_distance",
    "clamp_monotonic_stop",
    "cost_buffered_breakeven",
    "is_stop_monotonic",
    "normalise_partial_lots",
    "normalise_stop_price",
    "normalise_target_price",
    "validate_initial_stop",
]
