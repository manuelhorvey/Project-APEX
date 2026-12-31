"""Unit tests for the versioned, SHA-256-verified scalping evidence registry."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from apex.domain import AssetClass, Side, Timeframe
from apex.scalping import (
    DEFAULT_EVIDENCE_REGISTRY_PATH,
    AgentVerdict,
    CostAdjustedExpectancy,
    EvidenceRegistryError,
    QuantitativeValidationAgent,
    ScalpingOpportunity,
    ScalpingStrategyKind,
    compute_registry_sha256,
    load_evidence_registry,
)


def _make_opp(
    *,
    strategy_id: str = "SCALP_EMA_PULLBACK_M15",
    symbol: str = "EURUSD",
    ev_positive: bool = True,
) -> ScalpingOpportunity:
    now = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)
    exp = CostAdjustedExpectancy(
        lots=0.01,
        gross_reward_usd=1.5,
        gross_risk_usd=0.5,
        spread_cost_usd=0.06,
        commission_usd=0.0,
        slippage_cost_usd=0.04,
        total_cost_usd=0.10,
        net_reward_usd=1.40 if ev_positive else -0.10,
        net_risk_usd=0.60,
        net_rr=2.6 if ev_positive else 0.0,
        win_prob_estimate=0.40,
        expected_value_usd=0.20 if ev_positive else -0.20,
        cost_to_reward_ratio=0.067,
        is_positive=ev_positive,
    )
    return ScalpingOpportunity(
        opportunity_id="opp-test-001",
        symbol=symbol,
        asset_class=AssetClass.FX,
        timeframe=Timeframe.M15,
        strategy_kind=ScalpingStrategyKind.EMA_PULLBACK,
        strategy_id=strategy_id,
        side=Side.LONG,
        entry_price=1.0800,
        stop_loss=1.0750,
        take_profit=1.0950,
        stop_distance=0.0050,
        target_distance=0.0150,
        atr=0.0040,
        regime="TREND_UP",
        expectancy=exp,
        rank_score=75.0,
        created_at=now,
    )


def _write_signed_registry(
    path: Path,
    approved_entries: list[dict[str, Any]],
    *,
    schema_version: str = "1.0.0",
) -> Path:
    payload: dict[str, Any] = {
        "schema_version": schema_version,
        "generated_at_utc": "2026-12-31T09:00:00+00:00",
        "preregistration_path": "research/scalping/PREREGISTRATION.md",
        "results_path": "research/scalping/results/walkforward_results.json",
        "results_sha256": "a" * 64,
        "account_reference_usd": 54.31,
        "n_trials_study": 765,
        "n_trials_cumulative": 42765,
        "total_pairs_evaluated": 85,
        "approved_pairs_count": len(approved_entries),
        "approved_evidence": approved_entries,
    }
    payload["registry_sha256"] = compute_registry_sha256(payload)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


@pytest.mark.unit
def test_committed_registry_loads_and_vetoes_all_when_zero_approved() -> None:
    """The real committed walk-forward registry verifies cleanly and vetoes all."""
    reg = load_evidence_registry(DEFAULT_EVIDENCE_REGISTRY_PATH, verify_hash=True)
    assert reg.schema_version == "1.0.0"
    assert reg.approved_pairs == ()
    assert reg.total_pairs_evaluated == 85
    assert reg.n_trials_cumulative == 42765

    agent = QuantitativeValidationAgent.from_registry_file(
        DEFAULT_EVIDENCE_REGISTRY_PATH, strict=True
    )
    assert agent.registry_sha256 == reg.registry_sha256
    assert agent.approved_pairs == ()

    now = datetime(2026, 12, 31, 9, 5, tzinfo=UTC)
    res = agent.assess(_make_opp(), now)
    assert res.verdict is AgentVerdict.REJECT
    assert res.mandatory_veto is True
    assert "QUANT_NO_OOS_EVIDENCE" in res.reasons


@pytest.mark.unit
def test_registry_approves_only_passed_pair_and_vetoes_others(tmp_path: Path) -> None:
    """Only an explicitly approved, criteria-passing pair is approved."""
    entry = {
        "strategy_id": "SCALP_EMA_PULLBACK_M15",
        "symbol": "EURUSD",
        "timeframe": "M15",
        "oos_trades": 120,
        "oos_win_rate": 0.42,
        "oos_profit_factor": 1.38,
        "deflated_sharpe_ratio": 0.97,
        "dsr_study": 0.99,
        "pbo": 0.22,
        "net_expectancy_r": 0.18,
        "net_expectancy_usd": 0.10,
        "min_lot_feasibility_pct": 78.0,
    }
    reg_file = _write_signed_registry(tmp_path / "reg.json", [entry])
    agent = QuantitativeValidationAgent.from_registry_file(reg_file, strict=True)
    assert agent.approved_pairs == (("SCALP_EMA_PULLBACK_M15", "EURUSD"),)

    now = datetime(2026, 12, 31, 9, 5, tzinfo=UTC)
    ok = agent.assess(_make_opp(symbol="EURUSD"), now)
    assert ok.verdict is AgentVerdict.APPROVE
    assert ok.mandatory_veto is False
    assert "QUANT_OOS_EDGE_VERIFIED" in ok.reasons

    wrong_sym = agent.assess(_make_opp(symbol="GBPUSD"), now)
    assert wrong_sym.verdict is AgentVerdict.REJECT
    assert wrong_sym.mandatory_veto is True
    assert "QUANT_NO_OOS_EVIDENCE" in wrong_sym.reasons

    wrong_strat = agent.assess(
        _make_opp(strategy_id="SCALP_MOMENTUM_SCALP_M15", symbol="EURUSD"), now
    )
    assert wrong_strat.verdict is AgentVerdict.REJECT
    assert wrong_strat.mandatory_veto is True
    assert "QUANT_NO_OOS_EVIDENCE" in wrong_strat.reasons


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_override",
    [
        {"deflated_sharpe_ratio": 0.94},
        {"pbo": 0.55},
        {"min_lot_feasibility_pct": 45.0},
        {"oos_trades": 25},
        {"net_expectancy_usd": -0.01},
        {"oos_profit_factor": 0.99},
    ],
)
def test_registry_defensively_filters_entries_failing_prereg_criteria(
    tmp_path: Path,
    bad_override: dict[str, Any],
) -> None:
    """Entries failing any pre-registered criterion are never admitted."""
    entry: dict[str, Any] = {
        "strategy_id": "SCALP_EMA_PULLBACK_M15",
        "symbol": "EURUSD",
        "oos_trades": 120,
        "oos_win_rate": 0.42,
        "oos_profit_factor": 1.38,
        "deflated_sharpe_ratio": 0.97,
        "pbo": 0.22,
        "net_expectancy_r": 0.18,
        "net_expectancy_usd": 0.10,
        "min_lot_feasibility_pct": 78.0,
    }
    entry.update(bad_override)
    reg_file = _write_signed_registry(tmp_path / "bad.json", [entry])
    reg = load_evidence_registry(reg_file, verify_hash=True)
    assert reg.approved_pairs == ()
    assert reg.is_approved("SCALP_EMA_PULLBACK_M15", "EURUSD") is False


@pytest.mark.failure
def test_tampered_or_missing_registry_fails_closed(tmp_path: Path) -> None:
    """Missing, tampered, or unsupported-schema registries fail closed."""
    now = datetime(2026, 12, 31, 9, 5, tzinfo=UTC)

    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(EvidenceRegistryError):
        load_evidence_registry(missing)
    agent_missing = QuantitativeValidationAgent.from_registry_file(
        missing, strict=False
    )
    res_missing = agent_missing.assess(_make_opp(), now)
    assert res_missing.verdict is AgentVerdict.REJECT
    assert res_missing.mandatory_veto is True
    assert "QUANT_EVIDENCE_REGISTRY_MISSING" in res_missing.reasons

    # Tamper after signing
    reg_file = _write_signed_registry(tmp_path / "tampered.json", [])
    raw = json.loads(reg_file.read_text(encoding="utf-8"))
    raw["approved_pairs_count"] = 99
    reg_file.write_text(json.dumps(raw), encoding="utf-8")

    with pytest.raises(EvidenceRegistryError, match="SHA-256"):
        load_evidence_registry(reg_file, verify_hash=True)
    agent_tampered = QuantitativeValidationAgent.from_registry_file(
        reg_file, strict=False
    )
    res_tampered = agent_tampered.assess(_make_opp(), now)
    assert res_tampered.verdict is AgentVerdict.REJECT
    assert res_tampered.mandatory_veto is True
    assert "QUANT_EVIDENCE_REGISTRY_INVALID" in res_tampered.reasons

    # Unsupported schema version
    bad_ver = _write_signed_registry(
        tmp_path / "bad_ver.json", [], schema_version="9.9.9"
    )
    with pytest.raises(EvidenceRegistryError, match="schema_version"):
        load_evidence_registry(bad_ver, verify_hash=True)
