"""Unit tests for the economic calendar adapter, mapping, and event-risk policy.

Fixtures use synthetic TEST_* events and timestamps. They are not real
macroeconomic release times and must not be treated as a live calendar.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from apex.domain import Bar, Side, Timeframe
from apex.trade_management import (
    CALENDAR_SCHEMA_VERSION,
    BrokerSpecView,
    CalendarEvent,
    CalendarHealthStatus,
    CalendarSnapshot,
    CsvSnapshotFeed,
    EconomicCalendarAdapter,
    EventRiskPolicy,
    EventRiskRule,
    HttpCalendarFeed,
    ImpactLevel,
    InMemoryCalendarFeed,
    JsonSnapshotFeed,
    ManagedPosition,
    ManagementAction,
    ManagementContext,
    MarketView,
    NullCalendarProvider,
    PositionMgmtState,
    ProtectionStatus,
    QuoteView,
    StaticCalendarProvider,
    classify_impact,
    event_relevant_to_symbol,
    normalize_calendar_timestamp,
    parse_calendar_snapshot,
    relevant_currencies_for_symbol,
)
from apex.trade_management.types import EventRiskWindow

REFRESHED = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
EVENT_AT = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
PLUS2 = timezone(timedelta(hours=2))


def _event_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "event_id": "test-usd-high-001",
        "title": "TEST_USD_HIGH_IMPACT",
        "currency": "USD",
        "impact": "HIGH",
        "scheduled_at": EVENT_AT.isoformat(),
        "category": "NFP",
        "country": "US",
    }
    payload.update(overrides)
    return payload


def _snapshot_payload(
    events: list[dict[str, object]] | None = None,
    **overrides: object,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "schema_version": CALENDAR_SCHEMA_VERSION,
        "source_id": "test-local-snapshot",
        "refreshed_at": REFRESHED.isoformat(),
        "events": events if events is not None else [_event_payload()],
    }
    payload.update(overrides)
    return payload


def _event(**overrides: object) -> CalendarEvent:
    parsed = parse_calendar_snapshot(_snapshot_payload([_event_payload(**overrides)]))
    return parsed.events[0]


def _adapter(
    events: list[dict[str, object]] | None = None,
    *,
    policy: EventRiskPolicy | None = None,
    refreshed_at: datetime = REFRESHED,
) -> EconomicCalendarAdapter:
    snapshot = parse_calendar_snapshot(
        _snapshot_payload(events, refreshed_at=refreshed_at.isoformat())
    )
    adapter = EconomicCalendarAdapter(
        InMemoryCalendarFeed(snapshot),
        policy=policy,
    )
    adapter.refresh(REFRESHED)
    return adapter


@pytest.mark.unit
def test_null_and_static_providers_remain_unchanged() -> None:
    now = EVENT_AT
    assert NullCalendarProvider().active_windows("XAUUSD", now) == ()
    window = EventRiskWindow(
        event_id="static-1",
        symbol_or_currency="USD",
        title="TEST_STATIC",
        starts_at=now - timedelta(minutes=5),
        ends_at=now + timedelta(minutes=5),
    )
    matched = StaticCalendarProvider((window,)).active_windows("XAUUSD", now)
    assert matched == (window,)


@pytest.mark.unit
def test_normalize_timestamp_converts_offsets_to_utc() -> None:
    raw = datetime(2026, 6, 15, 14, 0, tzinfo=PLUS2)
    assert normalize_calendar_timestamp(raw, field_name="scheduled_at") == EVENT_AT
    assert (
        normalize_calendar_timestamp(
            "2026-06-15T14:00:00+02:00",
            field_name="scheduled_at",
        )
        == EVENT_AT
    )
    assert (
        normalize_calendar_timestamp("2026-06-15T12:00:00Z", field_name="scheduled_at")
        == EVENT_AT
    )


@pytest.mark.unit
def test_classify_impact_aliases() -> None:
    assert classify_impact("high") is ImpactLevel.HIGH
    assert classify_impact("3") is ImpactLevel.HIGH
    assert classify_impact("moderate") is ImpactLevel.MEDIUM
    assert classify_impact("yellow") is ImpactLevel.LOW
    assert classify_impact("mystery") is ImpactLevel.UNKNOWN
    assert classify_impact(None) is ImpactLevel.UNKNOWN
    assert classify_impact(ImpactLevel.MEDIUM) is ImpactLevel.MEDIUM


@pytest.mark.unit
def test_json_snapshot_feed_loads_and_normalises(tmp_path: Path) -> None:
    path = tmp_path / "calendar.json"
    payload = _snapshot_payload(
        [_event_payload(scheduled_at="2026-06-15T14:00:00+02:00")]
    )
    path.write_text(json.dumps(payload), encoding="utf-8")
    snapshot = JsonSnapshotFeed(path).load()
    assert snapshot.events[0].scheduled_at == EVENT_AT
    assert snapshot.refreshed_at == REFRESHED


@pytest.mark.unit
def test_csv_snapshot_feed_loads_rows(tmp_path: Path) -> None:
    path = tmp_path / "calendar.csv"
    path.write_text(
        "event_id,title,currency,impact,scheduled_at,category,country\n"
        "test-eur-med-001,TEST_EUR_MEDIUM,EUR,MEDIUM,"
        "2026-06-15T12:00:00Z,CPI,EU\n",
        encoding="utf-8",
    )
    snapshot = CsvSnapshotFeed(
        path,
        refreshed_at=REFRESHED,
        source_id="test-csv",
    ).load()
    assert snapshot.source_id == "test-csv"
    assert snapshot.events[0].currency == "EUR"
    assert snapshot.events[0].impact is ImpactLevel.MEDIUM
    assert snapshot.events[0].scheduled_at == EVENT_AT


@pytest.mark.unit
@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("EURUSD", frozenset({"EUR", "USD"})),
        ("EURGBP", frozenset({"EUR", "GBP"})),
        ("USDJPY", frozenset({"USD", "JPY"})),
        ("XAUUSD", frozenset({"XAU", "USD"})),
        ("XAGUSD", frozenset({"XAG", "USD"})),
        ("WTI", frozenset({"USD"})),
        ("USOIL", frozenset({"USD"})),
        ("BRENT", frozenset({"USD"})),
        ("UKOIL", frozenset({"USD"})),
        ("NATGAS", frozenset({"USD"})),
        ("XNGUSD", frozenset({"USD"})),
        ("BTCUSD", frozenset({"USD"})),
        ("BTCUSDT", frozenset({"USD"})),
    ],
)
def test_relevant_currencies_for_apex_universe(
    symbol: str,
    expected: frozenset[str],
) -> None:
    assert relevant_currencies_for_symbol(symbol) == expected


@pytest.mark.unit
def test_event_relevance_fx_metals_energy_and_btc() -> None:
    usd_nfp = _event()
    eur_cpi = _event(
        event_id="test-eur-001",
        title="TEST_EUR_CPI",
        currency="EUR",
        category="CPI",
    )
    gbp_only = _event(
        event_id="test-gbp-001",
        title="TEST_GBP_EVENT",
        currency="GBP",
        category="GDP",
    )
    usd_retail = _event(
        event_id="test-usd-retail-001",
        title="TEST_USD_RETAIL_SALES",
        currency="USD",
        category="RETAIL",
        impact="MEDIUM",
    )
    eia = _event(
        event_id="test-eia-001",
        title="TEST_EIA_CRUDE",
        currency="USD",
        category="EIA_CRUDE",
        impact="MEDIUM",
    )
    assert event_relevant_to_symbol(usd_nfp, "EURUSD")
    assert event_relevant_to_symbol(eur_cpi, "EURUSD")
    assert not event_relevant_to_symbol(gbp_only, "EURUSD")
    assert event_relevant_to_symbol(gbp_only, "EURGBP")
    assert event_relevant_to_symbol(usd_nfp, "XAUUSD")
    assert event_relevant_to_symbol(usd_nfp, "XAGUSD")
    assert event_relevant_to_symbol(eia, "WTI")
    assert event_relevant_to_symbol(eia, "BRENT")
    assert event_relevant_to_symbol(usd_nfp, "NATGAS")
    assert event_relevant_to_symbol(usd_nfp, "BTCUSD")
    assert not event_relevant_to_symbol(usd_retail, "BTCUSD")
    assert not event_relevant_to_symbol(eur_cpi, "BTCUSD")


@pytest.mark.unit
def test_high_and_medium_windows_use_configured_horizons() -> None:
    policy = EventRiskPolicy(
        high_pre=timedelta(minutes=30),
        high_post=timedelta(minutes=30),
        medium_pre=timedelta(minutes=15),
        medium_post=timedelta(minutes=15),
    )
    adapter = _adapter(
        [
            _event_payload(),
            _event_payload(
                event_id="test-usd-med-001",
                title="TEST_USD_MEDIUM_IMPACT",
                impact="MEDIUM",
                category="CPI",
            ),
        ],
        policy=policy,
    )
    at_minus_20 = EVENT_AT - timedelta(minutes=20)
    high_only = adapter.active_windows("EURUSD", at_minus_20)
    assert len(high_only) == 1
    assert high_only[0].event_id == "test-usd-high-001"
    assert high_only[0].impact == "HIGH"

    at_minus_10 = EVENT_AT - timedelta(minutes=10)
    both = adapter.active_windows("EURUSD", at_minus_10)
    assert {window.event_id for window in both} == {
        "test-usd-high-001",
        "test-usd-med-001",
    }

    after_medium = EVENT_AT + timedelta(minutes=16)
    high_post = adapter.active_windows("EURUSD", after_medium)
    assert [window.event_id for window in high_post] == ["test-usd-high-001"]

    after_high = EVENT_AT + timedelta(minutes=31)
    assert adapter.active_windows("EURUSD", after_high) == ()


@pytest.mark.unit
def test_surprise_hook_extends_post_event_window_only_after_release() -> None:
    policy = EventRiskPolicy(
        high_pre=timedelta(minutes=5),
        high_post=timedelta(minutes=5),
        surprise_extend=timedelta(minutes=20),
        surprise_rel_threshold=0.25,
    )
    adapter = _adapter(
        [_event_payload(actual=2.0, forecast=1.0)],
        policy=policy,
    )
    before = EVENT_AT - timedelta(minutes=1)
    assert adapter.active_windows("XAUUSD", before)
    just_after_base_post = EVENT_AT + timedelta(minutes=6)
    extended = adapter.active_windows("XAUUSD", just_after_base_post)
    assert len(extended) == 1
    assert extended[0].ends_at == EVENT_AT + timedelta(minutes=25)

    no_surprise = _adapter(
        [_event_payload(actual=1.05, forecast=1.0)],
        policy=policy,
    )
    assert no_surprise.active_windows("XAUUSD", just_after_base_post) == ()


@pytest.mark.unit
def test_custom_surprise_hook_is_invoked() -> None:
    seen: list[str] = []

    def hook(event: CalendarEvent, now: datetime) -> bool:
        seen.append(event.event_id)
        return now >= event.scheduled_at

    policy = EventRiskPolicy(
        high_pre=timedelta(minutes=1),
        high_post=timedelta(minutes=1),
        surprise_extend=timedelta(minutes=10),
        surprise_hook=hook,
    )
    adapter = _adapter([_event_payload()], policy=policy)
    later = EVENT_AT + timedelta(minutes=5)
    windows = adapter.active_windows("USDJPY", later)
    assert seen
    assert len(windows) == 1


@pytest.mark.unit
def test_fresh_empty_calendar_is_assessed_and_returns_no_windows() -> None:
    adapter = _adapter([])
    health = adapter.health(REFRESHED)
    assert health.status is CalendarHealthStatus.HEALTHY
    assert adapter.active_windows("EURUSD", EVENT_AT) == ()


@pytest.mark.unit
def test_adapter_auto_loads_on_first_query() -> None:
    snapshot = parse_calendar_snapshot(_snapshot_payload())
    adapter = EconomicCalendarAdapter(InMemoryCalendarFeed(snapshot))
    windows = adapter.active_windows("EURUSD", EVENT_AT)
    assert len(windows) == 1
    assert adapter.health(EVENT_AT).is_healthy


@pytest.mark.unit
def test_low_impact_ignored_unless_enabled() -> None:
    events = [
        _event_payload(
            event_id="test-usd-low-001",
            title="TEST_USD_LOW",
            impact="LOW",
            category="SPEECH",
        )
    ]
    ignored = _adapter(events)
    assert ignored.active_windows("EURUSD", EVENT_AT) == ()
    enabled = _adapter(events, policy=EventRiskPolicy(include_low=True))
    assert len(enabled.active_windows("EURUSD", EVENT_AT)) == 1


@pytest.mark.unit
def test_unknown_impact_treated_as_high_by_default() -> None:
    adapter = _adapter(
        [_event_payload(impact="not-a-real-label", event_id="test-unk-001")]
    )
    windows = adapter.active_windows("EURUSD", EVENT_AT - timedelta(minutes=20))
    assert len(windows) == 1
    assert windows[0].impact == "HIGH"


@pytest.mark.unit
def test_event_risk_rule_consumes_adapter_windows() -> None:
    adapter = _adapter()
    now = EVENT_AT
    bar = Bar(
        symbol="XAUUSD",
        timeframe=Timeframe.H1,
        timestamp=now - timedelta(hours=1),
        open=2000.0,
        high=2010.0,
        low=1990.0,
        close=2005.0,
        volume=1.0,
    )
    position = ManagedPosition(
        position_id="p1",
        strategy_id="s1",
        symbol="XAUUSD",
        side=Side.LONG,
        initial_lots=0.1,
        confirmed_lots=0.1,
        entry_price=2000.0,
        initial_stop=1980.0,
        initial_target=2040.0,
        confirmed_stop=1980.0,
        confirmed_target=2040.0,
        best_extreme=2005.0,
        best_close=2005.0,
        mfe_r=0.25,
        mae_r=0.0,
        bars_held=2,
        partials_done=0,
        accrued_cost_price=0.0,
        state=PositionMgmtState.OPEN_INITIAL,
        protection=ProtectionStatus.PROTECTED,
        opened_at=now - timedelta(hours=2),
    )
    ctx = ManagementContext(
        position=position,
        market=MarketView(closed_bars=(bar,), atr=10.0),
        quote=QuoteView(bid=2004.0, ask=2004.5, ts=now),
        spec=BrokerSpecView(tick_size=0.01, digits=2),
        now=now,
        event_calendar=adapter,
    )
    proposal = EventRiskRule(close_on_event=True).evaluate(
        ctx, policy_id="p", policy_version="1"
    )
    assert proposal is not None
    assert proposal.action is ManagementAction.CLOSE


@pytest.mark.unit
def test_parse_snapshot_sorts_events_deterministically() -> None:
    later = _event_payload(
        event_id="test-b",
        scheduled_at=(EVENT_AT + timedelta(hours=1)).isoformat(),
    )
    earlier = _event_payload(event_id="test-a")
    snapshot = parse_calendar_snapshot(_snapshot_payload([later, earlier]))
    assert [event.event_id for event in snapshot.events] == ["test-a", "test-b"]


@pytest.mark.unit
def test_in_memory_feed_returns_same_snapshot() -> None:
    snapshot = parse_calendar_snapshot(_snapshot_payload())
    assert InMemoryCalendarFeed(snapshot).load() is snapshot
    assert isinstance(snapshot, CalendarSnapshot)


@pytest.mark.unit
def test_optional_numeric_fields_accept_blank_and_numeric_strings() -> None:
    event = _event(actual="", forecast="1.25", previous=1)
    assert event.actual is None
    assert event.forecast == 1.25
    assert event.previous == 1.0


@pytest.mark.unit
def test_http_feed_uses_injected_transport_and_optional_env_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_get(url: str, timeout_s: float, headers: Mapping[str, str]) -> object:
        captured["url"] = url
        captured["timeout_s"] = timeout_s
        captured["headers"] = dict(headers)
        return _snapshot_payload()

    monkeypatch.setenv("APEX_TEST_CALENDAR_KEY", "test-secret-value")
    feed = HttpCalendarFeed(
        "https://calendar.example.test/v1/snapshot",
        api_key_env="APEX_TEST_CALENDAR_KEY",
        http_get=fake_get,
        timeout_s=3.0,
    )
    snapshot = feed.load()
    assert snapshot.events[0].event_id == "test-usd-high-001"
    headers = captured["headers"]
    assert isinstance(headers, dict)
    assert headers["Authorization"] == "Bearer test-secret-value"
    assert captured["url"] == "https://calendar.example.test/v1/snapshot"


@pytest.mark.unit
def test_adapter_exposes_policy_snapshot_and_auto_refresh() -> None:
    snapshot = parse_calendar_snapshot(_snapshot_payload())
    policy = EventRiskPolicy(include_medium=False)
    adapter = EconomicCalendarAdapter(
        InMemoryCalendarFeed(snapshot),
        policy=policy,
        auto_refresh=True,
    )
    assert adapter.policy is policy
    before = adapter.snapshot
    assert before is None
    windows = adapter.active_windows("EURUSD", EVENT_AT)
    after = adapter.snapshot
    assert after is snapshot
    assert len(windows) == 1


@pytest.mark.unit
def test_medium_events_can_be_excluded_and_abs_surprise_extends() -> None:
    medium = _adapter(
        [
            _event_payload(
                event_id="test-usd-med-001",
                title="TEST_USD_MEDIUM_IMPACT",
                impact="MEDIUM",
            )
        ],
        policy=EventRiskPolicy(include_medium=False),
    )
    assert medium.active_windows("EURUSD", EVENT_AT) == ()

    policy = EventRiskPolicy(
        high_pre=timedelta(minutes=1),
        high_post=timedelta(minutes=1),
        surprise_rel_threshold=None,
        surprise_abs_threshold=0.5,
        surprise_extend=timedelta(minutes=10),
    )
    surprised = _adapter(
        [_event_payload(actual=2.0, forecast=1.0)],
        policy=policy,
    )
    later = EVENT_AT + timedelta(minutes=5)
    windows = surprised.active_windows("EURUSD", later)
    assert len(windows) == 1
    assert windows[0].ends_at == EVENT_AT + timedelta(minutes=11)


@pytest.mark.unit
def test_unknown_impact_ignored_when_not_promoted() -> None:
    adapter = _adapter(
        [_event_payload(impact="mystery", event_id="test-unk-002")],
        policy=EventRiskPolicy(treat_unknown_as_high=False),
    )
    assert adapter.active_windows("EURUSD", EVENT_AT) == ()


@pytest.mark.unit
def test_default_http_transport_parses_injected_urlopen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apex.trade_management.calendar import _default_http_get_json

    class _Resp:
        def read(self) -> bytes:
            return json.dumps(_snapshot_payload()).encode("utf-8")

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *args: object) -> None:
            _ = args

    def fake_urlopen(req: object, timeout: float) -> _Resp:
        _ = (req, timeout)
        return _Resp()

    monkeypatch.setattr(
        "apex.trade_management.calendar.urllib.request.urlopen",
        fake_urlopen,
    )
    payload = _default_http_get_json(
        "https://calendar.example.test/v1/snapshot",
        2.0,
        {"Accept": "application/json"},
    )
    snapshot = parse_calendar_snapshot(payload)
    assert snapshot.events[0].event_id == "test-usd-high-001"
