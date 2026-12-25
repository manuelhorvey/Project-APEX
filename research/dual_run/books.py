"""Pre-registered shadow books compared by the dual-run harness."""

from __future__ import annotations

from dual_run.types import DualRunBook

DEFAULT_BOOKS: tuple[DualRunBook, ...] = (
    DualRunBook(
        book_id="T09_BTC_D1_CENT",
        strategy_id="T09_BTC_D1_CENT",
        reference_config_id="T09_BTC_D1_CENT",
        symbol="BTCUSD",
        timeframe="D1",
        broker_profile="exness-standard-cent",
        warmup_bars=130,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="T09_BTC_H4_CENT",
        strategy_id="T09_BTC_H4_CENT",
        reference_config_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        timeframe="H4",
        broker_profile="exness-standard-cent",
        warmup_bars=350,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="T09_BTC_H1_CENT",
        strategy_id="T09_BTC_H1_CENT",
        reference_config_id="T09_BTC_H1_CENT",
        symbol="BTCUSD",
        timeframe="H1",
        broker_profile="exness-standard-cent",
        warmup_bars=420,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P1_NZDJPY_SQZ_H4_STD",
        strategy_id="P1_NZDJPY_SQZ_H4_STD",
        reference_config_id="P1_NZDJPY_SQZ_H4_STD",
        symbol="NZDJPY",
        timeframe="H4",
        broker_profile="exness-standard",
        aux_symbols=("USDJPY",),
        warmup_bars=400,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P1_XAUUSD_T09_H4_CENT",
        strategy_id="P1_XAUUSD_T09_H4_CENT",
        reference_config_id="P1_XAUUSD_T09_H4_CENT",
        symbol="XAUUSD",
        timeframe="H4",
        broker_profile="exness-standard-cent",
        warmup_bars=400,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P2_BTCUSD_ROC_H4_CENT",
        strategy_id="P2_BTCUSD_ROC_H4_CENT",
        reference_config_id="P2_BTCUSD_ROC_H4_CENT",
        symbol="BTCUSD",
        timeframe="H4",
        broker_profile="exness-standard-cent",
        warmup_bars=650,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P3_BTCUSD_VOLEXP_H4_CENT",
        strategy_id="P3_BTCUSD_VOLEXP_H4_CENT",
        reference_config_id="P3_BTCUSD_VOLEXP_H4_CENT",
        symbol="BTCUSD",
        timeframe="H4",
        broker_profile="exness-standard-cent",
        warmup_bars=400,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        strategy_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        reference_config_id="P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        symbol="USDJPY",
        timeframe="M15",
        broker_profile="exness-standard-cent",
        warmup_bars=700,
        slot_risk_pct=0.01,
    ),
    DualRunBook(
        book_id="P3_USDJPY_ORBASIA_M15_STD",
        strategy_id="P3_USDJPY_ORBASIA_M15_STD",
        reference_config_id="P3_USDJPY_ORBASIA_M15_STD",
        symbol="USDJPY",
        timeframe="M15",
        broker_profile="exness-standard",
        warmup_bars=700,
        slot_risk_pct=0.01,
    ),
)


def books_by_id() -> dict[str, DualRunBook]:
    """Return the default books keyed by ``book_id``."""
    return {book.book_id: book for book in DEFAULT_BOOKS}


def resolve_books(selected: tuple[str, ...] | None = None) -> tuple[DualRunBook, ...]:
    """Return the selected books, or every default book when ``selected`` is empty."""
    catalog = books_by_id()
    if not selected:
        return DEFAULT_BOOKS
    missing = [book_id for book_id in selected if book_id not in catalog]
    if missing:
        msg = f"Unknown dual-run book id(s): {', '.join(missing)}"
        raise KeyError(msg)
    return tuple(catalog[book_id] for book_id in selected)
