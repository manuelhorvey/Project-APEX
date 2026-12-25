"""Part III chart-quality enforcement shared by every figure."""

from __future__ import annotations

from visual_analytics.types import ChartSpec

REQUIRED_QUALITY_FIELDS: tuple[str, ...] = (
    "title",
    "xlabel",
    "ylabel",
    "date_range",
    "identifier",
    "cost_assumption",
    "gross_vs_net",
    "missing_note",
)


class ChartQualityError(ValueError):
    """Raised when a chart is missing a required Part III annotation."""


def validate_chart_spec(spec: ChartSpec) -> None:
    """Fail closed when a required Part III field is empty."""
    missing: list[str] = []
    for field_name in REQUIRED_QUALITY_FIELDS:
        value = getattr(spec, field_name)
        if not str(value).strip():
            missing.append(field_name)
    if missing:
        joined = ", ".join(missing)
        raise ChartQualityError(
            f"chart {spec.chart_id} missing required quality fields: {joined}"
        )


def quality_footer(spec: ChartSpec) -> str:
    """Return the subtitle/footer text applied to every chart."""
    date_range = spec.date_range.strip() or "date range unavailable"
    missing = spec.missing_note.strip() or "missing data: none recorded"
    return (
        f"Date range: {date_range} | Identifier: {spec.identifier} | "
        f"{spec.gross_vs_net} | {spec.cost_assumption} | {missing}"
    )


def apply_chart_quality(fig: object, axes: object, spec: ChartSpec) -> None:
    """Apply title, axis labels, footer, legend, and missing-data annotation."""
    validate_chart_spec(spec)
    axes.set_title(spec.title)
    axes.set_xlabel(spec.xlabel)
    axes.set_ylabel(spec.ylabel)
    if spec.legend:
        handles, _labels = axes.get_legend_handles_labels()
        if handles:
            axes.legend(loc="best", fontsize=8)
    footer = quality_footer(spec)
    fig.text(0.01, 0.01, footer, ha="left", va="bottom", fontsize=7, wrap=True)
    if spec.missing_note.strip() and spec.missing_note.strip().lower() not in {
        "missing data: none recorded",
        "none",
    }:
        axes.text(
            0.99,
            0.02,
            spec.missing_note,
            transform=axes.transAxes,
            ha="right",
            va="bottom",
            fontsize=8,
            color="#8a1c1c",
        )
    fig.tight_layout(rect=(0.0, 0.08, 1.0, 1.0))


def annotate_missing_series(axes: object, message: str) -> None:
    """Place an explicit missing-data annotation without distorting scales."""
    axes.text(
        0.5,
        0.5,
        message,
        transform=axes.transAxes,
        ha="center",
        va="center",
        fontsize=10,
        color="#8a1c1c",
        bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "#8a1c1c"},
    )


def include_zero_limits(values: list[float]) -> tuple[float, float] | None:
    """Return y-limits that include zero and the observed extrema. No clipping."""
    if not values:
        return None
    low = min(values)
    high = max(values)
    low = min(low, 0.0)
    high = max(high, 0.0)
    if low == high:
        pad = 1.0 if high == 0.0 else abs(high) * 0.05
        return low - pad, high + pad
    pad = (high - low) * 0.05
    return low - pad, high + pad
