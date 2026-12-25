"""Load recorded 162-run checkpoints, manifests, and optional dual-run files."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from visual_analytics.constants import (
    BASELINE_VARIANT_ID,
    DEFAULT_COST_ASSUMPTION,
    SYNTHETIC_LABEL,
    TM162_VARIANT_COUNT,
)
from visual_analytics.hashes import sha256_file, sha256_json
from visual_analytics.metrics import (
    deflated_sharpe_ratio,
    evaluate_gate_label,
    metric_or_recorded,
    trade_date_bounds,
)
from visual_analytics.types import RunRecord, StrategyIdentity, StudyBundle, TradeRecord


class IngestError(ValueError):
    """Raised when a required source artefact is missing or corrupt."""


def load_json(path: Path) -> object:
    """Load a JSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_manifest_path(tm_dir: Path | None, manifest_path: Path | None) -> Path:
    """Resolve the 162-run manifest path from CLI inputs."""
    if manifest_path is not None:
        return manifest_path
    if tm_dir is not None:
        candidate = tm_dir / "preregistered_manifest.json"
        if candidate.is_file():
            return candidate
        nested = tm_dir / "manifest.json"
        if nested.is_file():
            return nested
    default = Path("research/trade_management/preregistered_manifest.json")
    if default.is_file():
        return default
    raise IngestError(
        "162-run manifest not found; pass --manifest or place "
        "preregistered_manifest.json in --tm-dir"
    )


def ingest_study(
    *,
    tm_dir: Path | None,
    manifest_path: Path | None,
    dual_run_dir: Path | None = None,
    portfolio_path: Path | None = None,
) -> StudyBundle:
    """Ingest recorded artefacts. Missing checkpoints become annotated gaps."""
    resolved_manifest = resolve_manifest_path(tm_dir, manifest_path)
    if not resolved_manifest.is_file():
        raise IngestError(f"manifest not found: {resolved_manifest}")
    manifest = load_json(resolved_manifest)
    if not isinstance(manifest, dict):
        raise IngestError("manifest must be a JSON object")
    manifest_sha = sha256_file(resolved_manifest)

    strategies = _strategies_from_manifest(manifest)
    variant_ids = _variants_from_manifest(manifest)
    runs_spec = manifest.get("runs")
    if not isinstance(runs_spec, list) or not runs_spec:
        raise IngestError("manifest is missing a non-empty runs list")

    summary = _load_optional_summary(tm_dir)
    recorded_gates = _gates_from_summary(summary)
    runs: dict[str, RunRecord] = {}
    missing_ids: list[str] = []
    notes: list[str] = []
    labels: set[str] = set()
    cost_assumption = DEFAULT_COST_ASSUMPTION
    all_starts: list[str] = []
    all_ends: list[str] = []

    for raw_run in runs_spec:
        if not isinstance(raw_run, dict):
            continue
        run_id = str(raw_run.get("run_id") or "")
        if not run_id:
            continue
        record = _load_run(
            run_id=run_id,
            spec=raw_run,
            tm_dir=tm_dir,
            recorded=recorded_gates.get(run_id),
        )
        runs[run_id] = record
        if record.missing:
            missing_ids.append(run_id)
        if record.label:
            labels.add(record.label)
        if record.cost_profile:
            cost_assumption = _cost_assumption_from_profile(record.cost_profile)
        if record.date_start:
            all_starts.append(record.date_start)
        if record.date_end:
            all_ends.append(record.date_end)

    _attach_deltas_and_gates(runs, variant_ids)

    source_label = _source_label(labels, tm_dir, missing_ids, len(runs_spec))
    if missing_ids:
        notes.append(
            f"{len(missing_ids)} of {len(runs_spec)} manifest runs have no "
            "readable checkpoint; charts annotate those cells as missing data."
        )
    if tm_dir is None:
        notes.append("No --tm-dir supplied; every run is treated as missing data.")

    dual_run = _load_dual_run(dual_run_dir)
    if dual_run_dir is not None and dual_run is None:
        notes.append(f"dual-run directory {dual_run_dir} contained no readable JSON.")
    portfolio_input = _load_portfolio(portfolio_path)
    if portfolio_path is not None and portfolio_input is None:
        notes.append(f"portfolio file {portfolio_path} could not be read.")

    return StudyBundle(
        manifest=manifest,
        manifest_path=resolved_manifest,
        manifest_sha256=manifest_sha,
        tm_dir=tm_dir,
        runs=runs,
        strategies=strategies,
        variant_ids=variant_ids,
        cost_assumption=cost_assumption,
        date_start=min(all_starts) if all_starts else "",
        date_end=max(all_ends) if all_ends else "",
        source_label=source_label,
        missing_run_ids=tuple(missing_ids),
        study_summary=summary,
        dual_run=dual_run,
        portfolio_input=portfolio_input,
        notes=tuple(notes),
    )


def baseline_runs(bundle: StudyBundle) -> list[RunRecord]:
    """Return baseline cells for every strategy, including missing placeholders."""
    selected: list[RunRecord] = []
    for strategy in bundle.strategies:
        match = next(
            (
                run
                for run in bundle.runs.values()
                if run.strategy_id == strategy.strategy_id
                and run.variant_id == BASELINE_VARIANT_ID
            ),
            None,
        )
        if match is None:
            selected.append(
                RunRecord(
                    run_id=f"missing-{strategy.strategy_id}-{BASELINE_VARIANT_ID}",
                    strategy_id=strategy.strategy_id,
                    variant_id=BASELINE_VARIANT_ID,
                    symbol=strategy.symbol,
                    timeframe=strategy.timeframe,
                    missing=True,
                    missing_reason="baseline checkpoint absent",
                    gate="BASELINE",
                )
            )
        else:
            selected.append(match)
    return selected


def all_strategy_ids(bundle: StudyBundle) -> tuple[str, ...]:
    """Return every strategy id from the manifest, including losing strategies."""
    return tuple(strategy.strategy_id for strategy in bundle.strategies)


def _strategies_from_manifest(manifest: dict[str, Any]) -> tuple[StrategyIdentity, ...]:
    raw = manifest.get("strategies")
    identities: list[StrategyIdentity] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            strategy_id = str(item.get("strategy_id") or "")
            if not strategy_id:
                continue
            identities.append(
                StrategyIdentity(
                    strategy_id=strategy_id,
                    symbol=str(item.get("symbol") or ""),
                    timeframe=str(item.get("timeframe") or ""),
                    profile_id=str(item.get("profile_id") or ""),
                )
            )
    if identities:
        return tuple(identities)
    seen: dict[str, StrategyIdentity] = {}
    for run in manifest.get("runs") or []:
        if not isinstance(run, dict):
            continue
        strategy_id = str(run.get("strategy_id") or "")
        if strategy_id and strategy_id not in seen:
            seen[strategy_id] = StrategyIdentity(
                strategy_id=strategy_id,
                symbol=str(run.get("symbol") or ""),
                timeframe=str(run.get("timeframe") or ""),
            )
    return tuple(seen.values())


def _variants_from_manifest(manifest: dict[str, Any]) -> tuple[str, ...]:
    raw = manifest.get("variants")
    ids: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("variant_id"):
                ids.append(str(item["variant_id"]))
            elif isinstance(item, str):
                ids.append(item)
    if ids:
        return tuple(ids)
    seen: list[str] = []
    for run in manifest.get("runs") or []:
        if isinstance(run, dict):
            variant_id = str(run.get("variant_id") or "")
            if variant_id and variant_id not in seen:
                seen.append(variant_id)
    if seen:
        return tuple(seen)
    return tuple(f"variant_{index}" for index in range(TM162_VARIANT_COUNT))


def _load_run(
    *,
    run_id: str,
    spec: dict[str, Any],
    tm_dir: Path | None,
    recorded: dict[str, Any] | None,
) -> RunRecord:
    strategy_id = str(spec.get("strategy_id") or "")
    variant_id = str(spec.get("variant_id") or "")
    symbol = str(spec.get("symbol") or "")
    timeframe = str(spec.get("timeframe") or "")
    placeholder = RunRecord(
        run_id=run_id,
        strategy_id=strategy_id,
        variant_id=variant_id,
        symbol=symbol,
        timeframe=timeframe,
        missing=True,
        missing_reason="checkpoint not found",
        gate="BASELINE" if variant_id == BASELINE_VARIANT_ID else "INSUFFICIENT_TRADES",
    )
    if tm_dir is None:
        placeholder.missing_reason = "no trade-management output directory supplied"
        return placeholder
    path = _checkpoint_path(tm_dir, run_id)
    if path is None:
        return placeholder
    try:
        payload = load_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        placeholder.missing_reason = f"checkpoint unreadable: {exc}"
        placeholder.source_path = str(path)
        return placeholder
    result = _extract_result(payload, path)
    if result is None:
        placeholder.missing_reason = "checkpoint missing result object"
        placeholder.source_path = str(path)
        return placeholder
    trades = _parse_trades(result.get("trades"))
    metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
    walk = (
        result.get("walk_forward")
        if isinstance(result.get("walk_forward"), dict)
        else {}
    )
    oos = walk.get("out_of_sample") if isinstance(walk, dict) else {}
    if not isinstance(oos, dict):
        oos = {}
    cost_profile = (
        result.get("cost_profile")
        if isinstance(result.get("cost_profile"), dict)
        else {}
    )
    date_start, date_end = trade_date_bounds(trades)
    if not date_start:
        date_start = str(result.get("effective_start_ts") or "")
        date_end = str(result.get("effective_end_ts") or "")
    recorded_gate = None
    recorded_dsr = None
    if recorded is not None:
        recorded_gate = str(recorded.get("gate") or "") or None
        dsr_block = recorded.get("dsr")
        if isinstance(dsr_block, dict) and dsr_block.get("dsr") is not None:
            recorded_dsr = float(dsr_block["dsr"])
        elif recorded.get("dsr") is not None and not isinstance(dsr_block, dict):
            recorded_dsr = float(recorded["dsr"])
    oos_sharpe = metric_or_recorded(oos, trades, "sharpe_ratio")
    oos_count = int(oos.get("trade_count") or 0) if oos else 0
    dsr_value = recorded_dsr
    if dsr_value is None and oos_sharpe is not None:
        dsr_value = deflated_sharpe_ratio(
            oos_sharpe,
            n_trials=TM162_VARIANT_COUNT,
            n_obs=max(oos_count, 0),
        )
    gate = evaluate_gate_label(
        variant_id=variant_id,
        oos_trade_count=oos_count,
        oos_net_r=metric_or_recorded(oos, trades, "net_r_total"),
        oos_sharpe=oos_sharpe,
        baseline_oos_net_r=None,
        baseline_oos_sharpe=None,
        dsr=dsr_value,
        recorded_gate=recorded_gate,
    )
    return RunRecord(
        run_id=run_id,
        strategy_id=str(result.get("strategy_id") or strategy_id),
        variant_id=str(result.get("variant_id") or variant_id),
        symbol=str(result.get("symbol") or symbol),
        timeframe=str(result.get("timeframe") or timeframe),
        missing=False,
        trades=trades,
        metrics=dict(metrics) if isinstance(metrics, dict) else {},
        oos_metrics=dict(oos),
        walk_forward=dict(walk) if isinstance(walk, dict) else {},
        cost_profile=dict(cost_profile) if isinstance(cost_profile, dict) else {},
        gate=gate,
        dsr=dsr_value,
        date_start=date_start,
        date_end=date_end,
        label=str(result.get("label") or ""),
        source_path=str(path),
    )


def _checkpoint_path(tm_dir: Path, run_id: str) -> Path | None:
    candidates = (
        tm_dir / "checkpoints" / f"{run_id}.json",
        tm_dir / f"{run_id}.json",
        tm_dir / "runs" / f"{run_id}.json",
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def _extract_result(payload: object, path: Path) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    if "result" in payload and isinstance(payload["result"], dict):
        result = payload["result"]
        _verify_checkpoint_hashes(payload, result, path)
        return result
    if "run_id" in payload and "trades" in payload:
        return payload
    return None


def _verify_checkpoint_hashes(
    payload: dict[str, Any], result: dict[str, Any], path: Path
) -> None:
    recorded_ckpt = payload.get("checkpoint_sha256")
    if recorded_ckpt:
        recomputed = sha256_json(
            {key: value for key, value in payload.items() if key != "checkpoint_sha256"}
        )
        if recorded_ckpt != recomputed:
            raise IngestError(f"checkpoint hash mismatch: {path}")
    recorded_output = result.get("output_sha256")
    if recorded_output:
        actual = sha256_json(
            {key: value for key, value in result.items() if key != "output_sha256"}
        )
        if recorded_output != actual:
            raise IngestError(f"output hash mismatch: {path}")


def _parse_trades(raw: object) -> tuple[TradeRecord, ...]:
    if not isinstance(raw, list):
        return ()
    trades: list[TradeRecord] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            gross_r = float(item.get("gross_r") or 0.0)
            net_r = float(item.get("net_r") or 0.0)
            cost_r = float(
                item["cost_r"] if item.get("cost_r") is not None else gross_r - net_r
            )
            holding = float(item.get("holding_bars") or 0.0)
        except (TypeError, ValueError):
            continue
        trades.append(
            TradeRecord(
                entry_ts=str(item.get("entry_ts") or ""),
                exit_ts=str(item.get("exit_ts") or ""),
                gross_r=gross_r,
                net_r=net_r,
                cost_r=cost_r,
                holding_bars=holding,
                side=str(item.get("side") or ""),
                exit_reason=str(item.get("exit_reason") or ""),
            )
        )
    trades.sort(key=lambda trade: (trade.exit_ts, trade.entry_ts))
    return tuple(trades)


def _load_optional_summary(tm_dir: Path | None) -> dict[str, Any] | None:
    if tm_dir is None:
        return None
    path = tm_dir / "study_summary.json"
    if not path.is_file():
        return None
    payload = load_json(path)
    return payload if isinstance(payload, dict) else None


def _gates_from_summary(summary: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    if summary is None:
        return mapping
    strategies = summary.get("strategies")
    if not isinstance(strategies, list):
        return mapping
    for strategy in strategies:
        if not isinstance(strategy, dict):
            continue
        variants = strategy.get("variants")
        if not isinstance(variants, list):
            continue
        for row in variants:
            if isinstance(row, dict) and row.get("run_id"):
                mapping[str(row["run_id"])] = row
    return mapping


def _attach_deltas_and_gates(
    runs: dict[str, RunRecord], variant_ids: tuple[str, ...]
) -> None:
    by_strategy: dict[str, dict[str, RunRecord]] = {}
    for run in runs.values():
        by_strategy.setdefault(run.strategy_id, {})[run.variant_id] = run
    for cells in by_strategy.values():
        baseline = cells.get(BASELINE_VARIANT_ID)
        baseline_oos_net = None
        baseline_oos_sharpe = None
        baseline_dd = None
        if baseline is not None and not baseline.missing:
            baseline_oos_net = metric_or_recorded(
                baseline.oos_metrics, baseline.trades, "net_r_total"
            )
            baseline_oos_sharpe = metric_or_recorded(
                baseline.oos_metrics, baseline.trades, "sharpe_ratio"
            )
            baseline_dd = metric_or_recorded(
                baseline.metrics, baseline.trades, "max_drawdown_pct"
            )
        for variant_id in variant_ids:
            run = cells.get(variant_id)
            if run is None or run.missing:
                continue
            oos_net = metric_or_recorded(run.oos_metrics, run.trades, "net_r_total")
            oos_sharpe = metric_or_recorded(run.oos_metrics, run.trades, "sharpe_ratio")
            oos_count = int(run.oos_metrics.get("trade_count") or 0)
            run.gate = evaluate_gate_label(
                variant_id=run.variant_id,
                oos_trade_count=oos_count,
                oos_net_r=oos_net,
                oos_sharpe=oos_sharpe,
                baseline_oos_net_r=baseline_oos_net,
                baseline_oos_sharpe=baseline_oos_sharpe,
                dsr=run.dsr,
                recorded_gate=run.gate
                if run.gate in {"PASS", "FAIL", "BASELINE", "INSUFFICIENT_TRADES"}
                and run.gate != "INSUFFICIENT_TRADES"
                else None,
            )
            if run.variant_id == BASELINE_VARIANT_ID:
                run.gate = "BASELINE"
                run.oos_net_r_delta = 0.0
                run.max_dd_delta = 0.0
                continue
            if oos_net is not None and baseline_oos_net is not None:
                run.oos_net_r_delta = round(oos_net - baseline_oos_net, 10)
            run_dd = metric_or_recorded(run.metrics, run.trades, "max_drawdown_pct")
            if run_dd is not None and baseline_dd is not None:
                run.max_dd_delta = round(run_dd - baseline_dd, 10)


def _cost_assumption_from_profile(profile: dict[str, Any]) -> str:
    name = str(profile.get("name") or "recorded")
    source = str(profile.get("source") or "checkpoint cost_profile")
    slippage = profile.get("slippage_ticks")
    commission = profile.get("commission_per_lot_round_trip_usd")
    return (
        f"Execution-cost assumption: profile `{name}` from {source}; "
        f"slippage_ticks={slippage}; commission_per_lot_round_trip_usd={commission}. "
        "Gross R excludes costs; net R includes costs."
    )


def _source_label(
    labels: set[str],
    tm_dir: Path | None,
    missing_ids: list[str],
    run_count: int,
) -> str:
    if SYNTHETIC_LABEL in labels or "synthetic_harness_smoke" in labels:
        if SYNTHETIC_LABEL in labels:
            return SYNTHETIC_LABEL
        return "synthetic_harness_smoke"
    if tm_dir is None or len(missing_ids) == run_count:
        return "missing_recorded_outputs"
    if missing_ids:
        return "partial_recorded_outputs"
    return "recorded_experiment_outputs"


def _load_dual_run(dual_run_dir: Path | None) -> dict[str, Any] | None:
    if dual_run_dir is None or not dual_run_dir.is_dir():
        return None
    payload: dict[str, Any] = {"directory": str(dual_run_dir)}
    for name in (
        "dual_run_parity.json",
        "dual_run_manifest.json",
        "dual_run_checksums.json",
    ):
        path = dual_run_dir / name
        if path.is_file():
            loaded = load_json(path)
            payload[name] = loaded
            payload[f"{name}_sha256"] = sha256_file(path)
    csv_rows = _load_csv_dir(dual_run_dir)
    if csv_rows:
        payload["csv"] = csv_rows
    return payload if len(payload) > 1 else None


def _load_portfolio(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    if path.suffix.lower() == ".csv":
        return {
            "source": str(path),
            "rows": _read_csv(path),
            "sha256": sha256_file(path),
        }
    loaded = load_json(path)
    if isinstance(loaded, dict):
        loaded = dict(loaded)
        loaded["_source"] = str(path)
        loaded["_sha256"] = sha256_file(path)
        return loaded
    if isinstance(loaded, list):
        return {"source": str(path), "rows": loaded, "sha256": sha256_file(path)}
    return None


def _load_csv_dir(directory: Path) -> dict[str, list[dict[str, str]]]:
    tables: dict[str, list[dict[str, str]]] = {}
    for path in sorted(directory.glob("*.csv")):
        tables[path.name] = _read_csv(path)
    return tables


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [{str(key): str(value) for key, value in row.items()} for row in reader]
