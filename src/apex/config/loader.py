"""Versioned YAML/JSON configuration loader for Project APEX."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from apex.config.settings import SUPPORTED_SCHEMA_VERSION, ApexSettings
from apex.domain import ConfigError

__all__ = ["FORBIDDEN_FILE_SECRET_KEYS", "load_config_file"]

FORBIDDEN_FILE_SECRET_KEYS: frozenset[str] = frozenset(
    {
        "mt5_investor_password",
        "mt5_trading_password",
        "password",
        "secret",
        "api_key",
        "token",
    }
)


def _reject_secret_keys(data: dict[str, Any], prefix: str = "") -> None:
    """Fail closed if any secret-like key appears in a static config file."""
    for key, value in data.items():
        lowered = key.lower()
        path = f"{prefix}.{key}" if prefix else key
        if lowered in FORBIDDEN_FILE_SECRET_KEYS:
            msg = (
                f"Secret key '{path}' is forbidden in config files; "
                "supply secrets via environment variables or the vault."
            )
            raise ConfigError(msg)
        if isinstance(value, dict):
            _reject_secret_keys(value, prefix=path)


def load_config_file(path: Path) -> ApexSettings:
    """Load and validate an `ApexSettings` instance from a YAML or JSON file.

    Raises:
        ConfigError: If the file does not exist, cannot be parsed, has an
            unsupported `schema_version`, contains forbidden secret keys, or
            fails Pydantic schema validation.
    """
    if not path.exists():
        msg = f"Config file not found: {path}"
        raise ConfigError(msg)

    raw_text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    try:
        if suffix in {".yaml", ".yml"}:
            parsed: Any = yaml.safe_load(raw_text)
        elif suffix == ".json":
            parsed = json.loads(raw_text)
        else:
            msg = f"Unsupported config file extension: {suffix}"
            raise ConfigError(msg)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        msg = f"Failed to parse config file {path}: {exc}"
        raise ConfigError(msg) from exc

    if not isinstance(parsed, dict):
        msg = f"Config file {path} must decode to a mapping"
        raise ConfigError(msg)

    schema_version = parsed.get("schema_version")
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        msg = (
            f"Unsupported config schema_version {schema_version!r}; "
            f"expected {SUPPORTED_SCHEMA_VERSION!r}"
        )
        raise ConfigError(msg)

    _reject_secret_keys(parsed)

    try:
        return ApexSettings(**parsed)
    except ValidationError as exc:
        msg = f"Invalid configuration in {path}: {exc}"
        raise ConfigError(msg) from exc
