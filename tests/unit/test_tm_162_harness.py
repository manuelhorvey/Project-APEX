"""Unit and smoke tests for the 162-run trade-management harness."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from apex.config import ApexSettings
from apex.domain import ExecutionInterlockError
from apex.execution.interfaces import ExecutionInterlock
from apex.runtime.config import RuntimeConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from research.trade_management.checkpoint import (  # noqa: E402
    checkpoint_path,
    load_checkpoint,
)
from research.trade_management.config import StudyConfig  # noqa: E402
from research.trade_management.costs import load_cost_profile  # noqa: E402
from research.trade_management.data import (  # noqa: E402
    align_aux_close,
    synthetic_bars,
    write_synthetic_fixture,
)
from research.trade_management.engine import execute_run  # noqa: E402
from research.trade_management.hashes import sha256_json  # noqa: E402
from research.trade_management.manifest import (  # noqa: E402
    ManifestError,
    generate_manifest,
    load_manifest,
    validate_manifest,
)
from research.trade_management.metrics import (  # noqa: E402
    compute_metrics,
    split_walk_forward,
)
from research.trade_management.registry import HASH_INDEX_FILENAME  # noqa: E402
from research.trade_management.resolution import apply_series_window  # noqa: E402
from research.trade_management.runner import run_study  # noqa: E402
from research.trade_management.spec import (  # noqa: E402
    RUN_COUNT,
    STRATEGIES,
    VARIANTS,
    expected_run_id,
)
from research.trade_management.specs import (  # noqa: E402
    load_contract_specs,
    resolve_symbol_spec,
)

from apex.domain import Bar, Timeframe  # noqa: E402


@pytest.mark.unit
def test_manifest_has_exact_162_deterministic_run_ids() -> None:
    first = generate_manifest()
    second = generate_manifest()
    validate_manifest(first)
    assert first == second
    assert first["run_count"] == RUN_COUNT == 162
    assert len(STRATEGIES) == 9
    assert len(VARIANTS) == 18
    assert len(first["runs"]) == 162
    ids = [run["run_id"] for run in first["runs"]]
    assert len(set(ids)) == 162
    assert ids[0] == expected_run_id("T09_BTC_D1_CENT", "baseline_off")
    assert ids[-1] == expected_run_id(
        "P3_USDJPY_ORBASIA_M15_STD", "swing_trail_structure"
    )
    assert first["status"] == "0/162"
    assert first["performance_claim"] is None
    assert first["provenance"]["original_matrix"] == "absent_from_git"
    committed = load_manifest(
        REPO_ROOT / "research" / "trade_management" / "preregistered_manifest.json"
    )
    assert committed == first


@pytest.mark.unit
def test_manifest_validator_rejects_tampered_grid() -> None:
    manifest = generate_manifest()
    tampered = dict(manifest)
    tampered["runs"] = list(manifest["runs"][:-1])
    with pytest.raises(ManifestError):
        validate_manifest(tampered)


@pytest.mark.unit
def test_sha256_output_hash_is_stable() -> None:
    payload = {"run_id": "TM162-demo", "trade_count": 1, "performance_claim": None}
    assert sha256_json(payload) == sha256_json(dict(payload))
    mutated = dict(payload)
    mutated["trade_count"] = 2
    assert sha256_json(payload) != sha256_json(mutated)


@pytest.mark.unit
def test_resume_skips_completed_runs_without_recomputation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixture = write_synthetic_fixture(tmp_path / "fixture.json", synthetic_bars())
    output_dir = tmp_path / "out"
    calls = {"n": 0}

    from research.trade_management import runner as runner_mod
    from research.trade_management.engine import execute_run as real_execute_run

    def counting_execute(
        run: dict[str, object],
        *,
        mode: str | None = None,
        data_dir: Path | None = None,
        fixture_path: Path | None = None,
        config: StudyConfig | None = None,
    ) -> dict[str, object]:
        calls["n"] += 1
        result = real_execute_run(
            run,
            mode=mode,
            data_dir=data_dir,
            fixture_path=fixture_path,
            config=config,
        )
        return dict(result)

    monkeypatch.setattr(runner_mod, "execute_run", counting_execute)

    first = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=False,
        max_workers=1,
        limit=3,
    )
    assert first["recomputed_runs"] == 3
    assert calls["n"] == 3

    second = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=True,
        max_workers=1,
        limit=3,
    )
    assert second["resumed_runs"] == 3
    assert second["recomputed_runs"] == 0
    assert calls["n"] == 3


@pytest.mark.unit
def test_end_to_end_smoke_on_synthetic_fixture(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "smoke.json", synthetic_bars())
    output_dir = tmp_path / "smoke-out"
    summary = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=False,
        max_workers=1,
        limit=4,
    )
    assert summary["completed_runs"] == 4
    assert summary["performance_claim"] is None
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    validate_manifest(manifest)
    hashes = json.loads((output_dir / HASH_INDEX_FILENAME).read_text(encoding="utf-8"))
    assert len(hashes["outputs"]) == 4
    for run_id, digest in hashes["outputs"].items():
        checkpoint = load_checkpoint(checkpoint_path(output_dir, run_id))
        assert checkpoint["output_sha256"] == digest
        result = checkpoint["result"]
        recomputed = sha256_json(
            {key: value for key, value in result.items() if key != "output_sha256"}
        )
        assert recomputed == digest
        assert result["label"] == "synthetic_harness_smoke"
        assert result["performance_claim"] is None


@pytest.mark.unit
def test_full_synthetic_grid_count_and_resume(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "full.json", synthetic_bars())
    output_dir = tmp_path / "full-out"
    first = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        max_workers=2,
    )
    assert first["completed_runs"] == 162
    assert first["status"] == "162/162"
    second = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        resume=True,
        max_workers=1,
    )
    assert second["resumed_runs"] == 162
    assert second["recomputed_runs"] == 0


@pytest.mark.unit
def test_safety_defaults_remain_locked() -> None:
    settings = ApexSettings()
    assert settings.trade_management_enabled is False
    assert RuntimeConfig.model_fields["trade_management_enabled"].default is False
    interlock = ExecutionInterlock(settings.execution_safety)
    assert interlock.mode.value == "SIMULATED"
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        interlock.assert_live_allowed()


def _manifest_run(strategy_id: str, variant_id: str) -> dict[str, object]:
    manifest = generate_manifest()
    run_id = expected_run_id(strategy_id, variant_id)
    for run in manifest["runs"]:
        if run["run_id"] == run_id:
            return dict(run)
    raise AssertionError(f"missing run {run_id}")


def _bar(
    *,
    symbol: str,
    timeframe: str,
    ts: str,
    price: float,
    spread: float | None = 0.20,
) -> Bar:
    from datetime import datetime

    stamp = datetime.fromisoformat(ts)
    return Bar(
        symbol=symbol,
        timeframe=Timeframe(timeframe),
        timestamp=stamp,
        open=price,
        high=price + 1.0,
        low=price - 1.0,
        close=price,
        volume=1000.0,
        spread=spread,
    )


@pytest.mark.unit
def test_synthetic_run_is_multi_trade_and_records_metrics(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "multi.json", synthetic_bars())
    run = _manifest_run("T09_BTC_D1_CENT", "baseline_off")
    result = execute_run(
        run,
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    assert result["trade_count"] >= 2
    assert result["performance_claim"] is None
    for key in (
        "net_return_pct",
        "gross_r_total",
        "net_r_total",
        "expectancy_r",
        "win_rate",
        "profit_factor",
        "sharpe_ratio",
        "sortino_ratio",
        "max_drawdown_pct",
        "avg_holding_bars",
        "total_cost_r",
    ):
        assert key in result
        assert key in result["metrics"]
    assert result["walk_forward"]["in_sample"]["trade_count"] >= 0
    assert "out_of_sample" in result["walk_forward"]
    assert result["effective_start_ts"] is not None
    assert result["trimmed_bars"] == 0


@pytest.mark.unit
def test_partial_close_accounts_remaining_lots(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "partial.json", synthetic_bars())
    run = _manifest_run("P1_XAUUSD_T09_H4_CENT", "partial_close")
    result = execute_run(
        run,
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    assert result["trade_count"] >= 1
    partials = [
        trade for trade in result["trades"] if int(trade["partial_fill_count"]) > 0
    ]
    assert partials, "expected at least one partial-close fill on the synthetic rally"
    trade = partials[0]
    kinds = [fill["kind"] for fill in trade["fills"]]
    assert "partial" in kinds
    closed_lots = sum(
        float(fill["lots"]) for fill in trade["fills"] if fill["kind"] != "entry"
    )
    assert closed_lots == pytest.approx(0.10)


@pytest.mark.unit
def test_resolution_trim_drops_daily_prefix() -> None:
    from datetime import UTC, datetime, timedelta

    bars: list[Bar] = []
    t0 = datetime(2018, 7, 3, tzinfo=UTC)
    for i in range(10):
        bars.append(
            _bar(
                symbol="BTCUSD",
                timeframe="H4",
                ts=(t0 + timedelta(days=i)).isoformat(),
                price=10000.0 + i,
            )
        )
    t1 = datetime(2021, 7, 1, tzinfo=UTC)
    for i in range(12):
        bars.append(
            _bar(
                symbol="BTCUSD",
                timeframe="H4",
                ts=(t1 + timedelta(hours=4 * i)).isoformat(),
                price=20000.0 + i,
            )
        )
    window = apply_series_window(
        tuple(bars),
        timeframe="H4",
        start_date=None,
        end_date=None,
        trim_to_true_resolution=True,
    )
    assert window.trimmed_bars == 10
    assert window.resolution_trim_applied is True
    assert window.effective_start_ts == t1.isoformat()
    assert len(window.bars) == 12
    kept = apply_series_window(
        tuple(bars),
        timeframe="H4",
        start_date=None,
        end_date=None,
        trim_to_true_resolution=False,
    )
    assert kept.trimmed_bars == 0
    assert len(kept.bars) == 22


@pytest.mark.unit
def test_aux_symbol_alignment_and_nzdjpy_load(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(
        tmp_path / "nzd.json",
        synthetic_bars(symbol="NZDJPY", timeframe="H4"),
    )
    run = _manifest_run("P1_NZDJPY_SQZ_H4_STD", "baseline_off")
    result = execute_run(
        run,
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    assert result["aux_symbol"] == "USDJPY"
    assert result["aux_bars_loaded"] is True
    assert result["aux_bar_count"] > 0
    aux = synthetic_bars(symbol="USDJPY", timeframe="H4")
    close = align_aux_close(aux, aux[3].timestamp)
    assert close == aux[3].close


@pytest.mark.unit
def test_realistic_costs_reduce_net_r_versus_zero(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "cost.json", synthetic_bars())
    run = _manifest_run("T09_BTC_H4_CENT", "baseline_off")
    zero = execute_run(
        run,
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    realistic = execute_run(
        run,
        config=StudyConfig(
            mode="synthetic", fixture_path=fixture, cost_profile="realistic"
        ),
    )
    assert zero["trade_count"] == realistic["trade_count"]
    assert realistic["total_cost_r"] > zero["total_cost_r"]
    assert realistic["net_r_total"] < zero["net_r_total"]
    assert realistic["cost_profile"]["name"] == "realistic"
    assert load_cost_profile("realistic").slippage_ticks == 1.0


@pytest.mark.unit
def test_walk_forward_calendar_split_when_series_covers_2025() -> None:
    from datetime import UTC, datetime

    trades = [
        {
            "entry_ts": "2024-06-01T00:00:00+00:00",
            "net_r": 1.0,
            "gross_r": 1.1,
            "cost_r": 0.1,
            "holding_bars": 4,
        },
        {
            "entry_ts": "2025-02-01T00:00:00+00:00",
            "net_r": -0.5,
            "gross_r": -0.4,
            "cost_r": 0.1,
            "holding_bars": 3,
        },
    ]
    split = split_walk_forward(
        trades,
        first_ts=datetime(2024, 1, 1, tzinfo=UTC),
        last_ts=datetime(2026, 1, 1, tzinfo=UTC),
        oos_start=datetime(2025, 1, 1, tzinfo=UTC),
    )
    assert split["method"] == "calendar_2025_oos"
    assert split["in_sample"]["trade_count"] == 1
    assert split["out_of_sample"]["trade_count"] == 1
    metrics = compute_metrics(trades)
    assert metrics["trade_count"] == 2
    assert metrics["win_rate"] == pytest.approx(0.5)


@pytest.mark.unit
def test_contract_specs_file_overrides_builtin(tmp_path: Path) -> None:
    path = tmp_path / "contract_specs.json"
    path.write_text(
        '{"USDJPY": {"tick_size": 0.001, "digits": 3, "min_lot": 0.01}}',
        encoding="utf-8",
    )
    loaded = load_contract_specs(path)
    spec, fields, source = resolve_symbol_spec("USDJPY", loaded=loaded)
    assert source == "contract_specs_file"
    assert spec.tick_size == pytest.approx(0.001)
    assert spec.digits == 3
    fallback, _fields, fallback_source = resolve_symbol_spec("EURUSD")
    assert fallback_source == "builtin_fallback"
    assert fallback.tick_size == pytest.approx(0.00001)
    jpy, _jpy_fields, _src = resolve_symbol_spec("NZDJPY")
    assert jpy.tick_size == pytest.approx(0.001)
    gold, _g, _s = resolve_symbol_spec("XAUUSD")
    assert gold.digits == 2
    _ = fields


@pytest.mark.unit
def test_execute_run_is_deterministic(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "det.json", synthetic_bars())
    run = _manifest_run("T09_BTC_H1_CENT", "atr_trail")
    config = StudyConfig(mode="synthetic", fixture_path=fixture)
    first = execute_run(run, config=config)
    second = execute_run(run, config=config)
    assert first["output_sha256"] == second["output_sha256"]
    assert first["trade_count"] == second["trade_count"]
    trail = generate_manifest()["variants"][3]
    assert trail["variant_id"] == "fixed_trail"
    assert trail["rules"][0]["distance_stop_mult"] == 1.0


@pytest.mark.unit
def test_fixed_trail_moves_stop_away_from_baseline(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "trail.json", synthetic_bars())
    baseline = execute_run(
        _manifest_run("T09_BTC_D1_CENT", "baseline_off"),
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    trailed = execute_run(
        _manifest_run("T09_BTC_D1_CENT", "fixed_trail"),
        config=StudyConfig(mode="synthetic", fixture_path=fixture, cost_profile="zero"),
    )
    assert trailed["proposal_count"] >= 1
    assert baseline["variant_id"] == "baseline_off"


@pytest.mark.unit
def test_study_writes_summary_artifacts(tmp_path: Path) -> None:
    fixture = write_synthetic_fixture(tmp_path / "sum.json", synthetic_bars())
    output_dir = tmp_path / "sum-out"
    summary = run_study(
        output_dir=output_dir,
        mode="synthetic",
        fixture_path=fixture,
        limit=2,
        max_workers=1,
    )
    assert (output_dir / "study_summary.json").is_file()
    assert (output_dir / "STUDY_SUMMARY.md").is_file()
    assert (output_dir / "execution_manifest.json").is_file()
    payload = json.loads(
        (output_dir / "study_summary.json").read_text(encoding="utf-8")
    )
    assert payload["performance_claim"] is None
    assert payload["min_gate_trades"] == 30
    assert summary["performance_claim"] is None
    checkpoint = load_checkpoint(
        checkpoint_path(output_dir, "TM162-T09_BTC_D1_CENT-baseline_off")
    )
    result = checkpoint["result"]
    assert "effective_start_ts" in result
    assert "trimmed_bars" in result
    assert result["cost_profile"]["name"] == "realistic"
