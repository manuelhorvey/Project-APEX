"""Versioned YAML/JSON runtime configuration schema for the APEX pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from apex.config import (
    SUPPORTED_SCHEMA_VERSION,
    Environment,
    ExecutionSafetyConfig,
    RiskLimitsConfig,
)
from apex.config.calendar_defaults import (
    default_calendar_snapshot_path,
    default_calendar_stale_seconds,
)
from apex.domain import ConfigError, Timeframe

__all__ = [
    "BookRuntimeConfig",
    "CalendarRuntimeConfig",
    "DemoExecutionRuntimeConfig",
    "MT5FeedRuntimeConfig",
    "MonitoringRuntimeConfig",
    "PortfolioSizingRuntimeConfig",
    "PreTradeHygieneRuntimeConfig",
    "RegimeRuntimeConfig",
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
    horizon: Literal["SWING", "INTRADAY", "SCALPING"] | None = Field(default=None)

    @property
    def resolved_horizon(self) -> str:
        """Return explicit horizon or infer canonical TradingHorizon from timeframe."""
        if self.horizon is not None:
            return self.horizon
        if self.timeframe in (Timeframe.D1, Timeframe.H4, Timeframe.H1):
            return "SWING"
        return "INTRADAY"


class RiskRuntimeConfig(BaseModel):
    """Independent risk authority wiring configuration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["in_process", "ipc"] = Field(default="in_process")
    ipc_socket_path: str | None = Field(default=None)
    authority_id: str = Field(default="apex-risk-authority-v1", min_length=1)
    limits: RiskLimitsConfig = Field(default_factory=RiskLimitsConfig)
    enforce_wall_clock: bool = Field(default=False)
    include_costs_in_risk_budget: bool = Field(default=True)
    max_decision_age_seconds: float = Field(
        default=300.0,
        gt=0.0,
        le=3600.0,
        allow_inf_nan=False,
        description=(
            "Maximum age of an approved risk decision accepted by the OMS "
            "verifier. Decision expiry is always enforced; it cannot be disabled."
        ),
    )


class DemoExecutionRuntimeConfig(BaseModel):
    """MT5 DEMO write-bridge, audit, protection and alerting settings.

    Only consulted when RuntimeConfig.broker_mode == "demo". Paper/shadow
    (broker_mode == "simulated") remains the default.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    bridge_host: str = Field(default="127.0.0.1", min_length=1)
    bridge_port: int = Field(default=18813, ge=1, le=65535)
    allowed_logins: tuple[int, ...] = Field(default=())
    magic_number: int = Field(default=20261231, ge=1)
    deviation_points: int = Field(default=20, ge=0)
    audit_log_filename: str = Field(default="order_audit.jsonl", min_length=1)
    status_filename: str = Field(default="status.json", min_length=1)
    alerts_filename: str = Field(default="alerts.jsonl", min_length=1)
    max_replace_attempts: int = Field(default=2, ge=0, le=5)
    verification_timeout_seconds: float = Field(
        default=10.0, gt=0.0, le=120.0, allow_inf_nan=False
    )
    scalping_evidence_registry_path: str | None = Field(default=None)
    foreign_positions: Literal["count_toward_limits", "exclude_from_limits"] = Field(
        default="count_toward_limits",
        description=(
            "How broker positions APEX did not open (no 'apex:' comment and no "
            "known APEX strategy id) are treated in demo mode. "
            "'count_toward_limits' (default) keeps the legacy behaviour. "
            "'exclude_from_limits' leaves foreign positions out of APEX's "
            "concurrent-position, per-symbol, opposite-side and aggregate "
            "open-risk limits; a foreign position with a valid broker SL is "
            "reported as INFO FOREIGN_POSITION_PROTECTED instead of a CRITICAL "
            "ghost, while a foreign position without an SL stays a CRITICAL "
            "UNPROTECTED_POSITION halt. APEX never modifies or closes foreign "
            "positions in this mode. Account-level drawdown breakers are "
            "unchanged."
        ),
    )

    foreign_unprotected_action: Literal["halt", "warn"] = Field(
        default="halt",
        description=(
            "What demo mode does when a foreign (manual, non-APEX) position has "
            "no broker SL while demo_execution.foreign_positions is "
            "'exclude_from_limits'. 'halt' (default) keeps the CRITICAL "
            "UNPROTECTED_POSITION halt, also checked before entries. 'warn' "
            "records a WARNING FOREIGN_POSITION_UNPROTECTED finding instead: it "
            "is logged, written to alerts.jsonl at WARNING severity and listed "
            "in status.json, and it neither halts nor blocks entries. APEX's own "
            "positions without an SL still halt and follow the ADR-0007 "
            "emergency re-protect/flatten logic in both settings. Has no effect "
            "when foreign_positions is 'count_toward_limits'."
        ),
    )

    @model_validator(mode="after")
    def _refuse_readonly_bridge_port(self) -> DemoExecutionRuntimeConfig:
        if self.bridge_port == 18812:
            msg = (
                "demo_execution.bridge_port cannot be 18812 "
                "(reserved for the read-only shadow data bridge)"
            )
            raise ValueError(msg)
        return self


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

    RuntimeConfig fills an omitted snapshot path with the shared default.
    Set enabled=false only to disable the calendar explicitly.
    CSV snapshots require caller-supplied csv_source_id and csv_refreshed_at;
    those values are never invented.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = Field(default=True)
    implicit_default: bool = Field(
        default=False,
        description="Set by RuntimeConfig when it selected the default snapshot.",
    )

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
    stale_after_seconds: float = Field(
        default_factory=default_calendar_stale_seconds, gt=0.0, allow_inf_nan=False
    )
    fail_safe_mode: Literal["TREAT_AS_ACTIVE", "RAISE"] = Field(
        default="TREAT_AS_ACTIVE"
    )
    high_pre_minutes: float = Field(default=30.0, ge=0.0)
    high_post_minutes: float = Field(default=30.0, ge=0.0)
    nfp_pre_minutes: float = Field(default=30.0, ge=0.0)
    nfp_post_minutes: float = Field(default=30.0, ge=0.0)


class PortfolioSizingRuntimeConfig(BaseModel):
    """Optional shadow risk-budgeting allocator settings.

    Defaults to ``equal_weight`` so existing configs keep historical slot
    sizing. Inverse-volatility and ERC modes are opt-in and never unlock live
    execution.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: Literal["equal_weight", "inverse_volatility", "risk_parity_erc"] = Field(
        default="equal_weight"
    )
    base_risk_pct: float = Field(
        default=0.005,
        gt=0.0,
        le=0.01,
        description=(
            "Base per-trade risk fraction used when a non-default mode is opted in."
        ),
    )
    min_weight: float = Field(default=0.0, ge=0.0, le=1.0)
    max_weight: float = Field(default=1.0, gt=0.0, le=1.0)
    suspended_books: tuple[str, ...] = Field(default=())
    lookback_mode: Literal["static", "trailing"] = Field(default="trailing")
    vol_window: int = Field(default=20, ge=2)
    cov_window: int = Field(default=60, ge=2)
    cov_ridge: float = Field(default=1e-6, ge=0.0)
    erc_l2_tolerance: float = Field(default=1e-10, gt=0.0)
    erc_max_iterations: int = Field(default=500, ge=1)
    min_observations: int = Field(default=5, ge=2)

    @model_validator(mode="after")
    def _check_weight_bounds(self) -> PortfolioSizingRuntimeConfig:
        if self.min_weight > self.max_weight:
            msg = "portfolio_sizing.min_weight cannot exceed max_weight"
            raise ValueError(msg)
        if len(set(self.suspended_books)) != len(self.suspended_books):
            msg = "portfolio_sizing.suspended_books must not contain duplicates"
            raise ValueError(msg)
        return self


class RegimeRuntimeConfig(BaseModel):
    """Causal regime-classifier overlays for shadow sizing.

    ``hysteresis_band`` defaults to 0.0 so historical labels stay unchanged.
    Trend-axis labels remain telemetry-only regardless of these settings.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    hysteresis_band: float = Field(default=0.0, ge=0.0, le=1.0)
    vol_contraction_half_size: bool = Field(default=False)
    vol_contraction_multiplier: float = Field(default=0.5, gt=0.0, le=1.0)


class PreTradeHygieneRuntimeConfig(BaseModel):
    """Optional pre-entry spread, rollover, and NFP hygiene gates.

    Defaults are off so existing shadow configs keep historical entry
    behaviour. Gates apply to new entries only and never flatten positions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    enabled: bool = Field(default=False)
    spread_caps_enabled: bool = Field(default=False)
    spread_caps_points: dict[str, float] = Field(
        default_factory=lambda: {
            "USDJPY": 15.0,
            "AUDCAD": 35.0,
            "NZDJPY": 45.0,
            "GBPAUD": 45.0,
            "XAUUSD": 350.0,
            "BTCUSD": 3500.0,
        }
    )
    rollover_blackout_enabled: bool = Field(default=False)
    rollover_start_hour_utc: int = Field(default=21, ge=0, le=23)
    rollover_end_hour_utc: int = Field(default=23, ge=0, le=23)
    nfp_entry_blackout_enabled: bool = Field(default=False)

    @model_validator(mode="after")
    def _check_spread_caps(self) -> PreTradeHygieneRuntimeConfig:
        for symbol, cap in self.spread_caps_points.items():
            if not symbol.strip():
                msg = "pretrade_hygiene.spread_caps_points keys must be non-empty"
                raise ValueError(msg)
            if cap <= 0.0:
                msg = (
                    "pretrade_hygiene.spread_caps_points values must be positive, "
                    f"got {symbol}={cap}"
                )
                raise ValueError(msg)
        return self


class MT5FeedRuntimeConfig(BaseModel):
    """Transport used by `data_source: mt5` read-only market data."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    protocol: Literal["rpyc", "json"] = "rpyc"


class RuntimeConfig(BaseModel):
    """Top-level config-driven specification for `ApexPipeline`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(default=SUPPORTED_SCHEMA_VERSION)
    environment: Environment = Field(default=Environment.SHADOW)
    broker_mode: Literal["simulated", "demo"] = Field(default="simulated")
    mt5_feed: MT5FeedRuntimeConfig = Field(default_factory=MT5FeedRuntimeConfig)
    initial_equity_usd: float = Field(default=500.0, gt=0.0)
    broker_profile: str = Field(default="exness-standard-cent")
    broker_profiles_dir: str | None = Field(default=None)
    max_concurrent_positions: int = Field(default=4, ge=1, le=4)
    allow_opposite_symbol_positions: bool = Field(default=True)
    max_positions_per_symbol: int | None = Field(default=None, ge=1, le=4)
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
    portfolio_sizing: PortfolioSizingRuntimeConfig = Field(
        default_factory=PortfolioSizingRuntimeConfig
    )
    shadow_profile: (
        Literal[
            "eight_book_static_invvol_1pct",
            "ten_book_erc_cent_500",
            "exness_pro_demo_8book",
        ]
        | None
    ) = Field(default=None)
    regime: RegimeRuntimeConfig = Field(default_factory=RegimeRuntimeConfig)
    pretrade_hygiene: PreTradeHygieneRuntimeConfig = Field(
        default_factory=PreTradeHygieneRuntimeConfig
    )
    simulation: SimulationRuntimeConfig = Field(default_factory=SimulationRuntimeConfig)
    demo_execution: DemoExecutionRuntimeConfig = Field(
        default_factory=DemoExecutionRuntimeConfig
    )
    monitoring: MonitoringRuntimeConfig
    books: tuple[BookRuntimeConfig, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _resolve_default_calendar(self) -> RuntimeConfig:
        cal = self.calendar
        if cal.enabled and not (cal.snapshot_path and cal.snapshot_path.strip()):
            resolved = cal.model_copy(
                update={
                    "snapshot_path": str(default_calendar_snapshot_path()),
                    "implicit_default": True,
                }
            )
            object.__setattr__(self, "calendar", resolved)
        elif cal.snapshot_path and cal.implicit_default and not cal.enabled:
            object.__setattr__(
                self,
                "calendar",
                cal.model_copy(
                    update={"snapshot_path": None, "implicit_default": False}
                ),
            )
        return self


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
    from apex.runtime.shadow_profiles import merge_shadow_profile_payload

    raw = merge_shadow_profile_payload(raw)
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
