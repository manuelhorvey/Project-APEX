"""Smoke tests verifying the apex production package imports cleanly."""

from __future__ import annotations

import pytest

import apex


@pytest.mark.unit
def test_version_is_non_empty_string() -> None:
    assert isinstance(apex.__version__, str)
    assert apex.__version__ != ""
