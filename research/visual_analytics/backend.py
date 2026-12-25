"""Matplotlib Agg backend with a clean missing-dependency path."""

from __future__ import annotations

MATPLOTLIB_IMPORT_ERROR: str | None = None
_PYPLOT: object = None


def matplotlib_available() -> bool:
    """Return True when matplotlib can be imported."""
    return _load_pyplot() is not None


def matplotlib_status() -> str:
    """Return a human-readable matplotlib availability note."""
    if matplotlib_available():
        return "matplotlib available (Agg backend)"
    reason = MATPLOTLIB_IMPORT_ERROR or "matplotlib is not installed"
    return (
        "matplotlib unavailable: "
        f"{reason}. PNG/SVG charts were skipped; CSV, HTML, and Markdown "
        "artefacts were still generated. Install the optional extra "
        "`visual` (`matplotlib`) to enable charts."
    )


def get_pyplot() -> object:
    """Return pyplot configured for non-interactive Agg rendering."""
    pyplot = _load_pyplot()
    if pyplot is None:
        raise RuntimeError(matplotlib_status())
    return pyplot


def _load_pyplot() -> object:
    global MATPLOTLIB_IMPORT_ERROR, _PYPLOT
    if _PYPLOT is not None:
        return _PYPLOT
    if MATPLOTLIB_IMPORT_ERROR is not None:
        return None
    try:
        import matplotlib

        matplotlib.use("Agg")
        matplotlib.rcParams["svg.hashsalt"] = "apex-visual-analytics"
        matplotlib.rcParams["svg.fonttype"] = "none"
        matplotlib.rcParams["figure.max_open_warning"] = 0
        import matplotlib.pyplot as pyplot
    except ImportError as exc:
        MATPLOTLIB_IMPORT_ERROR = str(exc)
        return None
    _PYPLOT = pyplot
    return _PYPLOT
