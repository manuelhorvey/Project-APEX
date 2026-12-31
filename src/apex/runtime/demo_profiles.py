"""Exness Pro DEMO 8-book portfolio profile and scalping evidence gate.

Adapts the Core-8 shadow books (originally validated on Exness Standard Cent /
Standard profiles) to Exness Pro USD demo account 436921728 (~$504.55 equity,
unlimited leverage, 0.01 min lot, hedging account mode).

Key invariants:
- Excludes the USDJPY Asian ORB negative control.
- Equal-weight sizing from live equity (slot_risk_pct = 1% cap, ADR-0012
  3.5% min-lot exception with max 1 concurrent exception for non-scalping).
- Trade management stays OFF (PR #61 reconciliation verdict).
- No opposite positions across books on the same symbol (MT5 hedging mode).
- Priority-ordered per-symbol concurrency cap (max 2 same-direction BTCUSD
  positions across the 5 BTC books inside the shared 4-position ceiling).
- Scalping horizon remains wired but vetoed by the SHA-256-verified evidence
  registry until a strategy clears all pre-registered walk-forward criteria.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from apex.domain import Timeframe
from apex.runtime.config import (
    BookRuntimeConfig,
    PortfolioSizingRuntimeConfig,
    PreTradeHygieneRuntimeConfig,
    RegimeRuntimeConfig,
)
from apex.scalping.evidence import (
    DEFAULT_EVIDENCE_REGISTRY_PATH,
    EvidenceRegistryError,
    load_evidence_registry,
)
from apex.scalping.horizons import TradingHorizon

__all__ = [
    "DEMO_ACCOUNT_436921728",
    "DEMO_PRO_8_BOOK_ASSUMPTIONS",
    "EXCLUDED_NEGATIVE_CONTROL_IDS",
    "EXNESS_PRO_DEMO_8BOOK",
    "BookProfileAssumption",
    "ScalpingHorizonGateStatus",
    "evaluate_scalping_horizon_gate",
    "exness_pro_demo_8_books",
    "exness_pro_demo_profile_overlay",
]

EXNESS_PRO_DEMO_8BOOK = "exness_pro_demo_8book"
DEMO_ACCOUNT_436921728 = 436921728

# Negative-control strategy IDs that must never be admitted to demo trading.
EXCLUDED_NEGATIVE_CONTROL_IDS: frozenset[str] = frozenset(
    {
        "P3_USDJPY_ORBASIA_M15_CENT",
        "P3_USDJPY_ORBASIA_M15_STD",
        "USDJPY_ASIAN_ORB",
    }
)


@dataclass(frozen=True, slots=True)
class BookProfileAssumption:
    """Explicit Pro-account profile assumption for one Core-8 demo book."""

    book_id: str
    strategy_id: str
    symbol: str
    timeframe: Timeframe
    horizon: TradingHorizon
    priority: int
    original_profile: str
    target_profile: str
    fx_symbol: str | None
    pro_sizing_note: str


DEMO_PRO_8_BOOK_ASSUMPTIONS: tuple[BookProfileAssumption, ...] = (
    BookProfileAssumption(
        book_id="T09_BTC_D1_CENT",
        strategy_id="T09_BTC_D1_CENT",
        symbol="BTCUSD",
        timeframe=Timeframe.D1,
        horizon=TradingHorizon.SWING,
        priority=1,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 0.01 BTC. Typical D1 ATR stop (~$2,900) risks ~$29 "
            "(>3.5% at $504.55) and is skipped unless stop <= $1,765 (ADR-0012)."
        ),
    ),
    BookProfileAssumption(
        book_id="T09_BTC_H4_CENT",
        strategy_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        horizon=TradingHorizon.SWING,
        priority=2,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 0.01 BTC. Typical H4 stop (~$1,100) risks ~$11 "
            "(~2.2% at $504.55); admitted under ADR-0012 3.5% min-lot exception."
        ),
    ),
    BookProfileAssumption(
        book_id="T09_BTC_H1_CENT",
        strategy_id="T09_BTC_H1_CENT",
        symbol="BTCUSD",
        timeframe=Timeframe.H1,
        horizon=TradingHorizon.SWING,
        priority=3,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 0.01 BTC. Typical H1 stop (~$500) risks ~$5 "
            "(~1.0% at $504.55); borderline standard 1% / ADR-0012 min-lot."
        ),
    ),
    BookProfileAssumption(
        book_id="P1_NZDJPY_SQZ_H4_STD",
        strategy_id="P1_NZDJPY_SQZ_H4_STD",
        symbol="NZDJPY",
        timeframe=Timeframe.H4,
        horizon=TradingHorizon.SWING,
        priority=4,
        original_profile="exness-standard",
        target_profile="exness-pro",
        fx_symbol="USDJPY",
        pro_sizing_note=(
            "0.01 Pro lot = 1,000 NZD. Typical H4 squeeze stop fits inside "
            "standard 1% risk (~$5.04) at $504.55; quote converted via USDJPY."
        ),
    ),
    BookProfileAssumption(
        book_id="P1_XAUUSD_T09_H4_CENT",
        strategy_id="P1_XAUUSD_T09_H4_CENT",
        symbol="XAUUSD",
        timeframe=Timeframe.H4,
        horizon=TradingHorizon.SWING,
        priority=5,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 1 oz XAU. Typical H4 stop (~$17) risks ~$17.08 "
            "(~3.4% at $504.55); admitted under ADR-0012 3.5% exception when "
            "stop <= $17.65, skipped on wider volatile stops."
        ),
    ),
    BookProfileAssumption(
        book_id="P2_BTCUSD_ROC_H4_CENT",
        strategy_id="P2_BTCUSD_ROC_H4_CENT",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        horizon=TradingHorizon.SWING,
        priority=6,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 0.01 BTC. Shares BTCUSD symbol priority & no-opposite "
            "guard with T09 BTC books (priority 6, max 2 same-direction BTCUSD)."
        ),
    ),
    BookProfileAssumption(
        book_id="P3_BTCUSD_VOLEXP_H4_CENT",
        strategy_id="P3_BTCUSD_VOLEXP_H4_CENT",
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        horizon=TradingHorizon.SWING,
        priority=7,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol=None,
        pro_sizing_note=(
            "0.01 Pro lot = 0.01 BTC. Shares BTCUSD symbol priority & no-opposite "
            "guard with T09 BTC books (priority 7, max 2 same-direction BTCUSD)."
        ),
    ),
    BookProfileAssumption(
        book_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        strategy_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        symbol="USDJPY",
        timeframe=Timeframe.M15,
        horizon=TradingHorizon.INTRADAY,
        priority=8,
        original_profile="exness-standard-cent",
        target_profile="exness-pro",
        fx_symbol="USDJPY",
        pro_sizing_note=(
            "0.01 Pro lot = 1,000 USD. London ORB M15 (DST-fixed, 20% breaker) "
            "fits inside standard 1% risk at $504.55. Asian ORB excluded."
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class ScalpingHorizonGateStatus:
    """Audit snapshot of the scalping horizon evidence-registry gate."""

    horizon: str
    allowed: bool
    approved_pairs: tuple[tuple[str, str], ...]
    reason: str
    registry_path: str
    registry_sha256: str | None = None


def evaluate_scalping_horizon_gate(
    registry_path: Path | None = None,
) -> ScalpingHorizonGateStatus:
    """Verify the scalping evidence registry and return fail-closed gate status.

    Scalping stays wired into the multi-horizon portfolio model (ADR-0009) but
    is vetoed unless the SHA-256-verified registry contains at least one
    walk-forward approved (strategy_id, symbol) pair.
    """
    path = (
        registry_path if registry_path is not None else DEFAULT_EVIDENCE_REGISTRY_PATH
    )
    if not path.exists():
        return ScalpingHorizonGateStatus(
            horizon=TradingHorizon.SCALPING.value,
            allowed=False,
            approved_pairs=(),
            reason="QUANT_EVIDENCE_REGISTRY_MISSING",
            registry_path=str(path),
        )
    try:
        reg = load_evidence_registry(path)
    except EvidenceRegistryError as exc:
        return ScalpingHorizonGateStatus(
            horizon=TradingHorizon.SCALPING.value,
            allowed=False,
            approved_pairs=(),
            reason=f"QUANT_EVIDENCE_REGISTRY_INVALID: {exc}",
            registry_path=str(path),
        )
    approved = reg.approved_pairs
    if not approved:
        return ScalpingHorizonGateStatus(
            horizon=TradingHorizon.SCALPING.value,
            allowed=False,
            approved_pairs=(),
            reason="QUANT_EVIDENCE_REGISTRY_NO_APPROVED_PAIRS",
            registry_path=str(path),
            registry_sha256=reg.registry_sha256,
        )
    return ScalpingHorizonGateStatus(
        horizon=TradingHorizon.SCALPING.value,
        allowed=True,
        approved_pairs=approved,
        reason="APPROVED",
        registry_path=str(path),
        registry_sha256=reg.registry_sha256,
    )


def exness_pro_demo_8_books(
    *,
    slot_risk_pct: float = 0.01,
    data_source: Literal["historical", "binance", "mt5"] = "mt5",
) -> tuple[BookRuntimeConfig, ...]:
    """Return the 8-book Exness Pro demo lineup (equal weight, Asian ORB excluded)."""
    books: list[BookRuntimeConfig] = []
    for item in DEMO_PRO_8_BOOK_ASSUMPTIONS:
        books.append(
            BookRuntimeConfig(
                book_id=item.book_id,
                strategy_id=item.strategy_id,
                symbol=item.symbol,
                timeframe=item.timeframe,
                horizon=item.horizon.value,
                broker_profile=item.target_profile,
                priority=item.priority,
                slot_risk_pct=slot_risk_pct,
                data_source=data_source,
                fx_symbol=item.fx_symbol,
            )
        )
    return tuple(books)


def exness_pro_demo_profile_overlay() -> dict[str, Any]:
    """Return the RuntimeConfig overlay for Exness Pro demo account 436921728."""
    return {
        "shadow_profile": EXNESS_PRO_DEMO_8BOOK,
        "initial_equity_usd": 504.55,
        "broker_profile": "exness-pro",
        "max_concurrent_positions": 4,
        "allow_opposite_symbol_positions": False,
        "max_positions_per_symbol": 2,
        "trade_management_enabled": False,
        "books": [
            book.model_dump(mode="json")
            for book in exness_pro_demo_8_books(slot_risk_pct=0.01, data_source="mt5")
        ],
        "portfolio_sizing": PortfolioSizingRuntimeConfig(
            mode="equal_weight",
            base_risk_pct=0.01,
        ).model_dump(mode="json"),
        "regime": RegimeRuntimeConfig().model_dump(mode="json"),
        "pretrade_hygiene": PreTradeHygieneRuntimeConfig().model_dump(mode="json"),
    }
