"""End-to-end visual analytics generation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from visual_analytics.backend import matplotlib_available, matplotlib_status
from visual_analytics.charts import generate_all_charts
from visual_analytics.constants import (
    OUTPUT_DASHBOARDS,
    OUTPUT_DATA,
    OUTPUT_PERFORMANCE,
    OUTPUT_VISUALIZATIONS,
    PACKAGE_VERSION,
    SCHEMA_VERSION,
    VISUAL_MANIFEST_NAME,
)
from visual_analytics.dashboard import write_dashboard
from visual_analytics.hashes import atomic_write_json, sha256_file
from visual_analytics.ingest import ingest_study
from visual_analytics.provenance import git_commit, utc_timestamp
from visual_analytics.report import write_report
from visual_analytics.tables import iter_csv_stems, write_all_tables
from visual_analytics.types import GeneratedFile, PipelineResult, StudyBundle


def generate_visual_analytics(
    *,
    output_dir: Path,
    tm_dir: Path | None = None,
    manifest_path: Path | None = None,
    dual_run_dir: Path | None = None,
    portfolio_path: Path | None = None,
    timestamp: str | None = None,
    command: str | None = None,
    repo_root: Path | None = None,
) -> PipelineResult:
    """Ingest recorded artefacts and write the full visual-analytics layout."""
    output_dir = output_dir.resolve()
    vis_dir = output_dir / OUTPUT_VISUALIZATIONS
    dash_dir = output_dir / OUTPUT_DASHBOARDS
    perf_dir = output_dir / OUTPUT_PERFORMANCE
    data_dir = output_dir / OUTPUT_DATA
    for directory in (vis_dir, dash_dir, perf_dir, data_dir):
        directory.mkdir(parents=True, exist_ok=True)

    bundle = ingest_study(
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        dual_run_dir=dual_run_dir,
        portfolio_path=portfolio_path,
    )
    csv_hashes = write_all_tables(data_dir, bundle)
    chart_hashes = generate_all_charts(vis_dir, bundle)
    stamp = utc_timestamp(timestamp)
    commit = git_commit(repo_root)
    command_text = command or "python -m visual_analytics"
    provenance: dict[str, Any] = {
        "git_commit": commit,
        "command": command_text,
        "timestamp": stamp,
    }
    chart_pngs = sorted(name for name in chart_hashes if name.endswith(".png"))
    write_dashboard(
        dash_dir,
        bundle=bundle,
        chart_files=chart_pngs,
        csv_dir=data_dir,
        provenance=provenance,
    )
    chart_ids = sorted({Path(name).stem for name in chart_pngs})
    write_report(
        perf_dir,
        bundle=bundle,
        chart_ids=chart_ids,
        csv_stems=list(iter_csv_stems()),
        provenance=provenance,
        matplotlib_note=matplotlib_status(),
    )

    files = _collect_generated(output_dir)
    manifest = _build_manifest(
        bundle=bundle,
        files=files,
        provenance=provenance,
        csv_hashes=csv_hashes,
        chart_hashes=chart_hashes,
        matplotlib_ok=matplotlib_available(),
    )
    manifest_path_out = output_dir / VISUAL_MANIFEST_NAME
    atomic_write_json(manifest_path_out, manifest)
    files.append(
        GeneratedFile(
            relative_path=VISUAL_MANIFEST_NAME,
            sha256=sha256_file(manifest_path_out),
            kind="manifest",
        )
    )
    notes = list(bundle.notes)
    if not matplotlib_available():
        notes.append(matplotlib_status())
    return PipelineResult(
        output_dir=output_dir,
        manifest_path=manifest_path_out,
        files=tuple(files),
        matplotlib_available=matplotlib_available(),
        notes=tuple(notes),
    )


def _collect_generated(output_dir: Path) -> list[GeneratedFile]:
    files: list[GeneratedFile] = []
    for path in sorted(output_dir.rglob("*")):
        if not path.is_file():
            continue
        if path.name == VISUAL_MANIFEST_NAME:
            continue
        relative = path.relative_to(output_dir).as_posix()
        files.append(
            GeneratedFile(
                relative_path=relative,
                sha256=sha256_file(path),
                kind=_kind_for(path),
            )
        )
    return files


def _kind_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "chart_png"
    if suffix == ".svg":
        return "chart_svg"
    if suffix == ".csv":
        return "table_csv"
    if suffix == ".html":
        return "dashboard_html"
    if suffix == ".md":
        return "report_markdown"
    return "other"


def _build_manifest(
    *,
    bundle: StudyBundle,
    files: list[GeneratedFile],
    provenance: dict[str, Any],
    csv_hashes: dict[str, str],
    chart_hashes: dict[str, str],
    matplotlib_ok: bool,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "package_version": PACKAGE_VERSION,
        "source_manifest_path": str(bundle.manifest_path),
        "source_manifest_sha256": bundle.manifest_sha256,
        "source_label": bundle.source_label,
        "git_commit": provenance["git_commit"],
        "command": provenance["command"],
        "timestamp": provenance["timestamp"],
        "performance_claim": None,
        "matplotlib_available": matplotlib_ok,
        "missing_run_ids": list(bundle.missing_run_ids),
        "cost_assumption": bundle.cost_assumption,
        "date_range": {"start": bundle.date_start, "end": bundle.date_end},
        "csv_sha256": csv_hashes,
        "chart_sha256": chart_hashes,
        "files": [
            {
                "path": item.relative_path,
                "sha256": item.sha256,
                "kind": item.kind,
            }
            for item in files
        ],
        "notes": list(bundle.notes),
    }
