"""Unit tests for the visual analytics pipeline using synthetic_test_fixture data."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
RESEARCH_ROOT = REPO_ROOT / "research"
if str(RESEARCH_ROOT) not in sys.path:
    sys.path.insert(0, str(RESEARCH_ROOT))

from visual_analytics.backend import (  # type: ignore[import-not-found]  # noqa: E402
    matplotlib_available,
)
from visual_analytics.cli import main as cli_main  # type: ignore[import-not-found]  # noqa: E402
from visual_analytics.constants import (  # type: ignore[import-not-found]  # noqa: E402
    DSR_PASS_BAR,
    SYNTHETIC_LABEL,
)
from visual_analytics.hashes import (  # type: ignore[import-not-found]  # noqa: E402
    sha256_file,
    sha256_json,
)
from visual_analytics.ingest import ingest_study  # type: ignore[import-not-found]  # noqa: E402
from visual_analytics.pipeline import (  # type: ignore[import-not-found]  # noqa: E402
    generate_visual_analytics,
)
from visual_analytics.quality import (  # type: ignore[import-not-found]  # noqa: E402
    ChartQualityError,
    validate_chart_spec,
)
from visual_analytics.types import ChartSpec  # type: ignore[import-not-found]  # noqa: E402

FIXED_TIMESTAMP = "2026-12-25T00:00:00Z"
VARIANTS = (
    "baseline_off",
    "initial_stop",
    "breakeven",
    "fixed_trail",
    "percent_trail",
    "atr_trail",
    "chandelier",
    "swing_trail",
    "psar",
    "profit_lock",
    "partial_close",
    "multi_tp",
    "dynamic_target",
    "time_stop",
    "volatility_regime",
    "event_risk",
    "breakeven_nominal",
    "swing_trail_structure",
)


def _trade(
    *,
    entry: str,
    exit_ts: str,
    gross_r: float,
    net_r: float,
) -> dict[str, Any]:
    return {
        "entry_ts": entry,
        "exit_ts": exit_ts,
        "side": "long",
        "gross_r": gross_r,
        "net_r": net_r,
        "cost_r": round(gross_r - net_r, 10),
        "holding_bars": 3,
        "exit_reason": "synthetic_test_fixture",
    }


def _result_payload(
    *,
    run_id: str,
    strategy_id: str,
    variant_id: str,
    symbol: str,
    timeframe: str,
    trades: list[dict[str, Any]],
) -> dict[str, Any]:
    net_r = sum(float(trade["net_r"]) for trade in trades)
    gross_r = sum(float(trade["gross_r"]) for trade in trades)
    cost_r = sum(float(trade["cost_r"]) for trade in trades)
    oos_trades = trades[len(trades) // 2 :]
    payload: dict[str, Any] = {
        "run_id": run_id,
        "strategy_id": strategy_id,
        "variant_id": variant_id,
        "symbol": symbol,
        "timeframe": timeframe,
        "label": SYNTHETIC_LABEL,
        "cost_profile": {
            "name": "synthetic_test_fixture",
            "source": "unit test fixture, not a market result",
            "slippage_ticks": 1.0,
            "commission_per_lot_round_trip_usd": 0.0,
        },
        "metrics": {
            "trade_count": len(trades),
            "gross_r_total": gross_r,
            "net_r_total": net_r,
            "total_cost_r": cost_r,
            "expectancy_r": (net_r / len(trades)) if trades else 0.0,
            "sharpe_ratio": 0.1 if net_r >= 0 else -0.2,
            "sortino_ratio": 0.1 if net_r >= 0 else -0.2,
            "profit_factor": 1.1 if net_r >= 0 else 0.4,
            "max_drawdown_pct": 4.0 if net_r >= 0 else 12.0,
            "net_return_pct": net_r,
        },
        "walk_forward": {
            "split_ts": "2025-01-01T00:00:00+00:00",
            "out_of_sample": {
                "trade_count": len(oos_trades),
                "net_r_total": sum(float(trade["net_r"]) for trade in oos_trades),
                "sharpe_ratio": 0.05 if net_r >= 0 else -0.1,
            },
        },
        "trades": trades,
        "performance_claim": None,
        "effective_start_ts": trades[0]["entry_ts"] if trades else "",
        "effective_end_ts": trades[-1]["exit_ts"] if trades else "",
    }
    payload["output_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "output_sha256"}
    )
    return payload


def _write_checkpoint(path: Path, result: dict[str, Any]) -> None:
    payload = {
        "run_id": result["run_id"],
        "status": "completed",
        "result": result,
        "output_sha256": result["output_sha256"],
    }
    payload["checkpoint_sha256"] = sha256_json(
        {key: value for key, value in payload.items() if key != "checkpoint_sha256"}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")


def write_synthetic_test_fixture(root: Path) -> tuple[Path, Path]:
    """Write a small 2-strategy x 18-variant synthetic_test_fixture study."""
    tm_dir = root / "tm162"
    checkpoints = tm_dir / "checkpoints"
    strategies = (
        {
            "strategy_id": "WINNER_SYNTH",
            "symbol": "BTCUSD",
            "timeframe": "H4",
            "profile_id": "synthetic",
        },
        {
            "strategy_id": "LOSER_SYNTH",
            "symbol": "XAUUSD",
            "timeframe": "H1",
            "profile_id": "synthetic",
        },
    )
    runs: list[dict[str, Any]] = []
    index = 1
    for strategy in strategies:
        for variant_id in VARIANTS:
            run_id = f"TM162-{strategy['strategy_id']}-{variant_id}"
            runs.append(
                {
                    "index": index,
                    "run_id": run_id,
                    "strategy_id": strategy["strategy_id"],
                    "variant_id": variant_id,
                    "symbol": strategy["symbol"],
                    "timeframe": strategy["timeframe"],
                }
            )
            index += 1
            if strategy["strategy_id"] == "LOSER_SYNTH" and variant_id == "event_risk":
                continue
            if strategy["strategy_id"] == "WINNER_SYNTH":
                trades = [
                    _trade(
                        entry="2024-06-01T00:00:00+00:00",
                        exit_ts="2024-06-02T00:00:00+00:00",
                        gross_r=1.2,
                        net_r=1.0,
                    ),
                    _trade(
                        entry="2025-02-01T00:00:00+00:00",
                        exit_ts="2025-02-03T00:00:00+00:00",
                        gross_r=0.8,
                        net_r=0.6,
                    ),
                    _trade(
                        entry="2025-03-01T00:00:00+00:00",
                        exit_ts="2025-03-02T00:00:00+00:00",
                        gross_r=-0.4,
                        net_r=-0.5,
                    ),
                ]
            else:
                trades = [
                    _trade(
                        entry="2024-06-01T00:00:00+00:00",
                        exit_ts="2024-06-02T00:00:00+00:00",
                        gross_r=-0.8,
                        net_r=-1.0,
                    ),
                    _trade(
                        entry="2025-02-01T00:00:00+00:00",
                        exit_ts="2025-02-03T00:00:00+00:00",
                        gross_r=-0.5,
                        net_r=-0.7,
                    ),
                    _trade(
                        entry="2025-03-01T00:00:00+00:00",
                        exit_ts="2025-03-02T00:00:00+00:00",
                        gross_r=0.2,
                        net_r=0.1,
                    ),
                ]
            result = _result_payload(
                run_id=run_id,
                strategy_id=strategy["strategy_id"],
                variant_id=variant_id,
                symbol=strategy["symbol"],
                timeframe=strategy["timeframe"],
                trades=trades,
            )
            _write_checkpoint(checkpoints / f"{run_id}.json", result)
    manifest = {
        "schema_version": 1,
        "study_id": "SYNTHETIC-TM162-FIXTURE",
        "label": SYNTHETIC_LABEL,
        "run_count": len(runs),
        "performance_claim": None,
        "strategies": list(strategies),
        "variants": [{"variant_id": variant_id} for variant_id in VARIANTS],
        "runs": runs,
    }
    manifest_path = tm_dir / "preregistered_manifest.json"
    tm_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return tm_dir, manifest_path


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


@pytest.mark.unit
def test_pipeline_writes_png_svg_html_csv_and_manifest(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    output_dir = tmp_path / "out"
    result = generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        timestamp=FIXED_TIMESTAMP,
        command="python -m visual_analytics --fixture synthetic_test_fixture",
        repo_root=REPO_ROOT,
    )
    vis = output_dir / "visualizations"
    if matplotlib_available():
        assert result.matplotlib_available is True
        pngs = sorted(vis.glob("*.png"))
        svgs = sorted(vis.glob("*.svg"))
        assert pngs
        assert svgs
        assert len(pngs) == len(svgs)
        for png in pngs:
            assert png.stat().st_size > 0
            svg = vis / f"{png.stem}.svg"
            assert svg.is_file()
            text = svg.read_text(encoding="utf-8")
            assert "Date range:" in text
            assert "Identifier:" in text
            assert "Gross" in text or "gross" in text or "Net" in text or "net" in text
    else:
        assert result.matplotlib_available is False
        note = vis / "MATPLOTLIB_UNAVAILABLE.txt"
        assert note.is_file()
        assert "matplotlib unavailable" in note.read_text(encoding="utf-8")
    dashboard = output_dir / "dashboards" / "index.html"
    assert dashboard.is_file()
    html = dashboard.read_text(encoding="utf-8")
    assert "Provenance" in html
    assert "LOSER_SYNTH" in html
    assert SYNTHETIC_LABEL in html
    report = output_dir / "performance" / "SUMMARY.md"
    assert report.is_file()
    report_text = report.read_text(encoding="utf-8")
    assert "LOSER_SYNTH" in report_text
    assert "performance_claim remains null" in report_text
    data_dir = output_dir / "data"
    for stem in (
        "strategy_summary",
        "equity_curves",
        "tm162_heatmap",
        "losing_strategies",
        "risk_adjusted",
        "portfolio_comparison",
    ):
        assert (data_dir / f"{stem}.csv").is_file()
    manifest = json.loads(
        (output_dir / "visual_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["source_manifest_sha256"] == sha256_file(manifest_path)
    assert manifest["timestamp"] == FIXED_TIMESTAMP
    assert manifest["performance_claim"] is None
    assert manifest["source_label"] == SYNTHETIC_LABEL
    hashed_paths = {item["path"] for item in manifest["files"]}
    assert "dashboards/index.html" in hashed_paths
    assert "data/losing_strategies.csv" in hashed_paths
    for item in manifest["files"]:
        path = output_dir / item["path"]
        assert path.is_file()
        assert sha256_file(path) == item["sha256"]


@pytest.mark.unit
def test_sha256_reproducibility_with_fixed_timestamp(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    first = tmp_path / "out1"
    second = tmp_path / "out2"
    kwargs = {
        "tm_dir": tm_dir,
        "manifest_path": manifest_path,
        "timestamp": FIXED_TIMESTAMP,
        "command": "repro-synthetic_test_fixture",
        "repo_root": REPO_ROOT,
    }
    generate_visual_analytics(output_dir=first, **kwargs)
    generate_visual_analytics(output_dir=second, **kwargs)
    first_manifest = json.loads(
        (first / "visual_manifest.json").read_text(encoding="utf-8")
    )
    second_manifest = json.loads(
        (second / "visual_manifest.json").read_text(encoding="utf-8")
    )
    assert first_manifest["files"] == second_manifest["files"]
    assert first_manifest["csv_sha256"] == second_manifest["csv_sha256"]
    assert first_manifest["chart_sha256"] == second_manifest["chart_sha256"]
    for item in first_manifest["files"]:
        assert sha256_file(first / item["path"]) == sha256_file(second / item["path"])


@pytest.mark.unit
def test_losing_strategies_are_never_omitted(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    output_dir = tmp_path / "out"
    generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        timestamp=FIXED_TIMESTAMP,
        repo_root=REPO_ROOT,
    )
    summary = _read_csv(output_dir / "data" / "strategy_summary.csv")
    ids = {row["strategy_id"] for row in summary}
    assert ids == {"WINNER_SYNTH", "LOSER_SYNTH"}
    loser = next(row for row in summary if row["strategy_id"] == "LOSER_SYNTH")
    assert loser["losing"] == "true"
    assert float(loser["net_r_total"]) < 0.0
    losing_table = _read_csv(output_dir / "data" / "losing_strategies.csv")
    losing_ids = {row["strategy_id"] for row in losing_table}
    assert "LOSER_SYNTH" in losing_ids
    heatmap = _read_csv(output_dir / "data" / "tm162_heatmap.csv")
    assert any(row["strategy_id"] == "LOSER_SYNTH" for row in heatmap)
    html = (output_dir / "dashboards" / "index.html").read_text(encoding="utf-8")
    assert "LOSER_SYNTH" in html
    if matplotlib_available():
        svg = (output_dir / "visualizations" / "gross_vs_net_returns.svg").read_text(
            encoding="utf-8"
        )
        assert "LOSER_SYNTH" in svg


@pytest.mark.unit
def test_missing_checkpoint_is_annotated_and_retained(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    bundle = ingest_study(tm_dir=tm_dir, manifest_path=manifest_path)
    missing_id = "TM162-LOSER_SYNTH-event_risk"
    assert missing_id in bundle.missing_run_ids
    assert bundle.runs[missing_id].missing is True
    output_dir = tmp_path / "out"
    generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        timestamp=FIXED_TIMESTAMP,
        repo_root=REPO_ROOT,
    )
    heatmap = _read_csv(output_dir / "data" / "tm162_heatmap.csv")
    missing_rows = [
        row
        for row in heatmap
        if row["strategy_id"] == "LOSER_SYNTH" and row["variant_id"] == "event_risk"
    ]
    assert missing_rows
    assert missing_rows[0]["missing"] == "true"
    report = (output_dir / "performance" / "SUMMARY.md").read_text(encoding="utf-8")
    assert missing_id in report
    if matplotlib_available():
        svg = (output_dir / "visualizations" / "tm162_oos_net_r_delta.svg").read_text(
            encoding="utf-8"
        )
        assert "missing data" in svg.lower()


@pytest.mark.unit
def test_dsr_gate_is_explicit_and_sharpe_is_not_alone(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    output_dir = tmp_path / "out"
    generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        timestamp=FIXED_TIMESTAMP,
        repo_root=REPO_ROOT,
    )
    rows = _read_csv(output_dir / "data" / "risk_adjusted.csv")
    assert rows
    for row in rows:
        assert row["dsr_pass_bar"] == str(DSR_PASS_BAR)
        assert row["sharpe_ratio"] != ""
        assert row["sortino_ratio"] != ""
        assert row["profit_factor"] != ""
        assert row["expectancy_r"] != ""
    if matplotlib_available():
        svg = (output_dir / "visualizations" / "dsr_gate_comparison.svg").read_text(
            encoding="utf-8"
        )
        assert "0.95" in svg
        assert "DSR" in svg


@pytest.mark.unit
def test_chart_quality_helper_rejects_missing_fields() -> None:
    spec = ChartSpec(
        chart_id="bad",
        title="",
        xlabel="x",
        ylabel="y",
        date_range="a to b",
        identifier="S",
        cost_assumption="costs",
        gross_vs_net="net",
        missing_note="missing data: none recorded",
    )
    with pytest.raises(ChartQualityError):
        validate_chart_spec(spec)


@pytest.mark.unit
def test_cli_generates_manifest(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    output_dir = tmp_path / "cli-out"
    code = cli_main(
        [
            "--output-dir",
            str(output_dir),
            "--tm-dir",
            str(tm_dir),
            "--manifest",
            str(manifest_path),
            "--timestamp",
            FIXED_TIMESTAMP,
        ]
    )
    assert code == 0
    assert (output_dir / "visual_manifest.json").is_file()
    assert (output_dir / "dashboards" / "index.html").is_file()


@pytest.mark.unit
def test_optional_dual_run_and_portfolio_inputs(tmp_path: Path) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    dual_dir = tmp_path / "dual"
    dual_dir.mkdir()
    (dual_dir / "dual_run_parity.json").write_text(
        json.dumps({"status": "parity", "label": SYNTHETIC_LABEL}) + "\n",
        encoding="utf-8",
    )
    portfolio = tmp_path / "portfolio.json"
    portfolio.write_text(
        json.dumps({"label": SYNTHETIC_LABEL, "books": []}) + "\n",
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        dual_run_dir=dual_dir,
        portfolio_path=portfolio,
        timestamp=FIXED_TIMESTAMP,
        repo_root=REPO_ROOT,
    )
    report = (output_dir / "performance" / "SUMMARY.md").read_text(encoding="utf-8")
    assert "dual-run" in report
    assert "portfolio" in report


@pytest.mark.unit
def test_missing_matplotlib_still_writes_tables_html_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tm_dir, manifest_path = write_synthetic_test_fixture(tmp_path / "fixture")
    monkeypatch.setattr(
        "visual_analytics.charts.render.matplotlib_available", lambda: False
    )
    monkeypatch.setattr("visual_analytics.pipeline.matplotlib_available", lambda: False)
    monkeypatch.setattr(
        "visual_analytics.charts.render.matplotlib_status",
        lambda: "matplotlib unavailable: synthetic_test_fixture",
    )
    monkeypatch.setattr(
        "visual_analytics.pipeline.matplotlib_status",
        lambda: "matplotlib unavailable: synthetic_test_fixture",
    )
    output_dir = tmp_path / "out"
    result = generate_visual_analytics(
        output_dir=output_dir,
        tm_dir=tm_dir,
        manifest_path=manifest_path,
        timestamp=FIXED_TIMESTAMP,
        repo_root=REPO_ROOT,
    )
    assert result.matplotlib_available is False
    assert (output_dir / "data" / "losing_strategies.csv").is_file()
    assert (output_dir / "dashboards" / "index.html").is_file()
    assert (output_dir / "visualizations" / "MATPLOTLIB_UNAVAILABLE.txt").is_file()
    html = (output_dir / "dashboards" / "index.html").read_text(encoding="utf-8")
    assert "LOSER_SYNTH" in html
    manifest = json.loads(
        (output_dir / "visual_manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["matplotlib_available"] is False
    assert manifest["performance_claim"] is None
