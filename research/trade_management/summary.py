"""Aggregate study summary with variant-vs-baseline and multiple-testing gates."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from research.trade_management.config import MIN_GATE_TRADES
from research.trade_management.hashes import atomic_write_json, sha256_json
from research.trade_management.metrics import (
    DSR_PASS_BAR,
    FAMILYWISE_ALPHA,
    benjamini_hochberg,
    deflated_sharpe_ratio,
    evaluate_gate,
    mean_pvalue,
)
from research.trade_management.spec import RUN_COUNT, STUDY_ID, VARIANTS

SUMMARY_JSON = "study_summary.json"
SUMMARY_MD = "STUDY_SUMMARY.md"


def build_study_summary(
    *,
    manifest: dict[str, Any],
    results: dict[str, dict[str, Any]],
    mode: str,
    cost_profile: dict[str, Any] | None,
) -> dict[str, Any]:
    """Build the aggregate summary payload from completed run results."""
    by_strategy: dict[str, dict[str, dict[str, Any]]] = {}
    for result in results.values():
        strategy_id = str(result["strategy_id"])
        variant_id = str(result["variant_id"])
        by_strategy.setdefault(strategy_id, {})[variant_id] = result

    n_tests = max(1, len(VARIANTS) - 1)
    strategy_blocks: list[dict[str, Any]] = []
    gate_counts = {"PASS": 0, "FAIL": 0, "INSUFFICIENT_TRADES": 0, "BASELINE": 0}

    for strategy in manifest["strategies"]:
        strategy_id = str(strategy["strategy_id"])
        cells = by_strategy.get(strategy_id, {})
        baseline = cells.get("baseline_off")
        baseline_oos = None
        if baseline is not None:
            baseline_oos = baseline.get("walk_forward", {}).get("out_of_sample")
        p_items: list[tuple[str, float]] = []
        variant_rows: list[dict[str, Any]] = []
        for variant in VARIANTS:
            variant_id = str(variant["variant_id"])
            if variant_id not in cells:
                continue
            result = cells[variant_id]
            oos = result.get("walk_forward", {}).get("out_of_sample") or {}
            trades = [
                trade
                for trade in result.get("trades") or []
                if _is_oos_trade(trade, result)
            ]
            p_value = mean_pvalue([float(trade["net_r"]) for trade in trades])
            if variant_id != "baseline_off":
                p_items.append((variant_id, p_value))
            variant_rows.append(
                {
                    "variant_id": variant_id,
                    "result": result,
                    "oos": oos,
                    "p_value": p_value,
                }
            )
        bh = benjamini_hochberg(p_items, alpha=FAMILYWISE_ALPHA)
        evaluated: list[dict[str, Any]] = []
        for row in variant_rows:
            result = row["result"]
            variant_id = str(row["variant_id"])
            oos = row["oos"]
            dsr = deflated_sharpe_ratio(
                float(oos.get("sharpe_ratio") or 0.0),
                n_trials=len(VARIANTS),
                n_obs=max(int(oos.get("trade_count") or 0), 0),
            )
            gate = evaluate_gate(
                variant_id=variant_id,
                oos_metrics=(
                    oos
                    if oos
                    else {
                        "trade_count": 0,
                        "net_r_total": 0.0,
                        "sharpe_ratio": 0.0,
                    }
                ),
                baseline_oos=baseline_oos,
                dsr=dsr,
                p_value=float(row["p_value"]),
                n_tests=n_tests,
                bh_discovery=bool(bh.get(variant_id, False)),
            )
            gate_counts[gate] = gate_counts.get(gate, 0) + 1
            delta = _delta_vs_baseline(result, baseline)
            evaluated.append(
                {
                    "run_id": result["run_id"],
                    "variant_id": variant_id,
                    "gate": gate,
                    "p_value": row["p_value"],
                    "bh_discovery": bool(bh.get(variant_id, False)),
                    "dsr": dsr,
                    "metrics": result.get("metrics"),
                    "oos_metrics": oos,
                    "delta_vs_baseline": delta,
                    "trade_count": result.get("trade_count"),
                    "trimmed_bars": result.get("trimmed_bars"),
                    "effective_start_ts": result.get("effective_start_ts"),
                }
            )
        strategy_blocks.append(
            {
                "strategy_id": strategy_id,
                "symbol": strategy["symbol"],
                "timeframe": strategy["timeframe"],
                "variants": evaluated,
            }
        )

    payload: dict[str, Any] = {
        "study_id": STUDY_ID,
        "mode": mode,
        "run_count": RUN_COUNT,
        "completed_runs": len(results),
        "status": f"{len(results)}/{RUN_COUNT}",
        "performance_claim": None,
        "min_gate_trades": MIN_GATE_TRADES,
        "dsr_pass_bar": DSR_PASS_BAR,
        "familywise_alpha": FAMILYWISE_ALPHA,
        "multiple_testing": {
            "n_tests_per_strategy": n_tests,
            "methods": ["deflated_sharpe_ratio", "bonferroni", "benjamini_hochberg"],
            "note": (
                "PASS requires OOS trade_count >= min_gate_trades, OOS net R and "
                "Sharpe strictly above baseline, DSR >= 0.95 with n_trials=18, "
                "and Bonferroni or BH discovery. Standards are not lowered."
            ),
        },
        "cost_profile": cost_profile,
        "gate_counts": gate_counts,
        "strategies": strategy_blocks,
    }
    payload["summary_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "summary_sha256"}
    )
    return payload


def write_study_summary(output_dir: Path, summary: dict[str, Any]) -> None:
    """Write `study_summary.json` and `STUDY_SUMMARY.md`."""
    atomic_write_json(output_dir / SUMMARY_JSON, summary)
    (output_dir / SUMMARY_MD).write_text(
        render_summary_markdown(summary), encoding="utf-8"
    )


def render_summary_markdown(summary: dict[str, Any]) -> str:
    """Render a human-readable study summary."""
    lines = [
        "# APEX-TM-162 study summary",
        "",
        "This report records harness metrics only. `performance_claim` remains null.",
        "A PASS mark is an empirical-gate label, not authorization to enable",
        "`trade_management_enabled`.",
        "",
        f"- Mode: `{summary['mode']}`",
        f"- Status: `{summary['status']}`",
        f"- Minimum OOS trades for a gate decision: `{summary['min_gate_trades']}`",
        f"- DSR pass bar: `{summary['dsr_pass_bar']}`",
        f"- Gate counts: `{summary['gate_counts']}`",
        "",
        "## Multiple-testing controls",
        "",
        str(summary["multiple_testing"]["note"]),
        "",
    ]
    cost = summary.get("cost_profile") or {}
    if cost:
        lines.extend(
            [
                "## Cost profile",
                "",
                f"- Name: `{cost.get('name')}`",
                f"- Slippage ticks: `{cost.get('slippage_ticks')}`",
                "- Commission USD / lot round trip: "
                f"`{cost.get('commission_per_lot_round_trip_usd')}`",
                f"- Source: `{cost.get('source')}`",
                "",
            ]
        )
    for strategy in summary["strategies"]:
        header = (
            f"## {strategy['strategy_id']} "
            f"({strategy['symbol']} {strategy['timeframe']})"
        )
        lines.append(header)
        lines.append("")
        lines.append(
            "| Variant | Gate | Trades | OOS trades | Net R | "
            "OOS Sharpe | Δ net R vs baseline |"
        )
        lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
        for row in strategy["variants"]:
            metrics = row.get("metrics") or {}
            oos = row.get("oos_metrics") or {}
            delta = row.get("delta_vs_baseline") or {}
            lines.append(
                "| {variant} | {gate} | {trades} | {oos_trades} | "
                "{net_r} | {sharpe} | {delta} |".format(
                    variant=row["variant_id"],
                    gate=row["gate"],
                    trades=metrics.get("trade_count", 0),
                    oos_trades=oos.get("trade_count", 0),
                    net_r=metrics.get("net_r_total", 0.0),
                    sharpe=oos.get("sharpe_ratio", 0.0),
                    delta=delta.get("net_r_total", 0.0),
                )
            )
        lines.append("")
    return "\n".join(lines) + "\n"


def _delta_vs_baseline(
    result: dict[str, Any], baseline: dict[str, Any] | None
) -> dict[str, float]:
    metrics = result.get("metrics") or {}
    if baseline is None:
        return {
            "net_r_total": 0.0,
            "sharpe_ratio": 0.0,
            "net_return_pct": 0.0,
        }
    base = baseline.get("metrics") or {}
    return {
        "net_r_total": round(
            float(metrics.get("net_r_total") or 0.0)
            - float(base.get("net_r_total") or 0.0),
            10,
        ),
        "sharpe_ratio": round(
            float(metrics.get("sharpe_ratio") or 0.0)
            - float(base.get("sharpe_ratio") or 0.0),
            10,
        ),
        "net_return_pct": round(
            float(metrics.get("net_return_pct") or 0.0)
            - float(base.get("net_return_pct") or 0.0),
            10,
        ),
    }


def _is_oos_trade(trade: dict[str, Any], result: dict[str, Any]) -> bool:
    split = str((result.get("walk_forward") or {}).get("split_ts") or "")
    if not split:
        return False
    return str(trade.get("entry_ts") or "") >= split
