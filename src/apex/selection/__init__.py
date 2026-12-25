"""Strategy selection: equal-weight baseline + zero-authority challengers."""

from __future__ import annotations

from apex.selection.interfaces import (
    ChallengerLogger,
    SelectionWeights,
    StrategySelector,
)
from apex.selection.logger import (
    InMemoryChallengerLogger,
    JsonlChallengerLogger,
    quarter_key,
)
from apex.selection.selectors import (
    BmaSkepticalSelector,
    ChallengerDecision,
    EqualWeightSelector,
    ReturnStats,
    ThompsonBanditSelector,
    compute_return_stats,
)

__all__ = [
    "BmaSkepticalSelector",
    "ChallengerDecision",
    "ChallengerLogger",
    "EqualWeightSelector",
    "InMemoryChallengerLogger",
    "JsonlChallengerLogger",
    "ReturnStats",
    "SelectionWeights",
    "StrategySelector",
    "ThompsonBanditSelector",
    "compute_return_stats",
    "quarter_key",
]
