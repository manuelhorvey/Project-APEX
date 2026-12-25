"""Allow ``python -m visual_analytics`` when ``research/`` is on ``sys.path``."""

from __future__ import annotations

from visual_analytics.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
