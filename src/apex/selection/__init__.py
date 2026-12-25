"""Strategy selection contracts (equal-weight baseline + zero-authority challengers)."""

from __future__ import annotations

from apex.selection.interfaces import (
    ChallengerLogger,
    SelectionWeights,
    StrategySelector,
)

__all__ = [
    "ChallengerLogger",
    "SelectionWeights",
    "StrategySelector",
]
