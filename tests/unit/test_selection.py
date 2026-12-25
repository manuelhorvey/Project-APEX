"""Unit, causality, and failure-mode tests for ``apex.selection``."""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from apex.domain import GovernanceError, Timeframe
from apex.observability import MetricsRegistry
from apex.regimes import RegimeLabel, RegimeState
from apex.selection import (
    BmaSkepticalSelector,
    EqualWeightSelector,
    InMemoryChallengerLogger,
    JsonlChallengerLogger,
    SelectionWeights,
    ThompsonBanditSelector,
    compute_return_stats,
    quarter_key,
)


def _make_return_history(
    days: int = 260,
) -> tuple[list[str], dict[str, dict[str, float]], dict[str, dict[str, str]]]:
    rng = random.Random(123)  # noqa: S311
    start = datetime(2024, 1, 1, tzinfo=UTC)
    dates = [(start + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    hist = {
        "BTC_T09": {d: rng.gauss(0.0014, 0.012) for d in dates},
        "BTC_ROC": {d: rng.gauss(0.0009, 0.013) for d in dates},
        "XAU_T09": {d: rng.gauss(0.0011, 0.009) for d in dates},
        "NZD_SQZ": {d: rng.gauss(-0.0004, 0.010) for d in dates},
    }
    regimes = {
        inst: {
            d: ("TREND_LOWVOL" if i % 2 == 0 else "RANGE_HIGHVOL")
            for i, d in enumerate(dates)
        }
        for inst in ("BTCUSD", "XAUUSD", "NZDJPY")
    }
    return dates, hist, regimes


@pytest.mark.unit
def test_equal_weight_selector_normalized_and_authoritative() -> None:
    metrics = MetricsRegistry()
    sel = EqualWeightSelector(metrics=metrics)
    assert sel.selector_id == "M6_EQUAL_WEIGHT"
    ts = datetime(2025, 1, 15, tzinfo=UTC)
    res = sel.compute_weights(["A", "B", "C", "D"], timestamp=ts)
    assert res.has_authority is True
    assert res.timestamp == ts
    assert math.isclose(sum(res.weights.values()), 1.0, abs_tol=1e-12)
    assert all(math.isclose(v, 0.25) for v in res.weights.values())


@pytest.mark.failure
def test_equal_weight_selector_rejects_empty_or_duplicate_ids() -> None:
    sel = EqualWeightSelector()
    with pytest.raises(ValueError, match="at least one"):
        sel.compute_weights([])
    with pytest.raises(ValueError, match="duplicates"):
        sel.compute_weights(["A", "A"])


@pytest.mark.unit
def test_return_stats_basic_and_short_slice() -> None:
    short = compute_return_stats([0.01, -0.005])
    assert short.n == 2
    assert short.sharpe == 0.0
    pos = compute_return_stats([0.01, 0.02, 0.005, 0.015] * 10)
    assert pos.n == 40
    assert pos.sharpe > 0.0
    assert pos.pf == 9.99


@pytest.mark.unit
def test_bma_and_thompson_challengers_strict_causality() -> None:
    dates, hist, regimes = _make_return_history(260)
    instruments = ["BTCUSD", "NZDJPY", "XAUUSD"]
    inst_to_cands = {
        "BTCUSD": ["BTC_ROC", "BTC_T09"],
        "NZDJPY": ["NZD_SQZ"],
        "XAUUSD": ["XAU_T09"],
    }
    decision_date = dates[200]

    # Mutate all returns ON OR AFTER decision_date
    mutated = {
        k: {d: (0.5 if d >= decision_date else v) for d, v in series.items()}
        for k, series in hist.items()
    }

    metrics = MetricsRegistry()
    bma = BmaSkepticalSelector(metrics=metrics)
    d1 = bma.evaluate(
        decision_date=decision_date,
        instruments=instruments,
        inst_to_cands=inst_to_cands,
        return_history=hist,
    )
    d2 = bma.evaluate(
        decision_date=decision_date,
        instruments=instruments,
        inst_to_cands=inst_to_cands,
        return_history=mutated,
    )
    assert d1.weights.has_authority is False
    assert dict(d1.weights.weights) == dict(d2.weights.weights)
    assert dict(d1.expected_sharpe) == dict(d2.expected_sharpe)
    assert dict(d1.chosen_per_instrument) == dict(d2.chosen_per_instrument)
    assert math.isclose(sum(d1.weights.weights.values()), 1.0, abs_tol=1e-12)

    bandit = ThompsonBanditSelector(seed=42, metrics=metrics)
    b1 = bandit.evaluate(
        decision_date=decision_date,
        instruments=instruments,
        inst_to_cands=inst_to_cands,
        return_history=hist,
        regime_map=regimes,
        prev_choice={"BTCUSD": "BTC_T09"},
    )
    b2 = bandit.evaluate(
        decision_date=decision_date,
        instruments=instruments,
        inst_to_cands=inst_to_cands,
        return_history=mutated,
        regime_map=regimes,
        prev_choice={"BTCUSD": "BTC_T09"},
    )
    assert b1.weights.has_authority is False
    assert dict(b1.weights.weights) == dict(b2.weights.weights)
    assert dict(b1.chosen_per_instrument) == dict(b2.chosen_per_instrument)

    # Protocol adapter compute_weights works with RegimeState
    reg_state = RegimeState(
        symbol="BTCUSD",
        timeframe=Timeframe.D1,
        timestamp=datetime(2024, 7, 19, tzinfo=UTC),
        label=RegimeLabel.TRENDING_LOW_VOL,
        confidence=0.7,
    )
    bma_proto = BmaSkepticalSelector(
        return_history=hist,
        instrument_map={"BTC_T09": "BTCUSD", "XAU_T09": "XAUUSD"},
    )
    w_proto = bma_proto.compute_weights(["BTC_T09", "XAU_T09"], regime=reg_state)
    assert w_proto.has_authority is False
    bandit_proto = ThompsonBanditSelector(
        return_history=hist,
        instrument_map={"BTC_T09": "BTCUSD", "XAU_T09": "XAUUSD"},
        regime_map=regimes,
    )
    wb_proto = bandit_proto.compute_weights(["BTC_T09", "XAU_T09"], regime=reg_state)
    assert wb_proto.has_authority is False


@pytest.mark.unit
def test_challenger_loggers_record_and_deduplicate_quarters(tmp_path: Path) -> None:
    metrics = MetricsRegistry()
    mem = InMemoryChallengerLogger(metrics=metrics)
    ts1 = datetime(2025, 2, 10, tzinfo=UTC)
    ts2 = datetime(2025, 3, 20, tzinfo=UTC)  # same quarter Q1
    ts3 = datetime(2025, 4, 2, tzinfo=UTC)  # Q2
    assert quarter_key(ts1) == (2025, 1)
    assert quarter_key(ts3) == (2025, 2)

    w1 = SelectionWeights(
        "M3_BMA_SKEPTICAL", ts1, {"BTC_T09": 1.0}, has_authority=False
    )
    w2 = SelectionWeights(
        "M3_BMA_SKEPTICAL", ts2, {"BTC_T09": 1.0}, has_authority=False
    )
    w3 = SelectionWeights(
        "M3_BMA_SKEPTICAL", ts3, {"BTC_T09": 1.0}, has_authority=False
    )
    assert mem.maybe_record_quarter(w1) is True
    assert mem.maybe_record_quarter(w2) is False
    assert mem.maybe_record_quarter(w3) is True
    assert len(mem.records) == 2

    jsonl = JsonlChallengerLogger(path=tmp_path / "challengers.jsonl", metrics=metrics)
    assert jsonl.read_records() == []
    jsonl.record(w1)
    recs = jsonl.read_records()
    assert len(recs) == 1
    assert recs[0]["capital_authority"] == "none"
    assert recs[0]["has_authority"] is False


@pytest.mark.failure
def test_challenger_logger_rejects_authoritative_weights(tmp_path: Path) -> None:
    auth = SelectionWeights(
        "M6_EQUAL_WEIGHT",
        datetime(2025, 1, 1, tzinfo=UTC),
        {"BTC_T09": 1.0},
        has_authority=True,
    )
    mem = InMemoryChallengerLogger()
    with pytest.raises(GovernanceError, match="has_authority=True"):
        mem.record(auth)
    with pytest.raises(GovernanceError, match="has_authority=True"):
        mem.maybe_record_quarter(auth)
    jsonl = JsonlChallengerLogger(path=tmp_path / "c.jsonl")
    with pytest.raises(GovernanceError, match="has_authority=True"):
        jsonl.record(auth)
