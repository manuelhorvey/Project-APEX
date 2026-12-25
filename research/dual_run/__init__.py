"""Read-only dual-run comparison harness for apex.runtime versus apexbt/apexlive."""

from __future__ import annotations

__all__ = [
    "DEFAULT_BOOKS",
    "DualRunBook",
    "DualRunConfig",
    "EngineTrace",
    "run_dual_run",
]


def __getattr__(name: str) -> object:
    if name == "DEFAULT_BOOKS":
        from dual_run.books import DEFAULT_BOOKS

        return DEFAULT_BOOKS
    if name == "DualRunBook":
        from dual_run.types import DualRunBook

        return DualRunBook
    if name == "DualRunConfig":
        from dual_run.types import DualRunConfig

        return DualRunConfig
    if name == "EngineTrace":
        from dual_run.types import EngineTrace

        return EngineTrace
    if name == "run_dual_run":
        from dual_run.runner import run_dual_run

        return run_dual_run
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
