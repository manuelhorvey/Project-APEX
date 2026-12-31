"""Pydantic v2 settings and versioned schemas for Project APEX.

Secrets are accepted exclusively from environment variables or the owner's
vault via `SecretStr` and are never persisted in YAML/JSON config files.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from apex.config.calendar_defaults import (
    default_calendar_snapshot_path,
    default_calendar_stale_seconds,
)

__all__ = [
    "SUPPORTED_SCHEMA_VERSION",
    "ApexSettings",
    "CalendarSettings",
    "Environment",
    "ExecutionSafetyConfig",
    "ObservabilityConfig",
    "RiskLimitsConfig",
]

SUPPORTED_SCHEMA_VERSION = "1.0"


class Environment(StrEnum):
    """Runtime environment classification."""

    RESEARCH = "research"
    SHADOW = "shadow"
    PAPER_SIM = "paper_sim"
    DEMO = "demo"


class RiskLimitsConfig(BaseModel):
    """Owner-ratified hard risk limits (see docs/project-charter.md)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_risk_per_trade_pct: float = Field(default=1.0, gt=0.0, le=1.0)
    max_aggregate_risk_pct: float = Field(default=2.0, gt=0.0, le=2.0)
    min_lot_exception_max_risk_pct: float = Field(
        default=3.5, ge=0.0, le=3.5, allow_inf_nan=False
    )
    min_lot_exception_max_concurrent: int = Field(default=1, ge=0, le=1)
    daily_drawdown_halt_pct: float = Field(default=2.5, gt=0.0, le=2.5)
    rolling_5d_drawdown_halt_pct: float = Field(default=4.0, gt=0.0, le=4.0)
    rolling_20d_drawdown_halt_pct: float = Field(default=6.0, gt=0.0, le=6.0)
    rolling_drawdown_action: Literal["hard"] = Field(default="hard")
    rolling_drawdown_soft_risk_multiplier: float = Field(default=0.5, gt=0.0, le=1.0)
    min_reward_to_risk: float = Field(default=2.5, ge=2.5, allow_inf_nan=False)
    max_concurrent_positions: int = Field(default=4, ge=1, le=4)
    daily_reset_hour_utc: int = Field(default=22, ge=0, le=23)
    max_currency_risk_pct: float = Field(default=1.5, gt=0.0, le=25.0)
    max_correlated_risk_pct: float = Field(default=1.5, gt=0.0, le=25.0)
    max_margin_utilization_pct: float = Field(default=50.0, gt=0.0, le=100.0)
    max_effective_leverage: float = Field(default=20.0, gt=0.0, le=2000.0)
    max_clock_skew_seconds: float = Field(default=300.0, ge=0.0)
    require_target_for_rr: bool = Field(default=False)


class ExecutionSafetyConfig(BaseModel):
    """Hard safety interlock settings for order execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    live_broker_enabled: bool = Field(
        default=False,
        description="Must remain False unless owner explicitly authorizes demo/live.",
    )
    owner_authorization_ref: str = Field(
        default="",
        description="Explicit authorization reference (e.g. ADR/PR/owner sign-off).",
    )
    require_read_only_broker_in_shadow: bool = Field(default=True)


class ObservabilityConfig(BaseModel):
    """Structured logging, metrics, and alert settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    log_level: str = Field(default="INFO")
    json_logs: bool = Field(default=True)
    service_name: str = Field(default="apex")


class CalendarSettings(BaseModel):
    """Local economic-calendar snapshot source settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    snapshot_path: str | None = Field(
        default_factory=lambda: str(default_calendar_snapshot_path()),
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
    stale_after_seconds: float = Field(
        default_factory=default_calendar_stale_seconds, gt=0.0, allow_inf_nan=False
    )
    fail_safe_mode: Literal["TREAT_AS_ACTIVE", "RAISE"] = Field(
        default="TREAT_AS_ACTIVE"
    )


class ApexSettings(BaseSettings):
    """Top-level typed runtime configuration for Project APEX."""

    model_config = SettingsConfigDict(
        env_prefix="APEX_",
        env_nested_delimiter="__",
        extra="forbid",
        frozen=True,
    )

    schema_version: str = Field(default=SUPPORTED_SCHEMA_VERSION)
    environment: Environment = Field(default=Environment.SHADOW)
    broker_profile: str = Field(default="exness-standard-cent")
    risk: RiskLimitsConfig = Field(default_factory=RiskLimitsConfig)
    execution_safety: ExecutionSafetyConfig = Field(
        default_factory=ExecutionSafetyConfig
    )
    observability: ObservabilityConfig = Field(default_factory=ObservabilityConfig)
    calendar: CalendarSettings = Field(default_factory=CalendarSettings)
    trade_management_enabled: bool = Field(
        default=False,
        description=(
            "Advanced trade management is disabled by default. Enabling it never "
            "unlocks live execution or bypasses the independent risk authority."
        ),
    )

    # Secrets loaded exclusively from environment / vault (never config files).
    mt5_investor_password: SecretStr | None = Field(default=None)
    mt5_trading_password: SecretStr | None = Field(default=None)
