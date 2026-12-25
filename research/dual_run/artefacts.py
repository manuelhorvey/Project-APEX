"""Write dual-run manifest, parity payload, report, and checksum sidecar."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dual_run.hashes import canonical_json_dumps, sha256_file
from dual_run.serialize import (
    dual_run_config_to_dict,
    input_file_record_to_dict,
    to_jsonable,
)
from dual_run.types import (
    ENGINE_APEXBT,
    ENGINE_APEXLIVE,
    ENGINE_RUNTIME,
    DualRunConfig,
    InputFileRecord,
)

__all__ = [
    "CHECKSUMS_FILENAME",
    "MANIFEST_FILENAME",
    "PARITY_FILENAME",
    "REPORT_FILENAME",
    "SCHEMA_VERSION",
    "write_artefacts",
]

SCHEMA_VERSION = "1.0"
MANIFEST_FILENAME = "dual_run_manifest.json"
PARITY_FILENAME = "dual_run_parity.json"
REPORT_FILENAME = "DUAL_RUN_REPORT.md"
CHECKSUMS_FILENAME = "dual_run_checksums.json"

_FABRICATION_NOTICE = (
    "This report is generated from the supplied data directory; "
    "it is not a fabricated 2025 Exness result."
)


def write_artefacts(
    *,
    output_dir: Path | str,
    config: DualRunConfig,
    git_sha: str,
    input_files: Sequence[InputFileRecord],
    parity: Mapping[str, Any],
    extra_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Write dual-run artefacts and return paths plus SHA-256 digests.

    Write order:

    1. ``dual_run_parity.json`` and ``DUAL_RUN_REPORT.md``
    2. ``dual_run_manifest.json`` including those artefact hashes
    3. ``dual_run_checksums.json`` mapping the three primary files to SHA-256
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    converted = to_jsonable(dict(parity))
    if not isinstance(converted, dict):
        msg = "parity payload must serialize to a dict"
        raise TypeError(msg)
    parity_payload = converted
    parity_payload.setdefault("schema_version", SCHEMA_VERSION)
    parity_payload.setdefault("generated_at_utc", generated_at)
    parity_payload.setdefault("git_sha", git_sha)

    parity_path = out / PARITY_FILENAME
    _write_text(parity_path, canonical_json_dumps(parity_payload))
    parity_sha = sha256_file(parity_path)

    input_records = [input_file_record_to_dict(record) for record in input_files]
    report_path = out / REPORT_FILENAME
    report_text = _render_report(
        config=config,
        git_sha=git_sha,
        generated_at=generated_at,
        input_records=input_records,
        parity=parity_payload,
        parity_sha256=parity_sha,
    )
    _write_text(report_path, report_text)
    report_sha = sha256_file(report_path)

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "git_sha": git_sha,
        "generated_at_utc": generated_at,
        "start_date": config.start_date,
        "end_date": config.end_date,
        "data_dir": config.data_dir,
        "execution_mode": "SIMULATED",
        "live_broker_enabled": False,
        "engines": [ENGINE_RUNTIME, ENGINE_APEXBT, ENGINE_APEXLIVE],
        "input_files": input_records,
        "config": dual_run_config_to_dict(config),
        "artefact_sha256": {
            PARITY_FILENAME: parity_sha,
            REPORT_FILENAME: report_sha,
        },
        "safety": {
            "execution_mode": "SIMULATED",
            "live_broker_enabled": False,
            "execution_interlock": "locked",
        },
        "statement": _FABRICATION_NOTICE,
    }
    if extra_manifest is not None:
        manifest["extra"] = dict(extra_manifest)

    manifest_path = out / MANIFEST_FILENAME
    _write_text(manifest_path, canonical_json_dumps(manifest))
    manifest_sha = sha256_file(manifest_path)

    checksums = {
        MANIFEST_FILENAME: manifest_sha,
        PARITY_FILENAME: parity_sha,
        REPORT_FILENAME: report_sha,
    }
    checksums_path = out / CHECKSUMS_FILENAME
    _write_text(checksums_path, canonical_json_dumps(checksums))
    checksums_sha = sha256_file(checksums_path)

    paths = {
        MANIFEST_FILENAME: str(manifest_path),
        PARITY_FILENAME: str(parity_path),
        REPORT_FILENAME: str(report_path),
        CHECKSUMS_FILENAME: str(checksums_path),
    }
    digests = {
        MANIFEST_FILENAME: manifest_sha,
        PARITY_FILENAME: parity_sha,
        REPORT_FILENAME: report_sha,
        CHECKSUMS_FILENAME: checksums_sha,
    }
    return {
        "output_dir": str(out),
        "paths": paths,
        "sha256": digests,
        "generated_at_utc": generated_at,
    }


def _write_text(path: Path, text: str) -> None:
    payload = text if text.endswith("\n") else text + "\n"
    path.write_text(payload, encoding="utf-8")


def _render_report(
    *,
    config: DualRunConfig,
    git_sha: str,
    generated_at: str,
    input_records: Sequence[Mapping[str, Any]],
    parity: Mapping[str, Any],
    parity_sha256: str,
) -> str:
    end_date = config.end_date if config.end_date is not None else "(open)"
    status = str(parity.get("status", "unknown"))
    books_compared = parity.get("books_compared", 0)
    align_live = "n/a"
    align_bt = "n/a"
    max_equity = "n/a"
    fill_delta = "n/a"
    trade_delta = "n/a"
    aggregate = parity.get("aggregate")
    if isinstance(aggregate, Mapping):
        align_live = str(
            aggregate.get("mean_signal_alignment_rate_runtime_vs_apexlive", "n/a")
        )
        align_bt = str(
            aggregate.get("mean_signal_alignment_rate_runtime_vs_apexbt", "n/a")
        )
        max_equity = str(aggregate.get("max_equity_divergence", "n/a"))
        fill_delta = str(aggregate.get("total_fill_count_delta", "n/a"))
        trade_delta = str(aggregate.get("total_trade_count_delta", "n/a"))

    lines = [
        "# Dual-run comparison report",
        "",
        f"- Git SHA: `{git_sha}`",
        f"- Generated at (UTC): `{generated_at}`",
        f"- Date range: `{config.start_date}` to `{end_date}`",
        f"- Data directory: `{config.data_dir}`",
        f"- Output directory: `{config.output_dir}`",
        "",
        "## Safety",
        "",
        "- Execution mode: `SIMULATED` only.",
        "- Live broker: disabled.",
        "- ExecutionInterlock locked.",
        "",
        "## Provenance",
        "",
        _FABRICATION_NOTICE,
        "",
        "## Aggregate status",
        "",
        f"- Status: `{status}`",
        f"- Books compared: `{books_compared}`",
        f"- Any divergence: `{parity.get('any_divergence')}`",
        f"- Mean signal alignment rate (runtime vs apexlive): `{align_live}`",
        f"- Mean signal alignment rate (runtime vs apexbt): `{align_bt}`",
        f"- Max equity divergence: `{max_equity}`",
        f"- Total fill-count delta: `{fill_delta}`",
        f"- Total trade-count delta: `{trade_delta}`",
        "",
        "## Per-book metrics",
        "",
        "| Book | Symbol | TF | Comparison | Align | Signal mismatch | "
        "Fill delta | Trade delta | Max |dEquity| | First divergence |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    books = _iter_books(parity)
    if not books:
        lines.append("| (none) |  |  |  |  |  |  |  |  |  |")
    for book in books:
        book_id = str(book.get("book_id", ""))
        symbol = str(book.get("symbol", ""))
        timeframe = str(book.get("timeframe", ""))
        for pair_key in ("runtime_vs_apexlive", "runtime_vs_apexbt"):
            pair = book.get(pair_key)
            if not isinstance(pair, Mapping):
                continue
            first_div = pair.get("first_divergence_timestamp")
            first_div_text = "null" if first_div is None else str(first_div)
            lines.append(
                "| "
                + " | ".join(
                    [
                        book_id,
                        symbol,
                        timeframe,
                        pair_key,
                        str(pair.get("signal_alignment_rate", "")),
                        str(pair.get("signal_mismatch_count", "")),
                        str(pair.get("fill_count_delta", "")),
                        str(pair.get("trade_count_delta", "")),
                        str(pair.get("equity_max_abs_divergence", "")),
                        first_div_text,
                    ]
                )
                + " |"
            )

    lines.extend(["", "## Input file hashes", ""])
    if input_records:
        lines.extend(
            [
                "| Path | Symbol | TF | Rows | SHA-256 |",
                "| --- | --- | --- | ---: | --- |",
            ]
        )
        for record in input_records:
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(record.get("path", "")),
                        str(record.get("symbol", "")),
                        str(record.get("timeframe", "")),
                        str(record.get("rows", "")),
                        f"`{record.get('sha256', '')}`",
                    ]
                )
                + " |"
            )
    else:
        lines.append("No input files were recorded.")

    lines.extend(
        [
            "",
            "## Artefact hashes",
            "",
            f"- `{PARITY_FILENAME}`: `{parity_sha256}`",
            (
                f"- `{MANIFEST_FILENAME}`, `{REPORT_FILENAME}`, and "
                f"`{CHECKSUMS_FILENAME}` digests are recorded in "
                f"`{CHECKSUMS_FILENAME}` after those files are written. "
                "The report omits its own digest so the checksum remains stable."
            ),
            "",
        ]
    )
    return "\n".join(lines)


def _iter_books(parity: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    books = parity.get("books")
    collected: list[Mapping[str, Any]] = []
    if isinstance(books, Sequence) and not isinstance(books, (str, bytes)):
        for item in books:
            if isinstance(item, Mapping):
                collected.append(_book_metrics_view(item))
        if collected:
            return collected

    per_instrument = parity.get("per_instrument")
    if isinstance(per_instrument, Mapping):
        for value in per_instrument.values():
            if not isinstance(value, Mapping):
                continue
            if "book_id" in value or "comparison" in value:
                collected.append(_book_metrics_view(value))
                continue
            for nested in value.values():
                if isinstance(nested, Mapping) and (
                    "book_id" in nested or "comparison" in nested
                ):
                    collected.append(_book_metrics_view(nested))
    return collected


def _book_metrics_view(book: Mapping[str, Any]) -> Mapping[str, Any]:
    comparison = book.get("comparison")
    if isinstance(comparison, Mapping) and (
        "runtime_vs_apexlive" in comparison or "runtime_vs_apexbt" in comparison
    ):
        view = dict(comparison)
        for key in ("book_id", "symbol", "timeframe"):
            if key in book:
                view[key] = book[key]
        return view
    return book
