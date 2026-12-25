"""Unit and failure-mode tests for ``apex.strategies``."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.domain import Bar, GovernanceError, Timeframe
from apex.governance import LifecycleStatus
from apex.observability import MetricsRegistry
from apex.strategies import (
    BtcRocTrendStrategy,
    BtcVolExpansionStrategy,
    InMemoryStrategyRegistry,
    SessionOrbStrategy,
    StrategyContext,
    T09DonchianEnsembleStrategy,
    T09ReplicaStrategy,
    VolSqueezeBreakoutStrategy,
    XauT09DonchianStrategy,
    atr,
    atr_short_window,
    build_shadow_strategy_registry,
    compute_file_sha256,
    compute_strategy_code_hash,
    load_lifecycle_catalog,
    load_pinned_hashes,
    map_research_lifecycle_stage,
    percentile_linear,
    session_clock,
    sma_closes,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = REPO_ROOT / "research" / "registry" / "strategy_registry.json"
PINNED_PATH = (
    REPO_ROOT
    / "research"
    / "live"
    / "forecasts"
    / "shadow_candidates_p1_p3_pinned_hashes.json"
)


def _make_bars(
    count: int,
    *,
    symbol: str = "BTCUSD",
    tf: Timeframe = Timeframe.H4,
    start: datetime = datetime(2025, 1, 1, 0, 0, tzinfo=UTC),
    step_minutes: int = 240,
    base: float = 100.0,
    slope: float = 0.5,
) -> list[Bar]:
    bars: list[Bar] = []
    for i in range(count):
        c = base + slope * i
        bars.append(
            Bar(
                symbol=symbol,
                timeframe=tf,
                timestamp=start + timedelta(minutes=step_minutes * i),
                open=c - 0.2,
                high=c + 1.0,
                low=c - 1.0,
                close=c,
                volume=10.0,
            )
        )
    return bars


@pytest.mark.unit
def test_indicators_basic_and_edge_cases() -> None:
    bars = _make_bars(20)
    assert atr(bars[:5], 14) == 0.0
    assert atr(bars, 0) == 0.0
    assert atr(bars, 14) > 0.0
    assert atr_short_window(bars[:1], 14) == 0.0
    assert atr_short_window(bars[:5], 14) > 0.0
    assert sma_closes(bars[:5], 10) == 0.0
    assert sma_closes(bars, 10) > 100.0
    assert percentile_linear([10.0], 25.0) == 10.0
    assert percentile_linear([1.0, 2.0, 3.0, 4.0], 50.0) == 2.5
    assert percentile_linear([1.0, 2.0, 3.0], 50.0) == 2.0


@pytest.mark.failure
def test_percentile_linear_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="empty"):
        percentile_linear([], 25.0)
    with pytest.raises(ValueError, match="Percentile q"):
        percentile_linear([1.0, 2.0], 101.0)


@pytest.mark.unit
def test_registry_loads_research_catalog_and_verifies_pinned_hashes() -> None:
    metrics = MetricsRegistry()
    registry = build_shadow_strategy_registry(
        catalog_path=CATALOG_PATH, metrics=metrics
    )
    assert len(registry.list_all()) == 10
    assert len(registry.list_active(LifecycleStatus.SHADOW)) == 10
    t09 = registry.get("T09_BTC_D1_CENT")
    assert registry.verify_code_hash(t09.metadata.strategy_id, t09.metadata.code_hash)
    assert not registry.verify_code_hash(t09.metadata.strategy_id, "deadbeef")

    # Catalog entry lookup
    entry = registry.get_catalog_entry("T01")
    assert entry.lifecycle_status is LifecycleStatus.RETIRED

    # Verify all pre-registered pinned files in the repo match their recorded SHA-256
    verified = registry.verify_pinned_files(PINNED_PATH, REPO_ROOT)
    assert len(verified) >= 10
    snap = metrics.snapshot()
    counters = snap["counters"]
    assert isinstance(counters, dict)
    assert counters["apex.strategies.registered"] == 10.0
    assert counters["apex.strategies.pin_verifications_passed"] == 1.0


@pytest.mark.unit
def test_lifecycle_stage_mapping_and_composite_hash(tmp_path: Path) -> None:
    assert map_research_lifecycle_stage("SHADOW MODE") is LifecycleStatus.SHADOW
    assert map_research_lifecycle_stage("REJECTED") is LifecycleStatus.RETIRED
    assert map_research_lifecycle_stage("DISCOVERED") is LifecycleStatus.EXPLORATORY
    assert map_research_lifecycle_stage("PAPER TRADING") is LifecycleStatus.DEMO_PAPER
    assert map_research_lifecycle_stage("PRODUCTION APPROVED") is LifecycleStatus.LIVE
    p1 = tmp_path / "a.py"
    p2 = tmp_path / "b.py"
    p1.write_text("x = 1\n", encoding="utf-8")
    p2.write_text("y = 2\n", encoding="utf-8")
    h1 = compute_strategy_code_hash([p1, p2])
    h2 = compute_strategy_code_hash([p2, p1])
    assert h1 == h2
    assert len(compute_file_sha256(p1)) == 64


@pytest.mark.failure
def test_registry_fail_closed_errors(tmp_path: Path) -> None:
    reg = InMemoryStrategyRegistry()
    s1 = T09DonchianEnsembleStrategy()
    reg.register(s1)
    with pytest.raises(GovernanceError, match="Duplicate"):
        reg.register(s1)
    with pytest.raises(GovernanceError, match="not registered"):
        reg.get("NO_SUCH_ID")
    with pytest.raises(GovernanceError, match="not registered"):
        reg.verify_code_hash("NO_SUCH_ID", "abc")
    with pytest.raises(GovernanceError, match="not found"):
        reg.get_catalog_entry("MISSING")
    with pytest.raises(GovernanceError, match="Unknown research lifecycle"):
        map_research_lifecycle_stage("MADE_UP_STAGE")
    with pytest.raises(GovernanceError, match="At least one"):
        compute_strategy_code_hash([])
    with pytest.raises(GovernanceError, match="not found"):
        compute_file_sha256(tmp_path / "missing.py")
    with pytest.raises(GovernanceError, match="Code hash mismatch"):
        reg.register(
            T09DonchianEnsembleStrategy(strategy_id="T09_ALT"),
            expected_code_hash="0" * 64,
        )

    # Tampered pinned file must raise GovernanceError
    src_file = tmp_path / "strat.py"
    src_file.write_text("original\n", encoding="utf-8")
    pin_json = tmp_path / "pins.json"
    pin_json.write_text(
        json.dumps(
            {
                "files": {
                    "strat.py": {
                        "sha256_at_recorded_commit": compute_file_sha256(src_file)
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    assert len(load_pinned_hashes(pin_json)) == 1
    src_file.write_text("tampered!\n", encoding="utf-8")
    with pytest.raises(GovernanceError, match="Pinned file hash mismatch"):
        reg.verify_pinned_files(pin_json, tmp_path)

    # Malformed catalog / missing files
    with pytest.raises(GovernanceError, match="not found"):
        load_lifecycle_catalog(tmp_path / "nope.json")
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    with pytest.raises(GovernanceError, match="Failed to parse"):
        load_lifecycle_catalog(bad_json)
    bad_json.write_text("{}", encoding="utf-8")
    with pytest.raises(GovernanceError, match="Malformed"):
        load_lifecycle_catalog(bad_json)


@pytest.mark.unit
def test_session_orb_dst_clock_bst_vs_gmt() -> None:
    # Summer BST (UTC+1): 07:00 UTC is 08:00 London local (inside 08-09 range)
    summer = datetime(2025, 7, 15, 7, 0, tzinfo=UTC)
    _, summer_hr = session_clock(summer, "ORB_LONDON")
    assert summer_hr == 8.0

    # Winter GMT (UTC+0): 07:00 UTC is 07:00 London local; 08:00 UTC is 08:00 local
    winter_7 = datetime(2025, 1, 15, 7, 0, tzinfo=UTC)
    winter_8 = datetime(2025, 1, 15, 8, 0, tzinfo=UTC)
    _, w7_hr = session_clock(winter_7, "ORB_LONDON")
    _, w8_hr = session_clock(winter_8, "ORB_LONDON")
    assert w7_hr == 7.0
    assert w8_hr == 8.0

    # Asian session stays on UTC year-round
    _, asia_hr = session_clock(summer, "ORB_ASIAN")
    assert asia_hr == 7.0


@pytest.mark.unit
def test_strategies_ignore_wrong_symbol_and_reset_cleanly() -> None:
    bars = _make_bars(100, symbol="ETHUSD")
    ctx = StrategyContext(symbol="ETHUSD", timeframe=Timeframe.H4, bars=bars)
    t09 = T09DonchianEnsembleStrategy()
    assert t09.generate_signal(ctx) is None
    t09.reset_state()
    assert T09ReplicaStrategy().generate_signal(ctx) is None
    assert XauT09DonchianStrategy().generate_signal(ctx) is None
    assert VolSqueezeBreakoutStrategy().generate_signal(ctx) is None
    assert BtcRocTrendStrategy().generate_signal(ctx) is None
    assert BtcVolExpansionStrategy().generate_signal(ctx) is None
    assert SessionOrbStrategy().generate_signal(ctx) is None


@pytest.mark.failure
def test_t09_invalid_parameters_fail_closed() -> None:
    with pytest.raises(ValueError, match="mode"):
        T09DonchianEnsembleStrategy(mode="short_only")
    with pytest.raises(ValueError, match="channels"):
        T09DonchianEnsembleStrategy(channels=())
    with pytest.raises(ValueError, match="stop_atr_mult"):
        T09DonchianEnsembleStrategy(stop_atr_mult=0.0)


@pytest.mark.unit
def test_strategy_causality_no_lookahead() -> None:
    bars = _make_bars(
        120, symbol="BTCUSD", tf=Timeframe.D1, step_minutes=1440, slope=2.0
    )
    s_a = T09DonchianEnsembleStrategy(channels=(10, 20, 40, 80))
    s_b = T09DonchianEnsembleStrategy(channels=(10, 20, 40, 80))

    # Mutate future bars after index 95 in series B
    mutated = list(bars)
    for i in range(96, len(mutated)):
        b = mutated[i]
        mutated[i] = Bar(
            symbol=b.symbol,
            timeframe=b.timeframe,
            timestamp=b.timestamp,
            open=b.open * 0.2,
            high=b.high * 0.2,
            low=b.low * 0.2,
            close=b.close * 0.2,
        )

    for i in range(96):
        sig_a = s_a.generate_signal(
            StrategyContext("BTCUSD", Timeframe.D1, bars[: i + 1])
        )
        sig_b = s_b.generate_signal(
            StrategyContext("BTCUSD", Timeframe.D1, mutated[: i + 1])
        )
        assert sig_a == sig_b
