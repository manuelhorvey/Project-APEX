"""Unit and failure-mode tests for apex.config settings and versioned loaders."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from apex.config import (
    SUPPORTED_SCHEMA_VERSION,
    ApexSettings,
    CalendarSettings,
    Environment,
    load_config_file,
)
from apex.config.calendar_defaults import default_calendar_snapshot_path
from apex.domain import ConfigError


@pytest.mark.unit
def test_default_settings_encode_owner_limits_and_safe_defaults() -> None:
    settings = ApexSettings()
    assert settings.schema_version == SUPPORTED_SCHEMA_VERSION
    assert settings.environment is Environment.SHADOW
    assert settings.risk.max_risk_per_trade_pct == 1.0
    assert settings.risk.max_aggregate_risk_pct == 2.0
    assert settings.risk.daily_drawdown_halt_pct == 2.5
    assert settings.risk.rolling_5d_drawdown_halt_pct == 4.0
    assert settings.risk.rolling_20d_drawdown_halt_pct == 6.0
    assert settings.risk.rolling_drawdown_action == "hard"
    assert settings.risk.rolling_drawdown_soft_risk_multiplier == 0.5
    assert settings.risk.min_reward_to_risk == 2.5
    assert settings.execution_safety.live_broker_enabled is False
    assert settings.trade_management_enabled is False
    assert settings.calendar.snapshot_path == str(default_calendar_snapshot_path())
    assert settings.calendar.fail_safe_mode == "TREAT_AS_ACTIVE"
    assert settings.calendar.stale_after_seconds == 86400.0


@pytest.mark.unit
def test_load_yaml_and_json_config_files(tmp_path: Path) -> None:
    yaml_file = tmp_path / "apex.yaml"
    yaml_file.write_text(
        "schema_version: '1.0'\nenvironment: paper_sim\nbroker_profile: exness-pro\n",
        encoding="utf-8",
    )
    loaded_yaml = load_config_file(yaml_file)
    assert loaded_yaml.environment is Environment.PAPER_SIM
    assert loaded_yaml.broker_profile == "exness-pro"

    json_file = tmp_path / "apex.json"
    json_file.write_text(
        json.dumps({"schema_version": "1.0", "environment": "research"}),
        encoding="utf-8",
    )
    loaded_json = load_config_file(json_file)
    assert loaded_json.environment is Environment.RESEARCH


@pytest.mark.unit
def test_default_calendar_settings_use_snapshot_and_fail_safe() -> None:
    settings = ApexSettings()
    assert settings.calendar.snapshot_path == str(default_calendar_snapshot_path())
    assert settings.calendar.fail_safe_mode == "TREAT_AS_ACTIVE"
    assert settings.calendar.stale_after_seconds == 86400.0
    assert settings.trade_management_enabled is False
    assert isinstance(settings.calendar, CalendarSettings)


@pytest.mark.unit
def test_load_yaml_calendar_mapping(tmp_path: Path) -> None:
    yaml_file = tmp_path / "apex-calendar.yaml"
    yaml_file.write_text(
        "schema_version: '1.0'\n"
        "calendar:\n"
        "  snapshot_path: /var/apex/calendar.json\n"
        "  stale_after_seconds: 3600.0\n"
        "  fail_safe_mode: RAISE\n",
        encoding="utf-8",
    )
    loaded = load_config_file(yaml_file)
    assert loaded.calendar.snapshot_path == "/var/apex/calendar.json"
    assert loaded.calendar.stale_after_seconds == 3600.0
    assert loaded.calendar.fail_safe_mode == "RAISE"
    assert loaded.trade_management_enabled is False


@pytest.mark.unit
def test_secrets_loaded_from_env_are_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APEX_MT5_INVESTOR_PASSWORD", "super-secret-value")
    settings = ApexSettings()
    assert settings.mt5_investor_password is not None
    assert "super-secret-value" not in repr(settings)
    assert settings.mt5_investor_password.get_secret_value() == "super-secret-value"


@pytest.mark.failure
def test_load_config_file_rejects_missing_unsupported_and_invalid(
    tmp_path: Path,
) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config_file(tmp_path / "missing.yaml")

    bad_ext = tmp_path / "apex.toml"
    bad_ext.write_text("schema_version = '1.0'", encoding="utf-8")
    with pytest.raises(ConfigError, match="Unsupported config file extension"):
        load_config_file(bad_ext)

    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    with pytest.raises(ConfigError, match="Failed to parse"):
        load_config_file(bad_json)

    not_mapping = tmp_path / "list.yaml"
    not_mapping.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config_file(not_mapping)

    bad_version = tmp_path / "old.yaml"
    bad_version.write_text("schema_version: '0.1'\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Unsupported config schema_version"):
        load_config_file(bad_version)

    bad_field = tmp_path / "invalid_field.yaml"
    bad_field.write_text(
        "schema_version: '1.0'\nunknown_setting: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="Invalid configuration"):
        load_config_file(bad_field)

    unknown_calendar = tmp_path / "unknown_calendar.yaml"
    unknown_calendar.write_text(
        "schema_version: '1.0'\ncalendar:\n  unknown_calendar_key: true\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="Invalid configuration"):
        load_config_file(unknown_calendar)


@pytest.mark.failure
def test_load_config_file_rejects_secrets_in_static_files(tmp_path: Path) -> None:
    secret_file = tmp_path / "leaky.yaml"
    secret_file.write_text(
        "schema_version: '1.0'\nnested:\n  api_key: leaked-in-file\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="forbidden in config files"):
        load_config_file(secret_file)

    calendar_secret = tmp_path / "calendar-api-key.yaml"
    calendar_secret.write_text(
        "schema_version: '1.0'\ncalendar:\n  api_key: leaked-in-file\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="forbidden in config files"):
        load_config_file(calendar_secret)
