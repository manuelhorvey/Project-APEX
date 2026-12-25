"""CLI wrapper for Project APEX live shadow kill switch and per-book suspension controls."""

from __future__ import annotations

import sys

from apexlive.controls import main

if __name__ == "__main__":
    sys.exit(main())
