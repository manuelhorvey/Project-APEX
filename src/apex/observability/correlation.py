"""Correlation ID context management for structured observability."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

__all__ = ["correlation_context", "get_correlation_id", "set_correlation_id"]

_CORRELATION_ID: ContextVar[str] = ContextVar("apex_correlation_id", default="")


def get_correlation_id() -> str:
    """Return the active correlation ID, or an empty string if unset."""
    return _CORRELATION_ID.get()


def set_correlation_id(correlation_id: str) -> None:
    """Set the active correlation ID for the current execution context."""
    _CORRELATION_ID.set(correlation_id)


@contextmanager
def correlation_context(correlation_id: str | None = None) -> Iterator[str]:
    """Bind a correlation ID for the duration of a `with` block."""
    cid = correlation_id if correlation_id is not None else uuid4().hex
    token = _CORRELATION_ID.set(cid)
    try:
        yield cid
    finally:
        _CORRELATION_ID.reset(token)
