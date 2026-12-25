"""Typed records shared by ingest, metrics, charts, and the visual manifest."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class TradeRecord:
    """One closed trade reconstructed from a recorded checkpoint."""

    entry_ts: str
    exit_ts: str
    gross_r: float
    net_r: float
    cost_r: float
    holding_bars: float
    side: str = ""
    exit_reason: str = ""


@dataclass(frozen=True, slots=True)
class StrategyIdentity:
    """Strategy / instrument / timeframe identifier used on every chart."""

    strategy_id: str
    symbol: str
    timeframe: str
    profile_id: str = ""

    def label(self) -> str:
        """Return a compact identifier string."""
        parts = [self.strategy_id]
        if self.symbol:
            parts.append(self.symbol)
        if self.timeframe:
            parts.append(self.timeframe)
        return " / ".join(parts)


@dataclass(slots=True)
class RunRecord:
    """One 162-run cell, or a missing-data placeholder for that cell."""

    run_id: str
    strategy_id: str
    variant_id: str
    symbol: str
    timeframe: str
    missing: bool
    missing_reason: str = ""
    trades: tuple[TradeRecord, ...] = ()
    metrics: dict[str, Any] = field(default_factory=dict)
    oos_metrics: dict[str, Any] = field(default_factory=dict)
    walk_forward: dict[str, Any] = field(default_factory=dict)
    cost_profile: dict[str, Any] = field(default_factory=dict)
    gate: str = "INSUFFICIENT_TRADES"
    dsr: float | None = None
    oos_net_r_delta: float | None = None
    max_dd_delta: float | None = None
    date_start: str = ""
    date_end: str = ""
    label: str = ""
    source_path: str = ""


@dataclass(slots=True)
class StudyBundle:
    """Ingested 162-run study plus optional dual-run and portfolio payloads."""

    manifest: dict[str, Any]
    manifest_path: Path
    manifest_sha256: str
    tm_dir: Path | None
    runs: dict[str, RunRecord]
    strategies: tuple[StrategyIdentity, ...]
    variant_ids: tuple[str, ...]
    cost_assumption: str
    date_start: str
    date_end: str
    source_label: str
    missing_run_ids: tuple[str, ...]
    study_summary: dict[str, Any] | None = None
    dual_run: dict[str, Any] | None = None
    portfolio_input: dict[str, Any] | None = None
    notes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChartSpec:
    """Part III chart-quality metadata applied to every figure."""

    chart_id: str
    title: str
    xlabel: str
    ylabel: str
    date_range: str
    identifier: str
    cost_assumption: str
    gross_vs_net: str
    missing_note: str
    legend: bool = True


@dataclass(frozen=True, slots=True)
class GeneratedFile:
    """One generated artefact recorded in ``visual_manifest.json``."""

    relative_path: str
    sha256: str
    kind: str


@dataclass(slots=True)
class PipelineResult:
    """Return value of a completed visual-analytics generation."""

    output_dir: Path
    manifest_path: Path
    files: tuple[GeneratedFile, ...]
    matplotlib_available: bool
    notes: tuple[str, ...]
