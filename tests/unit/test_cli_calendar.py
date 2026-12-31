"""CLI wiring tests for local economic-calendar snapshot options."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from apex.cli.main import build_parser, main
from apex.config.calendar_defaults import default_calendar_snapshot_path
from apex.runtime import load_runtime_config


def _write_runtime_yaml(tmp_path: Path, *, calendar: dict[str, object] | None) -> Path:
    bars_path = tmp_path / "btcusd_h4.jsonl"
    t0 = datetime(2026, 6, 1, 0, 0, tzinfo=UTC)
    with bars_path.open("w", encoding="utf-8") as fh:
        for i in range(8):
            ts = t0 + timedelta(hours=4 * i)
            px = 60_000.0 + i * 10.0
            fh.write(
                json.dumps(
                    {
                        "ts": ts.isoformat(),
                        "open": px,
                        "high": px + 20.0,
                        "low": px - 20.0,
                        "close": px + 5.0,
                        "volume": 10.0,
                    }
                )
                + "\n"
            )
    cfg_data: dict[str, object] = {
        "schema_version": "1.0",
        "environment": "shadow",
        "initial_equity_usd": 500.0,
        "broker_profile": "exness-standard-cent",
        "trade_management_enabled": False,
        "monitoring": {"state_dir": str(tmp_path / "state")},
        "books": [
            {
                "book_id": "T09_BTC_H4_CENT",
                "strategy_id": "T09_BTC_H4_CENT",
                "symbol": "BTCUSD",
                "timeframe": "H4",
                "broker_profile": "exness-standard-cent",
                "priority": 1,
                "slot_risk_pct": 0.005,
                "data_source": "historical",
                "data_path": str(bars_path),
            }
        ],
    }
    if calendar is not None:
        cfg_data["calendar"] = calendar
    cfg_path = tmp_path / "runtime.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg_data), encoding="utf-8")
    return cfg_path


@pytest.mark.unit
def test_cli_parser_exposes_calendar_flags_on_run_shadow_and_replay(
    tmp_path: Path,
) -> None:
    json_snapshot = tmp_path / "calendar.json"
    csv_snapshot = tmp_path / "calendar.csv"
    parser = build_parser()
    shadow = parser.parse_args(
        [
            "run-shadow",
            "--config",
            "runtime.yaml",
            "--calendar-snapshot",
            str(json_snapshot),
            "--calendar-format",
            "json",
            "--calendar-stale-after-seconds",
            "3600",
            "--calendar-fail-safe-mode",
            "TREAT_AS_ACTIVE",
        ]
    )
    assert shadow.calendar_snapshot == json_snapshot
    assert shadow.calendar_format == "json"
    assert shadow.calendar_stale_after_seconds == 3600.0
    assert shadow.calendar_fail_safe_mode == "TREAT_AS_ACTIVE"

    replay = parser.parse_args(
        [
            "replay",
            "--config",
            "runtime.yaml",
            "--from",
            "2026-06-02",
            "--to",
            "2026-06-03",
            "--calendar-snapshot",
            str(csv_snapshot),
            "--calendar-format",
            "csv",
            "--calendar-csv-source-id",
            "test-cli-csv",
            "--calendar-csv-refreshed-at",
            "2026-06-15T10:00:00+00:00",
            "--calendar-fail-safe-mode",
            "RAISE",
        ]
    )
    assert replay.calendar_snapshot == csv_snapshot
    assert replay.calendar_csv_source_id == "test-cli-csv"
    assert replay.calendar_fail_safe_mode == "RAISE"


@pytest.mark.unit
def test_runtime_yaml_calendar_mapping_loads(tmp_path: Path) -> None:
    cfg_path = _write_runtime_yaml(
        tmp_path,
        calendar={
            "snapshot_path": str(tmp_path / "calendar.json"),
            "snapshot_format": "json",
            "stale_after_seconds": 1800,
            "fail_safe_mode": "TREAT_AS_ACTIVE",
        },
    )
    loaded = load_runtime_config(cfg_path)
    assert loaded.trade_management_enabled is False
    assert loaded.calendar.snapshot_path == str(tmp_path / "calendar.json")
    assert loaded.calendar.stale_after_seconds == 1800.0
    assert loaded.calendar.fail_safe_mode == "TREAT_AS_ACTIVE"


@pytest.mark.integration
def test_cli_run_shadow_without_calendar_flags_keeps_defaults(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = _write_runtime_yaml(tmp_path, calendar=None)
    assert main(["run-shadow", "--config", str(cfg_path), "--once"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cycles_run"] == 1
    loaded = load_runtime_config(cfg_path)
    assert loaded.calendar.snapshot_path == str(default_calendar_snapshot_path())
    assert loaded.calendar.stale_after_seconds == 86400.0
    assert loaded.trade_management_enabled is False


@pytest.mark.integration
def test_cli_run_shadow_accepts_calendar_snapshot_override(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    snapshot = tmp_path / "calendar.json"
    snapshot.write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "source_id": "test-cli-snapshot",
                "refreshed_at": "2026-06-01T00:00:00+00:00",
                "events": [],
            }
        ),
        encoding="utf-8",
    )
    cfg_path = _write_runtime_yaml(tmp_path, calendar=None)
    rc = main(
        [
            "run-shadow",
            "--config",
            str(cfg_path),
            "--once",
            "--calendar-snapshot",
            str(snapshot),
            "--calendar-format",
            "json",
            "--calendar-fail-safe-mode",
            "TREAT_AS_ACTIVE",
        ]
    )
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cycles_run"] == 1
    assert out["reconciliation_ok"] is True
