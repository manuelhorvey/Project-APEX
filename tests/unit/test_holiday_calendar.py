from datetime import UTC, datetime

import pytest

from apex.data.sessions import (
    is_expected_closure_gap,
    is_market_closed_for_staleness,
    load_broker_holiday_closures,
)


@pytest.mark.unit
def test_holiday_calendar_lists_observed_closures() -> None:
    ids = {str(item["id"]) for item in load_broker_holiday_closures()}
    assert "christmas-2026-fx" in ids
    assert "christmas-2026-metals" in ids
    assert "xauusd-thanksgiving-early-close-2026" in ids
    assert "new-year-2026-fx" in ids
    assert "new-year-2026-metals" in ids


@pytest.mark.unit
def test_observed_holiday_gaps_are_expected_closures() -> None:
    assert is_expected_closure_gap(
        "NZDJPY",
        datetime(2026, 12, 24, 20, tzinfo=UTC),
        datetime(2026, 12, 27, 20, tzinfo=UTC),
    )
    assert is_expected_closure_gap(
        "XAUUSD",
        datetime(2026, 12, 24, 16, tzinfo=UTC),
        datetime(2026, 12, 27, 20, tzinfo=UTC),
    )
    assert is_expected_closure_gap(
        "XAUUSD",
        datetime(2026, 11, 27, 16, tzinfo=UTC),
        datetime(2026, 11, 29, 20, tzinfo=UTC),
    )
    assert is_expected_closure_gap(
        "USDJPY",
        datetime(2026, 12, 24, 21, 45, tzinfo=UTC),
        datetime(2026, 12, 27, 22, tzinfo=UTC),
    )


@pytest.mark.unit
def test_unexplained_gaps_stay_fail_closed() -> None:
    assert not is_expected_closure_gap(
        "NZDJPY",
        datetime(2026, 12, 23, 8, tzinfo=UTC),
        datetime(2026, 12, 23, 16, tzinfo=UTC),
    )
    assert not is_expected_closure_gap(
        "XAUUSD",
        datetime(2026, 11, 27, 8, tzinfo=UTC),
        datetime(2026, 11, 29, 20, tzinfo=UTC),
    )
    assert not is_expected_closure_gap(
        "NZDJPY",
        datetime(2026, 12, 24, 20, tzinfo=UTC),
        datetime(2026, 12, 28, 8, tzinfo=UTC),
    )
    assert not is_expected_closure_gap(
        "BTCUSD",
        datetime(2026, 12, 24, 20, tzinfo=UTC),
        datetime(2026, 12, 27, 20, tzinfo=UTC),
    )


@pytest.mark.unit
def test_new_year_closure_is_not_stale_and_open_session_is() -> None:
    assert is_market_closed_for_staleness(
        "NZDJPY",
        datetime(2027, 1, 1, 12, tzinfo=UTC),
        datetime(2026, 12, 31, 22, tzinfo=UTC),
    )
    assert is_market_closed_for_staleness(
        "XAUUSD",
        datetime(2027, 1, 1, 12, tzinfo=UTC),
        datetime(2026, 12, 31, 18, tzinfo=UTC),
    )
    assert not is_market_closed_for_staleness(
        "NZDJPY",
        datetime(2026, 12, 30, 12, tzinfo=UTC),
        datetime(2026, 12, 29, 8, tzinfo=UTC),
    )
