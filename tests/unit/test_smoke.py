"""Smoke test: the package installs and exposes its version."""

import apex


def test_package_imports() -> None:
    assert apex is not None


def test_version_is_initial_release_marker() -> None:
    assert isinstance(apex.__version__, str)
    assert apex.__version__ == "0.0.0"
