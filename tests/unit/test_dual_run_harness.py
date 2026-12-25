"""Unit, integration, and failure-mode tests for the dual-run harness."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from apex.config import Environment, ExecutionSafetyConfig
from apex.domain import ExecutionInterlockError, Timeframe
from apex.execution import ExecutionInterlock, ExecutionMode
from apex.runtime import (
    ApexPipeline,
    BookRuntimeConfig,
    MonitoringRuntimeConfig,
    RuntimeConfig,
)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "research"))

from dual_run import runtime_adapter  # type: ignore[import-not-found]  # noqa: E402
from dual_run.artefacts import (  # type: ignore[import-not-found]  # noqa: E402
    CHECKSUMS_FILENAME,
    MANIFEST_FILENAME,
    PARITY_FILENAME,
    REPORT_FILENAME,
    write_artefacts,
)
from dual_run.books import books_by_id  # type: ignore[import-not-found]  # noqa: E402
from dual_run.cli import build_parser  # type: ignore[import-not-found]  # noqa: E402
from dual_run.cli import main as cli_main  # noqa: E402
from dual_run.fixtures import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_FIXTURE_BARS,
    build_synthetic_bars,
    write_synthetic_dataset,
)
from dual_run.hashes import sha256_file  # type: ignore[import-not-found]  # noqa: E402
from dual_run.loader import (  # type: ignore[import-not-found]  # noqa: E402
    DualRunDataError,
    load_book_bars,
    parse_utc_date,
    resolve_dataset_file,
)
from dual_run.metrics import (  # type: ignore[import-not-found]  # noqa: E402
    COMPARISON_RUNTIME_VS_APEXBT,
    COMPARISON_RUNTIME_VS_APEXLIVE,
    aggregate_parity,
    compare_book_traces,
)
from dual_run.runner import run_dual_run  # type: ignore[import-not-found]  # noqa: E402
from dual_run.runtime_adapter import (  # type: ignore[import-not-found]  # noqa: E402
    replay_runtime_book,
)
from dual_run.safety import (  # type: ignore[import-not-found]  # noqa: E402
    assert_pipeline_refuses_live,
    assert_simulated_only,
)
from dual_run.types import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_START_DATE,
    ENGINE_APEXBT,
    ENGINE_APEXLIVE,
    ENGINE_RUNTIME,
    BarCycle,
    DualRunBook,
    DualRunConfig,
    EngineTrace,
    FillSnapshot,
    InputFileRecord,
    SignalSnapshot,
)

LIVE_VENV_PYTHON = REPO / "research" / "live" / ".venv" / "bin" / "python"
PAIR_KEYS = (COMPARISON_RUNTIME_VS_APEXLIVE, COMPARISON_RUNTIME_VS_APEXBT)
REQUIRED_ARTEFACTS = (MANIFEST_FILENAME, PARITY_FILENAME, REPORT_FILENAME)


def _ts(hour: int = 0) -> datetime:
    return datetime(2025, 1, 1, hour, 0, tzinfo=UTC)


def _signal(timestamp: datetime, direction: int) -> SignalSnapshot:
    return SignalSnapshot(
        timestamp=timestamp,
        strategy_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        direction=direction,
        strength=1.0,
        stop_distance=100.0,
        target_distance=250.0,
        tag="fixture",
    )


def _cycle(
    timestamp: datetime,
    *,
    direction: int = 1,
    equity_usd: float = 500.0,
    fill_count: int = 0,
) -> BarCycle:
    fills: tuple[FillSnapshot, ...] = ()
    if fill_count:
        fills = (
            FillSnapshot(
                timestamp=timestamp,
                symbol="BTCUSD",
                side="BUY",
                lots=0.01,
                price=100.0,
            ),
        )
    return BarCycle(
        timestamp=timestamp,
        signals=(_signal(timestamp, direction),),
        positions=(),
        fills=fills,
        equity_usd=equity_usd,
        halted=False,
        risk_events=(),
        open_position_count=0,
    )


def _trace(
    engine_id: str,
    *,
    cycles: tuple[BarCycle, ...] | None = None,
    fill_count: int = 1,
    trade_count: int = 1,
    final_equity_usd: float = 501.0,
) -> EngineTrace:
    resolved = (
        cycles
        if cycles is not None
        else (
            _cycle(_ts(0), equity_usd=500.0),
            _cycle(_ts(4), equity_usd=501.0, fill_count=1),
        )
    )
    return EngineTrace(
        engine_id=engine_id,
        book_id="T09_BTC_H4_CENT",
        symbol="BTCUSD",
        timeframe="H4",
        initial_equity_usd=500.0,
        final_equity_usd=final_equity_usd,
        trade_count=trade_count,
        fill_count=fill_count,
        halt_events=(),
        cycles=resolved,
        metadata={"source": "synthetic"},
    )


def _matching_traces() -> tuple[EngineTrace, EngineTrace, EngineTrace]:
    runtime = _trace(ENGINE_RUNTIME)
    apexbt = _trace(ENGINE_APEXBT)
    apexlive = _trace(ENGINE_APEXLIVE)
    return runtime, apexbt, apexlive


def _test_book(*, warmup_bars: int = 8) -> DualRunBook:
    catalog = books_by_id()["T09_BTC_H4_CENT"]
    return replace(catalog, warmup_bars=warmup_bars)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pair(result: dict[str, Any], key: str) -> dict[str, Any]:
    payload = result[key]
    assert isinstance(payload, dict)
    return payload


@pytest.mark.unit
def test_synthetic_bars_are_deterministic_utc_ohlc() -> None:
    first = build_synthetic_bars()
    second = build_synthetic_bars()
    assert first == second
    assert len(first) == DEFAULT_FIXTURE_BARS
    assert first[0].timestamp.tzinfo is not None
    assert first[0].timestamp.utcoffset() == timedelta(0)
    for bar in first:
        assert bar.timestamp.tzinfo is not None
        assert bar.high >= max(bar.open, bar.close)
        assert bar.low <= min(bar.open, bar.close)
        assert bar.high >= bar.low


@pytest.mark.unit
def test_matching_traces_yield_parity_and_zero_mismatch_metrics() -> None:
    runtime, apexbt, apexlive = _matching_traces()
    result = compare_book_traces(runtime, apexbt, apexlive)
    assert result["status"] == "parity"
    assert result["diverged"] is False
    for key in PAIR_KEYS:
        pair = _pair(result, key)
        assert pair["signal_alignment_rate"] == 1.0
        assert pair["signal_mismatch_count"] == 0
        assert pair["fill_count_delta"] == 0
        assert pair["trade_count_delta"] == 0
        assert pair["equity_max_abs_divergence"] == 0.0
        assert pair["final_equity_delta"] == 0.0
        assert pair["first_divergence_timestamp"] is None
        assert pair["diverged"] is False

    aggregate = aggregate_parity([result])
    assert aggregate["status"] == "parity"
    assert aggregate["any_divergence"] is False
    assert aggregate["books_compared"] == 1
    summary = aggregate["aggregate"]
    assert isinstance(summary, dict)
    assert summary["mean_signal_alignment_rate"] == 1.0
    assert summary["max_equity_divergence"] == 0.0
    assert summary["total_fill_count_delta"] == 0
    assert summary["total_trade_count_delta"] == 0


@pytest.mark.unit
def test_signal_direction_change_sets_first_divergence() -> None:
    runtime, apexbt, apexlive = _matching_traces()
    mutated_cycle = replace(
        runtime.cycles[1],
        signals=(_signal(runtime.cycles[1].timestamp, direction=-1),),
    )
    diverged_runtime = replace(
        runtime,
        cycles=(runtime.cycles[0], mutated_cycle),
    )
    result = compare_book_traces(diverged_runtime, apexbt, apexlive)
    assert result["status"] == "divergence"
    assert result["diverged"] is True
    expected_ts = runtime.cycles[1].timestamp.isoformat().replace("+00:00", "Z")
    for key in PAIR_KEYS:
        pair = _pair(result, key)
        assert pair["signal_mismatch_count"] >= 1
        assert pair["signal_alignment_rate"] < 1.0
        assert pair["first_divergence_timestamp"] == expected_ts
        assert pair["diverged"] is True


@pytest.mark.unit
def test_equity_change_fires_mismatch_metrics() -> None:
    runtime, apexbt, apexlive = _matching_traces()
    mutated_cycle = replace(runtime.cycles[1], equity_usd=525.0)
    diverged_runtime = replace(
        runtime,
        cycles=(runtime.cycles[0], mutated_cycle),
        final_equity_usd=525.0,
    )
    result = compare_book_traces(diverged_runtime, apexbt, apexlive)
    expected_ts = runtime.cycles[1].timestamp.isoformat().replace("+00:00", "Z")
    for key in PAIR_KEYS:
        pair = _pair(result, key)
        assert pair["equity_max_abs_divergence"] > 0.0
        assert pair["final_equity_delta"] != 0.0
        assert pair["first_divergence_timestamp"] == expected_ts
        assert pair["diverged"] is True


@pytest.mark.unit
def test_fill_count_change_fires_mismatch_metrics() -> None:
    runtime, apexbt, apexlive = _matching_traces()
    diverged_runtime = replace(runtime, fill_count=runtime.fill_count + 2)
    result = compare_book_traces(diverged_runtime, apexbt, apexlive)
    for key in PAIR_KEYS:
        pair = _pair(result, key)
        assert pair["fill_count_delta"] == 2
        assert pair["first_divergence_timestamp"] is not None
        assert pair["diverged"] is True
    aggregate = aggregate_parity([result])
    assert aggregate["status"] == "divergence"
    assert aggregate["any_divergence"] is True


@pytest.mark.unit
def test_sha256_file_is_deterministic_and_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "payload.bin"
    path.write_bytes(b"dual-run-hash-fixture\n")
    first = sha256_file(path)
    second = sha256_file(path)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    assert first == second == expected
    assert sha256_file(str(path)) == expected


@pytest.mark.unit
def test_write_artefacts_records_required_files_and_input_hashes(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    written = write_synthetic_dataset(data_dir, n_bars=8)
    csv_path = written[0]
    digest = sha256_file(csv_path)
    record = InputFileRecord(
        path=str(csv_path.resolve()),
        sha256=digest,
        symbol="BTCUSD",
        timeframe="H4",
        rows=8,
        bytes=csv_path.stat().st_size,
    )
    runtime, apexbt, apexlive = _matching_traces()
    parity = aggregate_parity([compare_book_traces(runtime, apexbt, apexlive)])
    output_dir = tmp_path / "artefacts"
    config = DualRunConfig(
        data_dir=str(data_dir),
        start_date=DEFAULT_START_DATE,
        end_date="2025-01-02",
        output_dir=str(output_dir),
        books=("T09_BTC_H4_CENT",),
    )
    result = write_artefacts(
        output_dir=output_dir,
        config=config,
        git_sha="testdeadbeef",
        input_files=(record,),
        parity=parity,
    )
    for name in REQUIRED_ARTEFACTS:
        path = output_dir / name
        assert path.is_file()
        assert _file_sha256(path) == sha256_file(path)
        sha_map = result["sha256"]
        assert isinstance(sha_map, dict)
        assert sha_map[name] == _file_sha256(path)

    checksums_path = output_dir / CHECKSUMS_FILENAME
    assert checksums_path.is_file()
    checksums = json.loads(checksums_path.read_text(encoding="utf-8"))
    for name in REQUIRED_ARTEFACTS:
        assert checksums[name] == _file_sha256(output_dir / name)

    manifest = json.loads((output_dir / MANIFEST_FILENAME).read_text(encoding="utf-8"))
    assert manifest["execution_mode"] == "SIMULATED"
    assert manifest["live_broker_enabled"] is False
    recorded = manifest["input_files"]
    assert isinstance(recorded, list)
    assert recorded[0]["sha256"] == digest
    assert recorded[0]["path"] == str(csv_path.resolve())
    report = (output_dir / REPORT_FILENAME).read_text(encoding="utf-8")
    assert "not a fabricated 2025 Exness result" in report
    assert digest in report


@pytest.mark.unit
def test_cli_parser_defaults_start_date(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    output_dir = tmp_path / "out"
    parser = build_parser()
    args = parser.parse_args(
        ["--data-dir", str(data_dir), "--output-dir", str(output_dir)]
    )
    assert args.start_date == DEFAULT_START_DATE
    assert args.end_date is None
    assert args.data_dir == str(data_dir)
    assert args.output_dir == str(output_dir)


@pytest.mark.integration
def test_loader_and_runtime_replay_are_read_only_and_simulated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    written = write_synthetic_dataset(data_dir, n_bars=DEFAULT_FIXTURE_BARS)
    csv_path = written[0]
    before = {path: sha256_file(path) for path in written}

    book = _test_book()
    start = parse_utc_date(DEFAULT_START_DATE)
    loaded = load_book_bars(
        data_dir,
        book,
        start=start,
        end=start + timedelta(days=14),
        warmup_bars=book.warmup_bars,
    )
    assert loaded.input_files
    assert loaded.input_files[0].sha256 == before[csv_path]
    resolved = resolve_dataset_file(data_dir, "BTCUSD", "H4")
    assert resolved == csv_path

    constructed: list[ApexPipeline] = []
    original_pipeline = runtime_adapter.ApexPipeline

    def _recording_pipeline(config: RuntimeConfig) -> ApexPipeline:
        pipeline = cast(ApexPipeline, original_pipeline(config))
        constructed.append(pipeline)
        return pipeline

    monkeypatch.setattr(runtime_adapter, "ApexPipeline", _recording_pipeline)

    state_dir = tmp_path / "runtime-state"
    end = loaded.bars_by_symbol["BTCUSD"][-1].timestamp
    trace = replay_runtime_book(
        book,
        loaded.bars_by_symbol,
        start=start,
        end=end,
        state_dir=state_dir,
        initial_equity_usd=500.0,
        warmup_bars=book.warmup_bars,
    )
    assert constructed, "runtime adapter must construct ApexPipeline"
    pipeline = constructed[0]
    interlock = pipeline._interlock
    assert isinstance(interlock, ExecutionInterlock)
    assert interlock.mode is ExecutionMode.SIMULATED
    assert trace.engine_id == ENGINE_RUNTIME
    assert trace.book_id == book.book_id
    assert len(trace.cycles) >= 1
    assert trace.metadata["environment"] == Environment.SHADOW.value

    after = {path: sha256_file(path) for path in written}
    assert after == before
    for record in loaded.input_files:
        assert sha256_file(record.path) == record.sha256


@pytest.mark.failure
def test_live_broker_config_is_refused(tmp_path: Path) -> None:
    assert_simulated_only()
    interlock = ExecutionInterlock(ExecutionSafetyConfig())
    assert interlock.mode is ExecutionMode.SIMULATED
    assert_pipeline_refuses_live()

    config = RuntimeConfig(
        environment=Environment.SHADOW,
        initial_equity_usd=500.0,
        broker_profile="exness-standard-cent",
        trade_management_enabled=False,
        execution_safety=ExecutionSafetyConfig(live_broker_enabled=True),
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "live-refuse")),
        books=(
            BookRuntimeConfig(
                book_id="T09_BTC_H4_CENT",
                strategy_id="T09_BTC_H4_CENT",
                symbol="BTCUSD",
                timeframe=Timeframe.H4,
                broker_profile="exness-standard-cent",
            ),
        ),
    )
    with pytest.raises(ExecutionInterlockError, match="LIVE_BROKER"):
        ApexPipeline(config)


@pytest.mark.failure
def test_cli_rejects_missing_data_dir(tmp_path: Path) -> None:
    missing = tmp_path / "missing-data"
    output_dir = tmp_path / "out"
    code = cli_main(
        [
            "--data-dir",
            str(missing),
            "--start-date",
            DEFAULT_START_DATE,
            "--output-dir",
            str(output_dir),
        ]
    )
    assert code == 2
    assert not (output_dir / MANIFEST_FILENAME).exists()


@pytest.mark.failure
def test_cli_and_loader_reject_missing_dataset_files(tmp_path: Path) -> None:
    data_dir = tmp_path / "empty-data"
    data_dir.mkdir()
    output_dir = tmp_path / "out"
    book = _test_book()
    start = parse_utc_date(DEFAULT_START_DATE)
    with pytest.raises(DualRunDataError, match="missing"):
        load_book_bars(
            data_dir,
            book,
            start=start,
            end=start + timedelta(days=2),
        )

    if not LIVE_VENV_PYTHON.is_file():
        pytest.skip("research/live/.venv is required before CLI load checks")

    code = cli_main(
        [
            "--data-dir",
            str(data_dir),
            "--start-date",
            DEFAULT_START_DATE,
            "--end-date",
            "2025-01-08",
            "--output-dir",
            str(output_dir),
            "--books",
            "T09_BTC_H4_CENT",
        ]
    )
    assert code == 2
    assert not (output_dir / PARITY_FILENAME).exists()


@pytest.mark.integration
def test_fixture_dataset_runtime_metrics_and_optional_full_dual_run(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    written = write_synthetic_dataset(data_dir, n_bars=DEFAULT_FIXTURE_BARS)
    assert written[0].suffix == ".csv"
    assert written[0].is_file()

    book = _test_book()
    start = parse_utc_date(DEFAULT_START_DATE)
    loaded = load_book_bars(
        data_dir,
        book,
        start=start,
        end=start + timedelta(days=14),
        warmup_bars=book.warmup_bars,
    )
    runtime_trace = replay_runtime_book(
        book,
        loaded.bars_by_symbol,
        start=start,
        end=loaded.bars_by_symbol["BTCUSD"][-1].timestamp,
        state_dir=tmp_path / "runtime-only",
        initial_equity_usd=500.0,
        warmup_bars=book.warmup_bars,
    )
    cloned = replace(runtime_trace, engine_id=ENGINE_APEXBT)
    live_clone = replace(runtime_trace, engine_id=ENGINE_APEXLIVE)
    metrics = compare_book_traces(runtime_trace, cloned, live_clone)
    assert metrics["status"] == "parity"
    aggregate = aggregate_parity([metrics])
    assert aggregate["status"] == "parity"

    if not LIVE_VENV_PYTHON.is_file():
        pytest.skip(
            "research/live/.venv is absent; runtime-only and metrics checks ran"
        )

    output_dir = tmp_path / "dual-run-out"
    config = DualRunConfig(
        data_dir=str(data_dir),
        start_date=DEFAULT_START_DATE,
        end_date="2025-01-08",
        output_dir=str(output_dir),
        warmup_bars=book.warmup_bars,
        books=("T09_BTC_H4_CENT",),
        initial_equity_usd=500.0,
    )
    result = run_dual_run(config)
    assert Path(str(result["output_dir"])) == output_dir
    for name in REQUIRED_ARTEFACTS:
        path = output_dir / name
        assert path.is_file()
        assert _file_sha256(path) == sha256_file(path)
    manifest = json.loads((output_dir / MANIFEST_FILENAME).read_text(encoding="utf-8"))
    assert manifest["execution_mode"] == "SIMULATED"
    assert manifest["input_files"]
    recorded_hash = manifest["input_files"][0]["sha256"]
    assert recorded_hash == sha256_file(written[0])
    report = (output_dir / REPORT_FILENAME).read_text(encoding="utf-8")
    assert "fabricated 2025 Exness" in report
    parity = json.loads((output_dir / PARITY_FILENAME).read_text(encoding="utf-8"))
    assert "status" in parity
    assert "books_compared" in parity
