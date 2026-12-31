"""Charter risk limits are hard ceilings; configuration may only tighten them."""

from __future__ import annotations

import json
import warnings
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError
from pydantic_settings import SettingsError

from apex.brokers import BrokerProfile
from apex.config import (
    SUPPORTED_SCHEMA_VERSION,
    ApexSettings,
    RiskLimitsConfig,
    load_config_file,
)
from apex.domain import ConfigError
from apex.risk import FileKillSwitch, IndependentRiskAuthority
from apex.runtime.config import load_runtime_config

LOOSER: list[tuple[str, object]] = [
    ("max_risk_per_trade_pct", 1.01),
    ("max_aggregate_risk_pct", 2.01),
    ("max_concurrent_positions", 5),
    ("min_reward_to_risk", 2.49),
    ("daily_drawdown_halt_pct", 2.51),
    ("rolling_5d_drawdown_halt_pct", 4.01),
    ("rolling_20d_drawdown_halt_pct", 6.01),
    ("rolling_drawdown_action", "soft"),
    ("rolling_drawdown_action", "off"),
    ("min_lot_exception_max_risk_pct", 3.51),
    ("min_lot_exception_max_concurrent", 2),
]

BOUNDARIES: dict[str, object] = {
    "max_risk_per_trade_pct": 1.0,
    "max_aggregate_risk_pct": 2.0,
    "max_concurrent_positions": 4,
    "min_reward_to_risk": 2.5,
    "daily_drawdown_halt_pct": 2.5,
    "rolling_5d_drawdown_halt_pct": 4.0,
    "rolling_20d_drawdown_halt_pct": 6.0,
    "rolling_drawdown_action": "hard",
    "min_lot_exception_max_risk_pct": 3.5,
    "min_lot_exception_max_concurrent": 1,
}

TIGHTER: dict[str, object] = {
    "max_risk_per_trade_pct": 0.5,
    "max_aggregate_risk_pct": 1.0,
    "max_concurrent_positions": 2,
    "min_reward_to_risk": 3.0,
    "daily_drawdown_halt_pct": 1.5,
    "rolling_5d_drawdown_halt_pct": 3.0,
    "rolling_20d_drawdown_halt_pct": 5.0,
    "rolling_drawdown_action": "hard",
    "min_lot_exception_max_risk_pct": 2.5,
    "min_lot_exception_max_concurrent": 0,
}


def _write(path: Path, payload: dict[str, Any]) -> Path:
    text = (
        json.dumps(payload)
        if path.suffix == ".json"
        else yaml.safe_dump(payload, sort_keys=False)
    )
    path.write_text(text, encoding="utf-8")
    return path


def _runtime(tmp_path: Path, limits: dict[str, object], **extra: object) -> Path:
    payload: dict[str, Any] = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "shadow_profile": "ten_book_erc_cent_500",
        "monitoring": {"state_dir": str(tmp_path / "state")},
        "risk": {"limits": limits},
    }
    payload.update(extra)
    return _write(tmp_path / "runtime.yaml", payload)


def _authority(tmp_path: Path, limits: RiskLimitsConfig) -> IndependentRiskAuthority:
    profile = BrokerProfile(
        profile_id="test",
        broker_name="Exness",
        account_type="cent",
        account_currency="USD",
        leverage=100,
        symbols={},
    )
    return IndependentRiskAuthority(
        limits=limits,
        broker_profile=profile,
        kill_switch=FileKillSwitch(tmp_path / "ks.json"),
    )


@pytest.mark.unit
@pytest.mark.parametrize(("field", "value"), LOOSER)
def test_risk_limits_reject_loosening(
    field: str, value: object, tmp_path: Path
) -> None:
    with pytest.raises(ValidationError, match=field):
        RiskLimitsConfig.model_validate({field: value})


@pytest.mark.unit
@pytest.mark.parametrize("suffix", [".yaml", ".json"])
@pytest.mark.parametrize(("field", "value"), LOOSER)
def test_settings_files_reject_loosening(
    field: str, value: object, suffix: str, tmp_path: Path
) -> None:
    path = _write(
        tmp_path / f"settings{suffix}",
        {"schema_version": SUPPORTED_SCHEMA_VERSION, "risk": {field: value}},
    )
    with pytest.raises(ConfigError, match=field):
        load_config_file(path)


@pytest.mark.unit
@pytest.mark.parametrize(
    "profile", ["ten_book_erc_cent_500", "eight_book_static_invvol_1pct"]
)
@pytest.mark.parametrize(("field", "value"), LOOSER)
def test_runtime_profiles_reject_loosening(
    field: str, value: object, profile: str, tmp_path: Path
) -> None:
    path = _runtime(tmp_path, {field: value}, shadow_profile=profile)
    with pytest.raises(ConfigError, match=field):
        load_runtime_config(path)


@pytest.mark.unit
@pytest.mark.parametrize(("field", "value"), LOOSER)
def test_environment_settings_reject_loosening(
    field: str, value: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(f"APEX_RISK__{field.upper()}", str(value))
    with pytest.raises((ValidationError, SettingsError)):
        ApexSettings()


@pytest.mark.unit
def test_pr39_settings_are_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        RiskLimitsConfig.model_validate(
            {
                "rolling_5d_drawdown_halt_pct": 6.0,
                "rolling_20d_drawdown_halt_pct": 8.0,
                "rolling_drawdown_action": "soft",
            }
        )
    fields = {str(err["loc"][0]) for err in exc.value.errors()}
    assert fields == {
        "rolling_5d_drawdown_halt_pct",
        "rolling_20d_drawdown_halt_pct",
        "rolling_drawdown_action",
    }


@pytest.mark.unit
@pytest.mark.parametrize("values", [BOUNDARIES, TIGHTER])
def test_boundary_and_tighter_limits_are_allowed(
    values: dict[str, object], tmp_path: Path
) -> None:
    limits = RiskLimitsConfig.model_validate(values)
    for field, value in values.items():
        assert getattr(limits, field) == value

    settings_path = _write(
        tmp_path / "settings.yaml",
        {"schema_version": SUPPORTED_SCHEMA_VERSION, "risk": values},
    )
    assert load_config_file(settings_path).risk == limits

    runtime = load_runtime_config(
        _runtime(
            tmp_path,
            values,
            max_concurrent_positions=values["max_concurrent_positions"],
        )
    )
    assert runtime.risk.limits == limits
    assert runtime.max_concurrent_positions == values["max_concurrent_positions"]
    _authority(tmp_path, limits)


@pytest.mark.unit
def test_environment_settings_allow_tightening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APEX_RISK__MAX_RISK_PER_TRADE_PCT", "0.5")
    monkeypatch.setenv("APEX_RISK__MIN_REWARD_TO_RISK", "3.0")
    settings = ApexSettings()
    assert settings.risk.max_risk_per_trade_pct == 0.5
    assert settings.risk.min_reward_to_risk == 3.0
    assert settings.risk.rolling_drawdown_action == "hard"


@pytest.mark.unit
@pytest.mark.parametrize(
    "profile", ["ten_book_erc_cent_500", "eight_book_static_invvol_1pct"]
)
def test_shadow_profiles_default_to_charter_limits(
    profile: str, tmp_path: Path
) -> None:
    cfg = load_runtime_config(_runtime(tmp_path, {}, shadow_profile=profile))
    for field, value in BOUNDARIES.items():
        assert getattr(cfg.risk.limits, field) == value
    assert cfg.max_concurrent_positions == 4


@pytest.mark.unit
def test_runtime_top_level_concurrency_cap(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="max_concurrent_positions"):
        load_runtime_config(_runtime(tmp_path, {}, max_concurrent_positions=5))
    for allowed in (1, 4):
        cfg = load_runtime_config(
            _runtime(tmp_path, {}, max_concurrent_positions=allowed)
        )
        assert cfg.max_concurrent_positions == allowed


@pytest.mark.unit
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_reward_to_risk_is_rejected(value: float) -> None:
    with pytest.raises(ValidationError, match="min_reward_to_risk"):
        RiskLimitsConfig(min_reward_to_risk=value)


@pytest.mark.unit
@pytest.mark.parametrize(("field", "value"), LOOSER)
def test_authority_rejects_unvalidated_loosened_limits(
    field: str, value: object, tmp_path: Path
) -> None:
    bypassed = RiskLimitsConfig().model_copy(update={field: value})
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with pytest.raises(ValidationError, match=field):
            _authority(tmp_path, bypassed)
