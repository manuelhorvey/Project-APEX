"""Tests for Exness Pro 8-book demo profile, horizon tagging, and portfolio guards."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from apex.brokers import JsonBrokerProfileLoader, default_profiles_dir
from apex.domain import Instrument, OrderIntent, Position, Side, Signal, Timeframe
from apex.portfolio import EqualWeightPortfolioConstructor, PortfolioState, SlotSpec
from apex.runtime.config import RuntimeConfig, load_runtime_config
from apex.runtime.demo_profiles import (
    DEMO_PRO_8_BOOK_ASSUMPTIONS,
    EXCLUDED_NEGATIVE_CONTROL_IDS,
    EXNESS_PRO_DEMO_8BOOK,
    evaluate_scalping_horizon_gate,
    exness_pro_demo_8_books,
)
from apex.selection import SelectionWeights


def _pro_instrument(symbol: str) -> Instrument:
    loader = JsonBrokerProfileLoader(profiles_dir=default_profiles_dir())
    profile = loader.load("exness-pro")
    spec = profile.symbols[symbol]
    return spec.instrument


def test_exness_pro_demo_8book_profile_lineup_and_invariants(tmp_path: Path) -> None:
    cfg_path = tmp_path / "demo.yaml"
    cfg_path.write_text(
        f"""
schema_version: "1.0"
environment: demo
shadow_profile: {EXNESS_PRO_DEMO_8BOOK}
monitoring:
  state_dir: {tmp_path / "state"}
""",
        encoding="utf-8",
    )
    cfg = load_runtime_config(cfg_path)
    assert isinstance(cfg, RuntimeConfig)
    assert cfg.broker_profile == "exness-pro"
    assert cfg.trade_management_enabled is False
    assert cfg.max_concurrent_positions == 4
    assert cfg.allow_opposite_symbol_positions is False
    assert cfg.max_positions_per_symbol == 2
    assert cfg.portfolio_sizing.mode == "equal_weight"
    assert cfg.execution_safety.live_broker_enabled is False
    assert len(cfg.books) == 8
    assert len(DEMO_PRO_8_BOOK_ASSUMPTIONS) == 8

    ids = {b.book_id for b in cfg.books}
    assert ids.isdisjoint(EXCLUDED_NEGATIVE_CONTROL_IDS)
    assert all(b.broker_profile == "exness-pro" for b in cfg.books)

    horizons = {b.book_id: b.resolved_horizon for b in cfg.books}
    assert horizons["T09_BTC_D1_CENT"] == "SWING"
    assert horizons["P1_XAUUSD_T09_H4_CENT"] == "SWING"
    assert horizons["P1_NZDJPY_SQZ_H4_STD"] == "SWING"
    assert horizons["P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20"] == "INTRADAY"


def test_scalping_horizon_gate_vetoed_by_evidence_registry(tmp_path: Path) -> None:
    repo_registry = Path("research/scalping/evidence_registry.json")
    status = evaluate_scalping_horizon_gate(repo_registry)
    assert status.horizon == "SCALPING"
    assert status.allowed is False
    assert status.approved_pairs == ()
    assert status.reason == "QUANT_EVIDENCE_REGISTRY_NO_APPROVED_PAIRS"
    assert status.registry_sha256 is not None

    missing = evaluate_scalping_horizon_gate(tmp_path / "missing.json")
    assert missing.allowed is False
    assert missing.reason == "QUANT_EVIDENCE_REGISTRY_MISSING"


def test_no_opposite_symbol_positions_blocks_conflicting_btc_books() -> None:
    btc = _pro_instrument("BTCUSD")
    slots = [
        SlotSpec(
            slot_id="T09_BTC_D1_CENT",
            strategy_id="T09_BTC_D1_CENT",
            symbol="BTCUSD",
            instrument=btc,
            priority=1,
            slot_risk_pct=0.01,
            horizon="SWING",
        ),
        SlotSpec(
            slot_id="T09_BTC_H4_CENT",
            strategy_id="T09_BTC_H4_CENT",
            symbol="BTCUSD",
            instrument=btc,
            priority=2,
            slot_risk_pct=0.01,
            horizon="SWING",
        ),
        SlotSpec(
            slot_id="P2_BTCUSD_ROC_H4_CENT",
            strategy_id="P2_BTCUSD_ROC_H4_CENT",
            symbol="BTCUSD",
            instrument=btc,
            priority=6,
            slot_risk_pct=0.01,
            horizon="SWING",
        ),
    ]
    ctor = EqualWeightPortfolioConstructor(
        slots,
        max_concurrent_positions=4,
        allow_opposite_symbol_positions=False,
        max_positions_per_symbol=2,
    )
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    state = PortfolioState(
        timestamp=now,
        equity_usd=504.55,
        peak_equity_usd=504.55,
        open_positions=(),
        mark_prices={"BTCUSD": 50000.0},
    )
    weights = SelectionWeights(
        selector_id="equal_weight",
        timestamp=now,
        weights={s.strategy_id: 1.0 / len(slots) for s in slots},
    )
    # Priority 1 LONG, Priority 2 SHORT (blocked), Priority 6 LONG (hits cap 2)
    signals = [
        Signal(
            timestamp=now,
            symbol="BTCUSD",
            timeframe=Timeframe.D1,
            strategy_id="T09_BTC_D1_CENT",
            direction=1,
            strength=1.0,
            stop_distance=400.0,
        ),
        Signal(
            timestamp=now,
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            strategy_id="T09_BTC_H4_CENT",
            direction=-1,
            strength=1.0,
            stop_distance=400.0,
        ),
        Signal(
            timestamp=now,
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            strategy_id="P2_BTCUSD_ROC_H4_CENT",
            direction=1,
            strength=1.0,
            stop_distance=400.0,
        ),
    ]
    alloc = ctor.build_intents(signals, weights, state)
    assert [i.strategy_id for i in alloc.intents] == [
        "T09_BTC_D1_CENT",
        "P2_BTCUSD_ROC_H4_CENT",
    ]
    assert all(i.horizon == "SWING" for i in alloc.intents)
    skipped = {s.strategy_id: s.reason for s in ctor.last_skipped}
    assert skipped["T09_BTC_H4_CENT"] == "opposite_symbol_position_blocked"


def test_btcusd_priority_and_max_positions_per_symbol_cap() -> None:
    btc = _pro_instrument("BTCUSD")
    slots = [
        SlotSpec(
            slot_id=f"BTC_{p}",
            strategy_id=f"BTC_{p}",
            symbol="BTCUSD",
            instrument=btc,
            priority=p,
            slot_risk_pct=0.01,
            horizon="SWING",
        )
        for p in (1, 2, 3)
    ]
    ctor = EqualWeightPortfolioConstructor(
        slots,
        max_concurrent_positions=4,
        allow_opposite_symbol_positions=False,
        max_positions_per_symbol=2,
    )
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    state = PortfolioState(
        timestamp=now,
        equity_usd=504.55,
        peak_equity_usd=504.55,
        open_positions=(),
        mark_prices={"BTCUSD": 50000.0},
    )
    weights = SelectionWeights(
        selector_id="equal_weight",
        timestamp=now,
        weights={s.strategy_id: 1.0 / len(slots) for s in slots},
    )
    signals = [
        Signal(
            timestamp=now,
            symbol="BTCUSD",
            timeframe=Timeframe.H4,
            strategy_id=f"BTC_{p}",
            direction=1,
            strength=1.0,
            stop_distance=400.0,
        )
        for p in (1, 2, 3)
    ]
    alloc = ctor.build_intents(signals, weights, state)
    assert [i.strategy_id for i in alloc.intents] == ["BTC_1", "BTC_2"]
    skipped = {s.strategy_id: s.reason for s in ctor.last_skipped}
    assert skipped["BTC_3"] == "max_symbol_positions_reached"


def test_min_lot_exception_proposal_at_504_usd_and_scalping_excluded() -> None:
    xau = _pro_instrument("XAUUSD")
    slots = [
        SlotSpec(
            slot_id="P1_XAUUSD_T09_H4_CENT",
            strategy_id="P1_XAUUSD_T09_H4_CENT",
            symbol="XAUUSD",
            instrument=xau,
            priority=1,
            slot_risk_pct=0.01,
            horizon="SWING",
        ),
        SlotSpec(
            slot_id="SCALP_XAU_M5",
            strategy_id="SCALP_XAU_M5",
            symbol="XAUUSD",
            instrument=xau,
            priority=2,
            slot_risk_pct=0.01,
            horizon="SCALPING",
        ),
    ]
    ctor = EqualWeightPortfolioConstructor(
        slots,
        max_concurrent_positions=4,
        allow_opposite_symbol_positions=False,
        allow_min_lot_exception=True,
        min_lot_exception_max_risk_pct=0.035,
        min_lot_exception_max_concurrent=1,
    )
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    state = PortfolioState(
        timestamp=now,
        equity_usd=504.55,
        peak_equity_usd=504.55,
        open_positions=(),
        mark_prices={"XAUUSD": 2650.0},
    )
    weights = SelectionWeights(
        selector_id="equal_weight",
        timestamp=now,
        weights={"P1_XAUUSD_T09_H4_CENT": 0.5, "SCALP_XAU_M5": 0.5},
    )
    # 0.01 lot XAUUSD with $17 stop = $17 risk (3.37% <= 3.5% cap) -> proposed for SWING
    sig_swing = Signal(
        timestamp=now,
        symbol="XAUUSD",
        timeframe=Timeframe.H4,
        strategy_id="P1_XAUUSD_T09_H4_CENT",
        direction=1,
        strength=1.0,
        stop_distance=17.0,
    )
    sig_scalp = Signal(
        timestamp=now,
        symbol="XAUUSD",
        timeframe=Timeframe.M15,
        strategy_id="SCALP_XAU_M5",
        direction=1,
        strength=1.0,
        stop_distance=17.0,
    )
    alloc = ctor.build_intents([sig_swing, sig_scalp], weights, state)
    assert len(alloc.intents) == 1
    assert isinstance(alloc.intents[0], OrderIntent)
    assert alloc.intents[0].strategy_id == "P1_XAUUSD_T09_H4_CENT"
    assert alloc.intents[0].lots == 0.01
    assert alloc.intents[0].horizon == "SWING"
    skipped = {s.strategy_id: s.reason for s in ctor.last_skipped}
    assert skipped["SCALP_XAU_M5"] == "below_min_lot"

    # $25 stop on 0.01 lot XAUUSD = $25 risk (4.95% > 3.5% cap) -> skipped
    sig_too_wide = Signal(
        timestamp=now,
        symbol="XAUUSD",
        timeframe=Timeframe.H4,
        strategy_id="P1_XAUUSD_T09_H4_CENT",
        direction=1,
        strength=1.0,
        stop_distance=25.0,
    )
    alloc2 = ctor.build_intents([sig_too_wide], weights, state)
    assert alloc2.intents == ()


def test_close_intent_sets_reduce_position_id_and_horizon() -> None:
    btc = _pro_instrument("BTCUSD")
    slot = SlotSpec(
        slot_id="T09_BTC_H4_CENT",
        strategy_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        instrument=btc,
        priority=2,
        slot_risk_pct=0.01,
        horizon="SWING",
    )
    ctor = EqualWeightPortfolioConstructor([slot])
    now = datetime(2026, 12, 31, 10, 0, tzinfo=UTC)
    pos = Position(
        position_id="3600061697",
        strategy_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        side=Side.LONG,
        lots=0.01,
        entry_price=50000.0,
        opened_at=now,
        stop_price=49500.0,
    )
    state = PortfolioState(
        timestamp=now,
        equity_usd=504.55,
        peak_equity_usd=504.55,
        open_positions=(pos,),
        mark_prices={"BTCUSD": 50200.0},
    )
    weights = SelectionWeights(
        selector_id="equal_weight",
        timestamp=now,
        weights={"T09_BTC_H4_CENT": 1.0},
    )
    sig = Signal(
        timestamp=now,
        symbol="BTCUSD",
        timeframe=Timeframe.H4,
        strategy_id="T09_BTC_H4_CENT",
        direction=0,
        strength=0.0,
    )
    alloc = ctor.build_intents([sig], weights, state)
    assert len(alloc.intents) == 1
    close_intent = alloc.intents[0]
    assert close_intent.reduce_only is True
    assert close_intent.reduce_position_id == "3600061697"
    assert close_intent.horizon == "SWING"


def test_exness_pro_demo_8_books_helper_returns_8_pro_books() -> None:
    books = exness_pro_demo_8_books(data_source="historical")
    assert len(books) == 8
    assert all(b.broker_profile == "exness-pro" for b in books)
    assert all(b.data_source == "historical" for b in books)
