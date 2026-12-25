"""Failure-injection tests for calendar feeds, schema, and fail-safe policy.

All payloads are synthetic TEST_* fixtures. Missing, stale, malformed, or
conflicting calendars must apply the documented fail-safe rather than
pretending event risk was assessed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.trade_management import (
    CALENDAR_SCHEMA_VERSION,
    FAILSAFE_EVENT_ID,
    CalendarError,
    CalendarEvent,
    CalendarHealthStatus,
    CalendarSnapshot,
    CompositeCalendarFeed,
    CsvSnapshotFeed,
    EconomicCalendarAdapter,
    EventRiskPolicy,
    FailSafeMode,
    HttpCalendarFeed,
    ImpactLevel,
    InMemoryCalendarFeed,
    JsonSnapshotFeed,
    normalize_calendar_timestamp,
    parse_calendar_snapshot,
)
from apex.trade_management.types import EventRiskWindow

REFRESHED = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
EVENT_AT = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def _payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": CALENDAR_SCHEMA_VERSION,
        "source_id": "test-source-a",
        "refreshed_at": REFRESHED.isoformat(),
        "events": [
            {
                "event_id": "test-usd-high-001",
                "title": "TEST_USD_HIGH_IMPACT",
                "currency": "USD",
                "impact": "HIGH",
                "scheduled_at": EVENT_AT.isoformat(),
                "category": "NFP",
            }
        ],
    }
    payload.update(overrides)
    return payload


def _assert_failsafe(windows: tuple[EventRiskWindow, ...], status: str) -> None:
    assert len(windows) == 1
    window = windows[0]
    assert window.event_id == FAILSAFE_EVENT_ID
    assert status in window.title
    assert window.impact == "HIGH"


@pytest.mark.failure
def test_naive_timestamp_is_rejected() -> None:
    with pytest.raises(CalendarError, match="timezone-aware"):
        normalize_calendar_timestamp(
            datetime(2026, 6, 15, 12, 0),
            field_name="scheduled_at",
        )
    with pytest.raises(CalendarError, match="explicit UTC offset"):
        normalize_calendar_timestamp(
            "2026-06-15T12:00:00",
            field_name="scheduled_at",
        )


@pytest.mark.failure
def test_numeric_epoch_timestamp_is_rejected() -> None:
    with pytest.raises(CalendarError, match="ISO-8601"):
        normalize_calendar_timestamp(1_718_452_800, field_name="scheduled_at")


@pytest.mark.failure
def test_malformed_json_payload_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(CalendarError, match="not valid JSON"):
        JsonSnapshotFeed(path).load()


@pytest.mark.failure
def test_missing_json_feed_file_is_missing(tmp_path: Path) -> None:
    adapter = EconomicCalendarAdapter(JsonSnapshotFeed(tmp_path / "absent.json"))
    health = adapter.refresh(REFRESHED)
    assert health.status is CalendarHealthStatus.MISSING
    _assert_failsafe(adapter.active_windows("EURUSD", EVENT_AT), "MISSING")


@pytest.mark.failure
def test_never_refreshed_adapter_fail_safes_when_feed_load_fails() -> None:
    class BoomFeed:
        def load(self) -> object:
            raise CalendarError("calendar HTTP feed unavailable: injected")

    adapter = EconomicCalendarAdapter(BoomFeed())  # type: ignore[arg-type]
    _assert_failsafe(adapter.active_windows("XAUUSD", EVENT_AT), "UNAVAILABLE")


@pytest.mark.failure
def test_stale_calendar_applies_fail_safe_window() -> None:
    snapshot = parse_calendar_snapshot(_payload())
    policy = EventRiskPolicy(stale_after=timedelta(hours=1))
    adapter = EconomicCalendarAdapter(InMemoryCalendarFeed(snapshot), policy=policy)
    adapter.refresh(REFRESHED)
    later = REFRESHED + timedelta(hours=2)
    health = adapter.health(later)
    assert health.status is CalendarHealthStatus.STALE
    _assert_failsafe(adapter.active_windows("EURUSD", later), "STALE")


@pytest.mark.failure
def test_future_refresh_timestamp_is_conflict() -> None:
    snapshot = parse_calendar_snapshot(_payload())
    adapter = EconomicCalendarAdapter(InMemoryCalendarFeed(snapshot))
    adapter.refresh(REFRESHED)
    earlier = REFRESHED - timedelta(minutes=5)
    health = adapter.health(earlier)
    assert health.status is CalendarHealthStatus.CONFLICT
    _assert_failsafe(adapter.active_windows("EURUSD", earlier), "CONFLICT")


@pytest.mark.failure
def test_unsupported_schema_and_duplicate_ids_are_malformed() -> None:
    with pytest.raises(CalendarError, match="schema_version"):
        parse_calendar_snapshot(_payload(schema_version="0.0.1"))
    dup = _payload()
    raw_events = dup["events"]
    assert isinstance(raw_events, list)
    first = raw_events[0]
    assert isinstance(first, dict)
    dup["events"] = [first, dict(first)]
    with pytest.raises(CalendarError, match="duplicate event_id"):
        parse_calendar_snapshot(dup)


@pytest.mark.failure
def test_malformed_event_fields_are_rejected() -> None:
    with pytest.raises(CalendarError, match="events must be a list"):
        parse_calendar_snapshot(_payload(events="nope"))
    bad_event = _payload(
        events=[
            {
                "event_id": "test-bad",
                "title": "TEST_BAD",
                "currency": "USD",
                "impact": "HIGH",
                "scheduled_at": EVENT_AT.isoformat(),
                "actual": "not-a-number",
            }
        ]
    )
    with pytest.raises(CalendarError, match="actual must be numeric"):
        parse_calendar_snapshot(bad_event)


@pytest.mark.failure
def test_csv_missing_file_and_empty_header(tmp_path: Path) -> None:
    missing = CsvSnapshotFeed(
        tmp_path / "nope.csv",
        refreshed_at=REFRESHED,
        source_id="csv",
    )
    with pytest.raises(CalendarError, match="missing"):
        missing.load()
    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(CalendarError, match="no header"):
        CsvSnapshotFeed(empty, refreshed_at=REFRESHED, source_id="csv").load()


@pytest.mark.failure
def test_conflicting_sources_fail_closed() -> None:
    left = parse_calendar_snapshot(_payload())
    right_payload = _payload(source_id="test-source-b")
    right_events = [
        {
            "event_id": "test-usd-high-001",
            "title": "TEST_USD_HIGH_IMPACT",
            "currency": "USD",
            "impact": "MEDIUM",
            "scheduled_at": EVENT_AT.isoformat(),
            "category": "NFP",
        }
    ]
    right_payload["events"] = right_events
    right = parse_calendar_snapshot(right_payload)
    feed = CompositeCalendarFeed(
        (InMemoryCalendarFeed(left), InMemoryCalendarFeed(right))
    )
    adapter = EconomicCalendarAdapter(feed)
    health = adapter.refresh(REFRESHED)
    assert health.status is CalendarHealthStatus.CONFLICT
    _assert_failsafe(adapter.active_windows("EURUSD", EVENT_AT), "CONFLICT")


@pytest.mark.failure
def test_agreeing_sources_merge_without_duplicates() -> None:
    left = parse_calendar_snapshot(_payload())
    right = parse_calendar_snapshot(_payload(source_id="test-source-b"))
    merged = CompositeCalendarFeed(
        (InMemoryCalendarFeed(left), InMemoryCalendarFeed(right))
    ).load()
    assert len(merged.events) == 1
    adapter = EconomicCalendarAdapter(InMemoryCalendarFeed(merged))
    adapter.refresh(REFRESHED)
    windows = adapter.active_windows("EURUSD", EVENT_AT)
    assert len(windows) == 1
    assert windows[0].event_id == "test-usd-high-001"


@pytest.mark.failure
def test_raise_mode_does_not_silently_return_empty(tmp_path: Path) -> None:
    adapter = EconomicCalendarAdapter(
        JsonSnapshotFeed(tmp_path / "apex-calendar-does-not-exist.json"),
        policy=EventRiskPolicy(fail_safe_mode=FailSafeMode.RAISE),
    )
    with pytest.raises(CalendarError, match="fail-safe"):
        adapter.active_windows("EURUSD", EVENT_AT)


@pytest.mark.failure
def test_http_feed_rejects_non_https_and_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(CalendarError, match="https"):
        HttpCalendarFeed("http://calendar.example.test/v1")
    monkeypatch.delenv("APEX_TEST_CALENDAR_KEY", raising=False)

    def unused_get(
        url: str,
        timeout_s: float,
        headers: Mapping[str, str],
    ) -> object:
        raise AssertionError("transport must not be called when key is missing")

    feed = HttpCalendarFeed(
        "https://calendar.example.test/v1",
        api_key_env="APEX_TEST_CALENDAR_KEY",
        http_get=unused_get,
    )
    with pytest.raises(CalendarError, match="unset"):
        feed.load()


@pytest.mark.failure
def test_http_malformed_remote_payload_is_rejected() -> None:
    def bad_get(
        url: str,
        timeout_s: float,
        headers: Mapping[str, str],
    ) -> object:
        _ = (url, timeout_s, headers)
        return ["not", "an", "object"]

    feed = HttpCalendarFeed(
        "https://calendar.example.test/v1",
        http_get=bad_get,
    )
    with pytest.raises(CalendarError, match="JSON object"):
        feed.load()


@pytest.mark.failure
def test_http_transport_exception_becomes_unavailable() -> None:
    def boom(
        url: str,
        timeout_s: float,
        headers: Mapping[str, str],
    ) -> object:
        _ = (url, timeout_s, headers)
        raise TimeoutError("injected timeout")

    feed = HttpCalendarFeed("https://calendar.example.test/v1", http_get=boom)
    adapter = EconomicCalendarAdapter(feed)
    health = adapter.refresh(REFRESHED)
    assert health.status is CalendarHealthStatus.UNAVAILABLE
    _assert_failsafe(adapter.active_windows("BTCUSD", EVENT_AT), "UNAVAILABLE")


@pytest.mark.failure
def test_naive_evaluation_time_is_rejected() -> None:
    snapshot = parse_calendar_snapshot(_payload())
    adapter = EconomicCalendarAdapter(InMemoryCalendarFeed(snapshot))
    with pytest.raises(CalendarError, match="timezone-aware"):
        adapter.active_windows("EURUSD", datetime(2026, 6, 15, 12, 0))


@pytest.mark.failure
def test_invalid_policy_and_event_invariants() -> None:
    with pytest.raises(CalendarError, match="stale_after"):
        EventRiskPolicy(stale_after=timedelta(0))
    with pytest.raises(CalendarError, match="non-negative"):
        EventRiskPolicy(high_pre=timedelta(minutes=-1))
    with pytest.raises(CalendarError, match="surprise_rel_threshold"):
        EventRiskPolicy(surprise_rel_threshold=-0.1)
    with pytest.raises(CalendarError, match="currency must be a non-empty string"):
        parse_calendar_snapshot(
            _payload(
                events=[
                    {
                        "event_id": "x",
                        "title": "TEST",
                        "currency": "",
                        "impact": "HIGH",
                        "scheduled_at": EVENT_AT.isoformat(),
                    }
                ]
            )
        )


@pytest.mark.failure
def test_json_snapshot_wrong_top_level_type(tmp_path: Path) -> None:
    path = tmp_path / "list.json"
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    with pytest.raises(CalendarError, match="JSON object"):
        JsonSnapshotFeed(path).load()


@pytest.mark.failure
def test_composite_feed_requires_at_least_one_source() -> None:
    with pytest.raises(CalendarError, match="at least one feed"):
        CompositeCalendarFeed(())


@pytest.mark.failure
def test_conflicting_release_times_beyond_tolerance() -> None:
    left = parse_calendar_snapshot(_payload())
    shifted = _payload(source_id="test-source-b")
    shifted["events"] = [
        {
            "event_id": "test-usd-high-001",
            "title": "TEST_USD_HIGH_IMPACT",
            "currency": "USD",
            "impact": "HIGH",
            "scheduled_at": (EVENT_AT + timedelta(minutes=10)).isoformat(),
            "category": "NFP",
        }
    ]
    right = parse_calendar_snapshot(shifted)
    with pytest.raises(CalendarError, match="conflicting"):
        CompositeCalendarFeed(
            (InMemoryCalendarFeed(left), InMemoryCalendarFeed(right))
        ).load()


@pytest.mark.failure
def test_direct_event_and_snapshot_invariants() -> None:
    aware = EVENT_AT
    with pytest.raises(CalendarError, match="event_id"):
        CalendarEvent(
            event_id=" ",
            title="TEST",
            currency="USD",
            scheduled_at=aware,
            impact=ImpactLevel.HIGH,
        )
    with pytest.raises(CalendarError, match="title"):
        CalendarEvent(
            event_id="x",
            title="",
            currency="USD",
            scheduled_at=aware,
            impact=ImpactLevel.HIGH,
        )
    with pytest.raises(CalendarError, match="timezone-aware"):
        CalendarEvent(
            event_id="x",
            title="TEST",
            currency="USD",
            scheduled_at=datetime(2026, 6, 15, 12, 0),
            impact=ImpactLevel.HIGH,
        )
    with pytest.raises(CalendarError, match="finite"):
        CalendarEvent(
            event_id="x",
            title="TEST",
            currency="USD",
            scheduled_at=aware,
            impact=ImpactLevel.HIGH,
            actual=float("nan"),
        )
    with pytest.raises(CalendarError, match="source_id"):
        CalendarSnapshot(
            schema_version=CALENDAR_SCHEMA_VERSION,
            source_id="",
            refreshed_at=REFRESHED,
            events=(),
        )
    with pytest.raises(CalendarError, match="surprise_abs_threshold"):
        EventRiskPolicy(surprise_abs_threshold=-1.0)
    with pytest.raises(CalendarError, match="timeout_s"):
        HttpCalendarFeed("https://calendar.example.test/v1", timeout_s=0.0)
    with pytest.raises(CalendarError, match="non-empty ISO-8601"):
        normalize_calendar_timestamp("  ", field_name="scheduled_at")
    with pytest.raises(CalendarError, match="not a valid ISO-8601"):
        normalize_calendar_timestamp("not-a-time", field_name="scheduled_at")
    with pytest.raises(CalendarError, match="finite"):
        parse_calendar_snapshot(
            _payload(
                events=[
                    {
                        "event_id": "test-inf",
                        "title": "TEST_INF",
                        "currency": "USD",
                        "impact": "HIGH",
                        "scheduled_at": EVENT_AT.isoformat(),
                        "actual": float("inf"),
                    }
                ]
            )
        )
    with pytest.raises(CalendarError, match="numeric"):
        parse_calendar_snapshot(
            _payload(
                events=[
                    {
                        "event_id": "test-bool",
                        "title": "TEST_BOOL",
                        "currency": "USD",
                        "impact": "HIGH",
                        "scheduled_at": EVENT_AT.isoformat(),
                        "forecast": True,
                    }
                ]
            )
        )
    with pytest.raises(CalendarError, match="must be an object"):
        parse_calendar_snapshot(_payload(events=["nope"]))
    with pytest.raises(CalendarError, match="source_id must be non-empty"):
        CsvSnapshotFeed(
            Path("unused.csv"),
            refreshed_at=REFRESHED,
            source_id=" ",
        )


@pytest.mark.failure
def test_malformed_refresh_is_classified_malformed() -> None:
    class BadFeed:
        def load(self) -> CalendarSnapshot:
            raise CalendarError("calendar snapshot is not valid JSON: injected")

    adapter = EconomicCalendarAdapter(BadFeed())
    health = adapter.refresh(REFRESHED)
    assert health.status is CalendarHealthStatus.MALFORMED
    _assert_failsafe(adapter.active_windows("EURUSD", EVENT_AT), "MALFORMED")


@pytest.mark.failure
def test_default_http_transport_rejects_http_and_bad_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apex.trade_management.calendar import _default_http_get_json

    with pytest.raises(CalendarError, match="non-HTTPS"):
        _default_http_get_json("http://calendar.example.test/v1", 1.0, {})

    class _Resp:
        def read(self) -> bytes:
            return b"{not-json"

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *args: object) -> None:
            _ = args

    monkeypatch.setattr(
        "apex.trade_management.calendar.urllib.request.urlopen",
        lambda req, timeout: _Resp(),
    )
    with pytest.raises(CalendarError, match="invalid JSON"):
        _default_http_get_json("https://calendar.example.test/v1", 1.0, {})


@pytest.mark.failure
def test_http_calendar_error_from_transport_is_reraised() -> None:
    def boom(
        url: str,
        timeout_s: float,
        headers: Mapping[str, str],
    ) -> object:
        _ = (url, timeout_s, headers)
        raise CalendarError("calendar HTTP feed unavailable: injected")

    feed = HttpCalendarFeed("https://calendar.example.test/v1", http_get=boom)
    with pytest.raises(CalendarError, match="unavailable"):
        feed.load()


@pytest.mark.failure
def test_merge_rejects_empty_and_accepts_single_snapshot() -> None:
    from apex.trade_management.calendar import merge_calendar_snapshots

    with pytest.raises(CalendarError, match="at least one calendar snapshot"):
        merge_calendar_snapshots((), conflict_tolerance=timedelta(minutes=1))
    snapshot = parse_calendar_snapshot(_payload())
    merged = merge_calendar_snapshots(
        (snapshot,),
        conflict_tolerance=timedelta(minutes=1),
    )
    assert merged is snapshot
