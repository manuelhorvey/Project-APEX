"""Reproducible visual quantitative analytics for recorded APEX experiment outputs.

This package reads recorded trade-management 162-run artefacts (and optional
dual-run / portfolio JSON or CSV) and writes charts, dashboards, tables, and a
hashed visual manifest. It never fabricates performance figures and never
enables live execution.
"""

from __future__ import annotations

from visual_analytics.constants import DSR_PASS_BAR, PACKAGE_VERSION
from visual_analytics.pipeline import generate_visual_analytics

__all__ = [
    "DSR_PASS_BAR",
    "PACKAGE_VERSION",
    "generate_visual_analytics",
]
