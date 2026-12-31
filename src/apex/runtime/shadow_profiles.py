"""Opt-in shadow portfolio profiles for Exness Standard Cent research.

Default runtime behaviour stays ``equal_weight`` with hygiene and regime
overlays disabled. Named profiles never unlock live execution or trade
management.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Literal

from apex.domain import Timeframe
from apex.runtime.config import (
    BookRuntimeConfig,
    PortfolioSizingRuntimeConfig,
    PreTradeHygieneRuntimeConfig,
    RegimeRuntimeConfig,
)
from apex.runtime.demo_profiles import (
    EXNESS_PRO_DEMO_8BOOK,
    exness_pro_demo_profile_overlay,
)
from apex.strategies.mean_reversion import (
    AUDCAD_H4_MR_STRATEGY_ID,
    GBPAUD_H4_MR_STRATEGY_ID,
)

__all__ = [
    "CORE_8_BOOK_IDS",
    "EIGHT_BOOK_STATIC_INVOL_1PCT",
    "SHADOW_PROFILE_IDS",
    "TEN_BOOK_ERC_CENT_500",
    "core_8_books",
    "merge_shadow_profile_payload",
    "ten_book_books",
]

EIGHT_BOOK_STATIC_INVOL_1PCT = "eight_book_static_invvol_1pct"
TEN_BOOK_ERC_CENT_500 = "ten_book_erc_cent_500"
SHADOW_PROFILE_IDS: frozenset[str] = frozenset(
    {EIGHT_BOOK_STATIC_INVOL_1PCT, TEN_BOOK_ERC_CENT_500, EXNESS_PRO_DEMO_8BOOK}
)

CORE_8_BOOK_IDS: tuple[str, ...] = (
    "T09_BTC_D1_CENT",
    "T09_BTC_H4_CENT",
    "T09_BTC_H1_CENT",
    "P1_NZDJPY_SQZ_H4_STD",
    "P1_XAUUSD_T09_H4_CENT",
    "P2_BTCUSD_ROC_H4_CENT",
    "P3_BTCUSD_VOLEXP_H4_CENT",
    "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
)

ShadowProfileId = Literal[
    "eight_book_static_invvol_1pct",
    "ten_book_erc_cent_500",
    "exness_pro_demo_8book",
]


def _book(
    book_id: str,
    symbol: str,
    timeframe: Timeframe,
    *,
    priority: int,
    slot_risk_pct: float,
    fx_symbol: str | None = None,
) -> BookRuntimeConfig:
    return BookRuntimeConfig(
        book_id=book_id,
        strategy_id=book_id,
        symbol=symbol,
        timeframe=timeframe,
        broker_profile="exness-standard-cent",
        priority=priority,
        slot_risk_pct=slot_risk_pct,
        fx_symbol=fx_symbol,
    )


def core_8_books(*, slot_risk_pct: float) -> tuple[BookRuntimeConfig, ...]:
    """Return the Core-8 reference books on Exness Standard Cent."""
    return (
        _book(
            "T09_BTC_D1_CENT",
            "BTCUSD",
            Timeframe.D1,
            priority=1,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "T09_BTC_H4_CENT",
            "BTCUSD",
            Timeframe.H4,
            priority=2,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "T09_BTC_H1_CENT",
            "BTCUSD",
            Timeframe.H1,
            priority=3,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "P1_NZDJPY_SQZ_H4_STD",
            "NZDJPY",
            Timeframe.H4,
            priority=4,
            slot_risk_pct=slot_risk_pct,
            fx_symbol="USDJPY",
        ),
        _book(
            "P1_XAUUSD_T09_H4_CENT",
            "XAUUSD",
            Timeframe.H4,
            priority=5,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "P2_BTCUSD_ROC_H4_CENT",
            "BTCUSD",
            Timeframe.H4,
            priority=6,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "P3_BTCUSD_VOLEXP_H4_CENT",
            "BTCUSD",
            Timeframe.H4,
            priority=7,
            slot_risk_pct=slot_risk_pct,
        ),
        _book(
            "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
            "USDJPY",
            Timeframe.M15,
            priority=8,
            slot_risk_pct=slot_risk_pct,
            fx_symbol="USDJPY",
        ),
    )


def ten_book_books(*, slot_risk_pct: float = 0.005) -> tuple[BookRuntimeConfig, ...]:
    """Return Core-8 plus AUDCAD/GBPAUD H4 mean-reversion diversifiers."""
    books = list(core_8_books(slot_risk_pct=slot_risk_pct))
    books.extend(
        (
            _book(
                AUDCAD_H4_MR_STRATEGY_ID,
                "AUDCAD",
                Timeframe.H4,
                priority=9,
                slot_risk_pct=slot_risk_pct,
                fx_symbol="USDCAD",
            ),
            _book(
                GBPAUD_H4_MR_STRATEGY_ID,
                "GBPAUD",
                Timeframe.H4,
                priority=10,
                slot_risk_pct=slot_risk_pct,
                fx_symbol="AUDUSD",
            ),
        )
    )
    return tuple(books)


def _profile_overlay(profile_id: str) -> dict[str, Any]:
    if profile_id == EIGHT_BOOK_STATIC_INVOL_1PCT:
        return {
            "shadow_profile": profile_id,
            "initial_equity_usd": 500.0,
            "broker_profile": "exness-standard-cent",
            "books": [
                book.model_dump(mode="json")
                for book in core_8_books(slot_risk_pct=0.01)
            ],
            "portfolio_sizing": PortfolioSizingRuntimeConfig(
                mode="inverse_volatility",
                base_risk_pct=0.01,
                lookback_mode="static",
                suspended_books=("T09_BTC_H1_CENT",),
            ).model_dump(mode="json"),
            "regime": RegimeRuntimeConfig().model_dump(mode="json"),
            "pretrade_hygiene": PreTradeHygieneRuntimeConfig().model_dump(mode="json"),
        }
    if profile_id == TEN_BOOK_ERC_CENT_500:
        return {
            "shadow_profile": profile_id,
            "initial_equity_usd": 500.0,
            "broker_profile": "exness-standard-cent",
            "books": [book.model_dump(mode="json") for book in ten_book_books()],
            "portfolio_sizing": PortfolioSizingRuntimeConfig(
                mode="risk_parity_erc",
                base_risk_pct=0.005,
                lookback_mode="static",
                suspended_books=("T09_BTC_H1_CENT",),
            ).model_dump(mode="json"),
            "regime": RegimeRuntimeConfig(
                hysteresis_band=0.15,
                vol_contraction_half_size=True,
                vol_contraction_multiplier=0.5,
            ).model_dump(mode="json"),
            "pretrade_hygiene": PreTradeHygieneRuntimeConfig(
                enabled=True,
                spread_caps_enabled=True,
                rollover_blackout_enabled=True,
                nfp_entry_blackout_enabled=True,
            ).model_dump(mode="json"),
        }
    if profile_id == EXNESS_PRO_DEMO_8BOOK:
        return exness_pro_demo_profile_overlay()
    msg = f"Unknown shadow_profile {profile_id!r}"
    raise ValueError(msg)


def merge_shadow_profile_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Fill omitted runtime fields from a named shadow profile.

    Explicit caller-supplied keys win over profile defaults so tests and
    operators can override a single field without losing the profile id.
    """
    merged = dict(payload)
    profile_id = merged.get("shadow_profile")
    if profile_id is None or str(profile_id).strip() == "":
        return merged
    overlay = _profile_overlay(str(profile_id).strip())
    for key, value in overlay.items():
        if key not in merged or merged[key] in (None, (), [], {}):
            merged[key] = value
    return merged


PROFILE_OVERLAYS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        EIGHT_BOOK_STATIC_INVOL_1PCT: MappingProxyType(
            _profile_overlay(EIGHT_BOOK_STATIC_INVOL_1PCT)
        ),
        TEN_BOOK_ERC_CENT_500: MappingProxyType(
            _profile_overlay(TEN_BOOK_ERC_CENT_500)
        ),
        EXNESS_PRO_DEMO_8BOOK: MappingProxyType(
            _profile_overlay(EXNESS_PRO_DEMO_8BOOK)
        ),
    }
)
