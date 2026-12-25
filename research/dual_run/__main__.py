"""Allow ``python -m dual_run`` when ``research/`` is on ``sys.path``."""

from __future__ import annotations

from dual_run.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
