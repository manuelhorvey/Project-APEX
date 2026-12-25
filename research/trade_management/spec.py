"""Frozen 162-run trade-management study specification.

Provenance
----------
Git history, ADR-0007, ``docs/engineering/trade-management.md``, and
``research/`` contain the programme count **162** and the empirical evidence
gate, but they do **not** contain the original cartesian product. PR #20 cites
``design.md``, which was never committed. HANDOVER.md records B-162 as
``0/162`` with no 162-run tree.

This module is therefore the first committed pre-registration. It does not
invent trading hypotheses or numeric pass/fail thresholds. It enumerates:

* the nine pre-registered live-shadow strategy configs,
* one baseline (trade management OFF) plus the fifteen documented rule types
  at documented defaults, plus two documented parameter distinctions already
  written in the engineering reference,
* the documented Phase 3 evaluation gate (walk-forward, realistic costs,
  multiple-testing controls).

``9 x 18 = 162``.
"""

from __future__ import annotations

from typing import Final

STUDY_ID: Final[str] = "APEX-TM-162"
STUDY_VERSION: Final[str] = "1.1.0"
RUN_COUNT: Final[int] = 162
SCHEMA_VERSION: Final[int] = 1

# Documented empirical evidence gate. Quoted; not a new hypothesis.
STUDY_QUESTION: Final[str] = (
    "Implementing a rule does not imply it improves net risk-adjusted return. "
    "Every mechanism must pass Phase 3 quantitative evaluation (walk-forward, "
    "realistic costs, multiple-testing controls) before enabling on any shadow "
    "or paper strategy."
)

EVALUATION_CRITERIA: Final[tuple[str, ...]] = (
    "walk-forward",
    "realistic costs",
    "multiple-testing controls",
    "no unverified performance claim",
    "progress tracked as n/162",
    "trade_management_enabled remains default False",
    "ExecutionInterlock remains hard-locked",
)

PROVENANCE: Final[dict[str, str]] = {
    "original_matrix": "absent_from_git",
    "missing_cited_files": "design.md (PR #20); audit.md (ADR-0007)",
    "count_source": (
        "HANDOVER.md B-162; docs/governance/task-registry.json PHASE-07 / "
        "APEX-TM-162; CHANGELOG.md PR #20 note"
    ),
    "strategy_source": (
        "src/apex/strategies/factory.py build_shadow_strategy_registry; "
        "research/live/src/apexlive/registry.py build_shadow_candidates_registry"
    ),
    "rule_source": (
        "docs/engineering/trade-management.md §2.1 PolicyConfig.rules types "
        "and §3 formulas; src/apex/trade_management/policy.py defaults"
    ),
    "evaluation_source": (
        "docs/engineering/trade-management.md section 5 Empirical Evidence Gate"
    ),
    "data_convention": (
        "CLI --data-dir / {CANONICAL}/{CANONICAL}_{TF}.parquet "
        "(Exness export layout under parquet/)"
    ),
    "reconstruction_note": (
        "First committed 162-run pre-registration assembled only from "
        "documented artefacts because the original matrix was never in Git. "
        "No new hypotheses or numeric acceptance thresholds were added. "
        "Harness 1.1.0 evaluates the same 162 run IDs with multi-trade "
        "walk-forward accounting; gate labels never lower the documented "
        "DSR 0.95 / multiple-testing bar."
    ),
}

# Nine pre-registered shadow configs. Portfolio replica and zero-authority
# challengers are excluded: they are not members of the nine-strategy shadow set.
STRATEGIES: Final[tuple[dict[str, str], ...]] = (
    {
        "strategy_id": "T09_BTC_D1_CENT",
        "symbol": "BTCUSD",
        "timeframe": "D1",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "T09_BTC_H4_CENT",
        "symbol": "BTCUSD",
        "timeframe": "H4",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "T09_BTC_H1_CENT",
        "symbol": "BTCUSD",
        "timeframe": "H1",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "P1_NZDJPY_SQZ_H4_STD",
        "symbol": "NZDJPY",
        "timeframe": "H4",
        "profile_id": "exness-standard",
        "aux_symbol": "USDJPY",
    },
    {
        "strategy_id": "P1_XAUUSD_T09_H4_CENT",
        "symbol": "XAUUSD",
        "timeframe": "H4",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "P2_BTCUSD_ROC_H4_CENT",
        "symbol": "BTCUSD",
        "timeframe": "H4",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "P3_BTCUSD_VOLEXP_H4_CENT",
        "symbol": "BTCUSD",
        "timeframe": "H4",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "P3_USDJPY_ORBLON_M15_CENT_DSTFIX_BRK20",
        "symbol": "USDJPY",
        "timeframe": "M15",
        "profile_id": "exness-standard-cent",
        "aux_symbol": "",
    },
    {
        "strategy_id": "P3_USDJPY_ORBASIA_M15_STD",
        "symbol": "USDJPY",
        "timeframe": "M15",
        "profile_id": "exness-standard",
        "aux_symbol": "",
    },
)

# Eighteen management variants: baseline OFF + 15 documented rule types at
# documented defaults + two documented parameter distinctions from §3.
VARIANTS: Final[tuple[dict[str, object], ...]] = (
    {
        "variant_id": "baseline_off",
        "kind": "baseline",
        "policy_id": "noop",
        "rules": (),
        "notes": "Trade management OFF; apexbt hook default None / NoOp policy.",
    },
    {
        "variant_id": "initial_stop",
        "kind": "isolated_rule",
        "policy_id": "tm-initial-stop",
        "rules": ({"type": "initial_stop"},),
        "notes": "Documented default InitialStopRule.",
    },
    {
        "variant_id": "breakeven",
        "kind": "isolated_rule",
        "policy_id": "tm-breakeven",
        "rules": (
            {
                "type": "breakeven",
                "activation_r": 1.0,
                "cost_buffered": True,
                "extra_buffer_price": 0.0,
            },
        ),
        "notes": "Documented cost-buffered break-even default.",
    },
    {
        "variant_id": "fixed_trail",
        "kind": "isolated_rule",
        "policy_id": "tm-fixed-trail",
        "rules": (
            {
                "type": "fixed_trail",
                "distance_price": 0.0,
                "distance_stop_mult": 1.0,
                "use_close_anchor": False,
            },
        ),
        "notes": (
            "Fixed-distance trail. Policy-builder distance_price=0.0 is a "
            "placeholder: the harness resolves a non-zero trail of "
            "distance_stop_mult=1.0 times the trade initial stop distance "
            "(floored at one tick) so the variant is not a no-op."
        ),
    },
    {
        "variant_id": "percent_trail",
        "kind": "isolated_rule",
        "policy_id": "tm-percent-trail",
        "rules": (
            {
                "type": "percent_trail",
                "trail_pct": 0.02,
                "use_close_anchor": False,
            },
        ),
        "notes": "Documented PercentTrailRule builder defaults.",
    },
    {
        "variant_id": "atr_trail",
        "kind": "isolated_rule",
        "policy_id": "tm-atr-trail",
        "rules": (
            {
                "type": "atr_trail",
                "atr_mult": 2.0,
                "use_close_anchor": False,
            },
        ),
        "notes": "Documented AtrTrailRule builder defaults.",
    },
    {
        "variant_id": "chandelier",
        "kind": "isolated_rule",
        "policy_id": "tm-chandelier",
        "rules": ({"type": "chandelier", "lookback": 22, "atr_mult": 3.0},),
        "notes": "Documented ChandelierTrailRule builder defaults.",
    },
    {
        "variant_id": "swing_trail",
        "kind": "isolated_rule",
        "policy_id": "tm-swing-trail",
        "rules": (
            {
                "type": "swing_trail",
                "pivot_left": 2,
                "pivot_right": 2,
                "buffer_atr_mult": 0.25,
                "require_structure_break": False,
            },
        ),
        "notes": "Documented SwingTrailRule builder defaults.",
    },
    {
        "variant_id": "psar",
        "kind": "isolated_rule",
        "policy_id": "tm-psar",
        "rules": ({"type": "psar", "step": 0.02, "max_step": 0.20},),
        "notes": "Documented ParabolicSarTrailRule builder defaults.",
    },
    {
        "variant_id": "profit_lock",
        "kind": "isolated_rule",
        "policy_id": "tm-profit-lock",
        "rules": ({"type": "profit_lock"},),
        "notes": "Documented ProfitLockTrailRule default steps.",
    },
    {
        "variant_id": "partial_close",
        "kind": "isolated_rule",
        "policy_id": "tm-partial-close",
        "rules": (
            {
                "type": "partial_close",
                "activation_r": 1.0,
                "close_fraction": 0.5,
                "max_partials": 1,
            },
        ),
        "notes": "Documented PartialCloseRule builder defaults.",
    },
    {
        "variant_id": "multi_tp",
        "kind": "isolated_rule",
        "policy_id": "tm-multi-tp",
        "rules": ({"type": "multi_tp"},),
        "notes": "Documented MultiTargetLadderRule default rungs.",
    },
    {
        "variant_id": "dynamic_target",
        "kind": "isolated_rule",
        "policy_id": "tm-dynamic-target",
        "rules": (
            {
                "type": "dynamic_target",
                "base_atr_mult": 3.0,
                "allow_widening": False,
            },
        ),
        "notes": "Documented DynamicTargetRule builder defaults.",
    },
    {
        "variant_id": "time_stop",
        "kind": "isolated_rule",
        "policy_id": "tm-time-stop",
        "rules": ({"type": "time_stop", "stale_min_r": 0.5},),
        "notes": "Documented TimeStopRule builder defaults.",
    },
    {
        "variant_id": "volatility_regime",
        "kind": "isolated_rule",
        "policy_id": "tm-volatility-regime",
        "rules": (
            {
                "type": "volatility_regime",
                "vol_shock_threshold": 2.5,
                "spread_spike_threshold": 3.0,
                "close_on_trigger": False,
                "tighten_atr_mult": 1.0,
            },
        ),
        "notes": "Documented VolatilityRegimeExitRule builder defaults.",
    },
    {
        "variant_id": "event_risk",
        "kind": "isolated_rule",
        "policy_id": "tm-event-risk",
        "rules": (
            {
                "type": "event_risk",
                "close_on_event": False,
                "tighten_atr_mult": 0.75,
            },
        ),
        "notes": "Documented EventRiskRule builder defaults.",
    },
    {
        "variant_id": "breakeven_nominal",
        "kind": "documented_parameter",
        "policy_id": "tm-breakeven-nominal",
        "rules": (
            {
                "type": "breakeven",
                "activation_r": 1.0,
                "cost_buffered": False,
                "extra_buffer_price": 0.0,
            },
        ),
        "notes": (
            "Documented nominal break-even distinction "
            "(cost_buffered=False) from engineering §3."
        ),
    },
    {
        "variant_id": "swing_trail_structure",
        "kind": "documented_parameter",
        "policy_id": "tm-swing-trail-structure",
        "rules": (
            {
                "type": "swing_trail",
                "pivot_left": 2,
                "pivot_right": 2,
                "buffer_atr_mult": 0.25,
                "require_structure_break": True,
            },
        ),
        "notes": (
            "Documented optional require_structure_break=True swing trail "
            "from engineering §3."
        ),
    },
)


def expected_run_id(strategy_id: str, variant_id: str) -> str:
    """Return the deterministic run identifier for one grid cell."""
    return f"TM162-{strategy_id}-{variant_id}"


def iter_grid() -> tuple[tuple[dict[str, str], dict[str, object]], ...]:
    """Return the frozen cartesian product in deterministic order."""
    cells: list[tuple[dict[str, str], dict[str, object]]] = []
    for strategy in STRATEGIES:
        for variant in VARIANTS:
            cells.append((strategy, variant))
    return tuple(cells)
