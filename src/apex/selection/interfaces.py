"""Typed interfaces for strategy selection and challenger logging (Layer 4)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from apex.regimes import RegimeState

__all__ = [
    "ChallengerLogger",
    "SelectionWeights",
    "StrategySelector",
]


@dataclass(frozen=True, slots=True)
class SelectionWeights:
    """Normalized allocation weights produced by a strategy selector."""

    selector_id: str
    timestamp: datetime
    weights: Mapping[str, float]
    has_authority: bool = False


class StrategySelector(Protocol):
    """Allocates risk weights across candidate strategies (e.g. equal-weight)."""

    @property
    def selector_id(self) -> str:
        """Unique identifier for this selection method."""
        ...

    def compute_weights(
        self,
        strategy_ids: Sequence[str],
        regime: RegimeState | None = None,
    ) -> SelectionWeights:
        """Compute normalized allocation weights across `strategy_ids`."""
        ...


class ChallengerLogger(Protocol):
    """Records zero-authority challenger selector decisions for live evaluation."""

    def record(self, weights: SelectionWeights) -> None:
        """Persist a challenger selection snapshot with `has_authority=False`."""
        ...
