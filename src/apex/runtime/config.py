"""Versioned YAML/JSON runtime configuration schema for the APEX pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apex.config import (
    SUPPORTED_SCHEMA_VERSION,
    Environment,
    ExecutionSafetyConfig,
    RiskLimitsConfig,
)
from apex.domain import ConfigError, Timeframe

__all__ = [
    "BookRuntimeConfig",
    "CalendarRuntimeConfig",
    "MonitoringRuntimeConfig",
    "RiskRuntimeConfig",
    "RuntimeConfig",
    "SimulationRuntimeConfig",
    "load_runtime_config",
]

_FORBIDDEN_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "mt5_investor_password",
        "mt5_trading_password",
        "password",
        "api_key",
        "api_secret",
        "secret",
        "token",
    }
)


class BookRuntimeConfig(BaseModel):
    """Configuration for one strategy book in the runtime pipeline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    book_id: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    timeframe: Timeframe
    broker_profile: str = Field(default="exness-standard-cent")
    priority: int = Field(default=1, ge=1)
    slot_risk_pct: float = Field(default=0.005, gt=0.0, le=0.01)
    data_source: Literal["historical", "binance", "mt5"] = Field(default="historical")
    data_path: str | None = Field(default=None)
    fx_symbol: str | None = Field(default=None)
    fx_to_usd: float = Field(default=1.0, gt=0.0)


class RiskRuntimeConfig(BaseModel):
    """Independent risk authority wiring configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["in_process", "ipc"] = Field(default="in_process")
    ipc_socket_path: str | None = Field(default=None)
    authority_id: str = Field(default="apex-risk-authority-v1", min_length=1)
    limits: RiskLimitsConfig = Field(default_factory=RiskLimitsConfig)
    enforce_wall_clock: bool = Field(default=False)
    include_costs_in_risk_budget: bool = Field(default=True)


class SimulationRuntimeConfig(BaseModel):
    """Execution simulator settings for shadow and paper-sim environments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    seed: int = Field(default=42)
    base_latency_ms: float = Field(default=50.0, ge=0.0)
    enforce_market_hours: bool = Field(default=True)
    price_basis: Literal["BID", "ASK", "MID"] = Field(default="BID")
    spread_stress_mult: float = Field(default=1.0, gt=0.0)
    reject_rate: float = Field(default=0.0, ge=0.0, le=1.0)


class MonitoringRuntimeConfig(BaseModel):
    """Ledger, anchoring, heartbeat, and drift monitoring configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    state_dir: str = Field(min_length=1)
    anchor_dir: str | None = Field(default=None)
    forecast_bands_path: str | None = Field(default=None)
    heartbeat_filename: str = Field(default="heartbeat.json", min_length=1)


class CalendarRuntimeConfig(BaseModel):
    """Local economic-calendar snapshot source for the runtime pipeline.

    `snapshot_path` of None (or blank) means no calendar source is configured.
    CSV snapshots require caller-supplied `csv_source_id` and
    `csv_refreshed_at`; those values are never invented.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    snapshot_path: str | None = Field(
        default=None,
        description=(
            "Local JSON or CSV economic-calendar snapshot path. "
            "None means no calendar source is configured."
        ),
    )
    snapshot_format: Literal["auto", "json", "csv"] = Field(default="auto")
    csv_source_id: str | None = Field(
        default=None,
        description="Required when loading a CSV snapshot. Never invented.",
    )
    csv_refreshed_at: str | None = Field(
        default=None,
        description=(
            "Caller-supplied timezone-aware ISO-8601 refresh timestamp for CSV "
            "snapshots. Never invented."
        ),
    )
    stale_after_seconds: float = Field(default=21600.0, gt=0.0)
    fail_safe_mode: Literal["TREAT_AS_ACTIVE", "RAISE"] = Field(
        default="TREAT_AS_ACTIVE"
    )


class RuntimeConfig(BaseModel):
    """Top-level config-driven specification for `ApexPipeline`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(default=SUPPORTED_SCHEMA_VERSION)
    environment: Environment = Field(default=Environment.SHADOW)
    initial_equity_usd: float = Field(default=500.0, gt=0.0)
    broker_profile: str = Field(default="exness-standard-cent")
    broker_profiles_dir: str | None = Field(default=None)
    max_concurrent_positions: int = Field(default=4, ge=1)
    challengers_enabled: bool = Field(default=True)
    trade_management_enabled: bool = Field(
        default=False,
        description=(
            "Wire apex.trade_management into ApexPipeline. Defaults to False so "
            "shadow/replay behaviour stays identical until explicitly enabled."
        ),
    )
    calendar: CalendarRuntimeConfig = Field(default_factory=CalendarRuntimeConfig)
    execution_safety: ExecutionSafetyConfig = Field(
        default_factory=ExecutionSafetyConfig
    )
    risk: RiskRuntimeConfig = Field(default_factory=RiskRuntimeConfig)
    simulation: SimulationRuntimeConfig = Field(default_factory=SimulationRuntimeConfig)
    monitoring: MonitoringRuntimeConfig
    books: tuple[BookRuntimeConfig, ...] = Field(min_length=1)


def _check_no_secrets(payload: object, prefix: str = "") -> None:
    if isinstance(payload, dict):
        for k, v in payload.items():
            key_str = str(k)
            lowered = key_str.lower()
            full_key = f"{prefix}.{key_str}" if prefix else key_str
            if lowered in _FORBIDDEN_SECRET_KEYS:
                msg = (
                    f"Secret key {full_key!r} is forbidden in runtime config files; "
                    "pass secrets exclusively via environment / vault."
                )
                raise ConfigError(msg)
            _check_no_secrets(v, full_key)
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            _check_no_secrets(item, f"{prefix}[{idx}]")


def load_runtime_config(path: Path) -> RuntimeConfig:
    """Load and strictly validate a YAML/JSON `RuntimeConfig` file."""
    if not path.exists():
        msg = f"Runtime config file not found: {path}"
        raise ConfigError(msg)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        msg = f"Failed to parse runtime config {path}: {exc}"
        raise ConfigError(msg) from exc
    if not isinstance(raw, dict):
        msg = f"Runtime config {path} must contain a mapping at the top level"
        raise ConfigError(msg)
    _check_no_secrets(raw)
    try:
        cfg = RuntimeConfig.model_validate(raw)
    except ValidationError as exc:
        msg = f"Invalid runtime config {path}: {exc}"
        raise ConfigError(msg) from exc
    if cfg.schema_version != SUPPORTED_SCHEMA_VERSION:
        msg = (
            f"Unsupported runtime schema_version {cfg.schema_version!r}; "
            f"expected {SUPPORTED_SCHEMA_VERSION!r}"
        )
        raise ConfigError(msg)
    return cfg
