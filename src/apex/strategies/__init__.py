"""Strategy registry, lifecycle metadata, and pure causal signal implementations."""

from __future__ import annotations

from apex.strategies.btc_challengers import (
    BtcRocTrendStrategy,
    BtcVolExpansionStrategy,
)
from apex.strategies.donchian import (
    T09DonchianEnsembleStrategy,
    T09ReplicaStrategy,
    XauT09DonchianStrategy,
)
from apex.strategies.factory import build_shadow_strategy_registry
from apex.strategies.indicators import (
    atr,
    atr_short_window,
    percentile_linear,
    sma_closes,
)
from apex.strategies.interfaces import (
    Strategy,
    StrategyContext,
    StrategyMetadata,
    StrategyRegistry,
)
from apex.strategies.mean_reversion import (
    AUDCAD_H4_MR_STRATEGY_ID,
    GBPAUD_H4_MR_STRATEGY_ID,
    ZScoreMeanReversionStrategy,
    build_mr_diversifier_strategies,
)
from apex.strategies.registry import (
    InMemoryStrategyRegistry,
    LifecycleCatalogEntry,
    PinnedHashRecord,
    compute_file_sha256,
    compute_strategy_code_hash,
    load_lifecycle_catalog,
    load_pinned_hashes,
    map_research_lifecycle_stage,
)
from apex.strategies.session_orb import (
    SESSION_TZ,
    SUMMER_UTC_OFFSET_H,
    SessionOrbStrategy,
    session_clock,
)
from apex.strategies.squeeze import VolSqueezeBreakoutStrategy

__all__ = [
    "AUDCAD_H4_MR_STRATEGY_ID",
    "GBPAUD_H4_MR_STRATEGY_ID",
    "SESSION_TZ",
    "SUMMER_UTC_OFFSET_H",
    "BtcRocTrendStrategy",
    "BtcVolExpansionStrategy",
    "InMemoryStrategyRegistry",
    "LifecycleCatalogEntry",
    "PinnedHashRecord",
    "SessionOrbStrategy",
    "Strategy",
    "StrategyContext",
    "StrategyMetadata",
    "StrategyRegistry",
    "T09DonchianEnsembleStrategy",
    "T09ReplicaStrategy",
    "VolSqueezeBreakoutStrategy",
    "XauT09DonchianStrategy",
    "ZScoreMeanReversionStrategy",
    "atr",
    "atr_short_window",
    "build_mr_diversifier_strategies",
    "build_shadow_strategy_registry",
    "compute_file_sha256",
    "compute_strategy_code_hash",
    "load_lifecycle_catalog",
    "load_pinned_hashes",
    "map_research_lifecycle_stage",
    "percentile_linear",
    "session_clock",
    "sma_closes",
]
