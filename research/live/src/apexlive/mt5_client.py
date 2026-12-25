"""Bridge factory for the read-only MT5 bridge on 127.0.0.1:18812.

Loads the Linux client shipped with the MT5 runtime (/workspace/mt5/bridge/apex_mt5.py).
The bridge rejects every trading function; this module never calls one.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

BRIDGE_CLIENT_DIR = Path(os.environ.get("APEX_MT5_CLIENT_DIR", "/workspace/mt5/bridge"))


def bridge_factory() -> Any:
    if str(BRIDGE_CLIENT_DIR) not in sys.path:
        sys.path.insert(0, str(BRIDGE_CLIENT_DIR))
    import apex_mt5  # type: ignore[import-not-found]

    return apex_mt5.connect()
