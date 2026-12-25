"""Typed exception hierarchy for Project APEX."""

from __future__ import annotations

__all__ = [
    "ApexError",
    "BrokerError",
    "ConfigError",
    "DataQualityError",
    "ExecutionInterlockError",
    "GovernanceError",
    "ReconciliationError",
    "RiskVetoError",
]


class ApexError(Exception):
    """Base exception for all Project APEX domain and runtime errors."""


class ConfigError(ApexError):
    """Raised when configuration is missing, malformed, or unsupported."""


class DataQualityError(ApexError):
    """Raised when market data fails a fail-closed quality gate."""


class RiskVetoError(ApexError):
    """Raised when an order intent is rejected by the independent risk authority."""


class ExecutionInterlockError(ApexError):
    """Raised when an operation attempts to bypass the live execution interlock."""


class BrokerError(ApexError):
    """Raised when a broker profile, bridge, or adapter fails."""


class ReconciliationError(ApexError):
    """Raised when broker state diverges critically from local OMS state."""


class GovernanceError(ApexError):
    """Raised when model registry, approval, or code-pinning checks fail."""
