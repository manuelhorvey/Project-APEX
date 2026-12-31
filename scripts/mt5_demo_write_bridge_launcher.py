"""Start the MT5 DEMO write bridge with an explicit ``sys.path`` bootstrap.

The embedded Windows Python used under Wine ships a ``python311._pth`` file.
That puts the interpreter in isolated mode, where ``PYTHONPATH`` is ignored.
This launcher adds the repository ``src`` directory (and any extra dependency
directories listed in ``APEX_MT5_WINE_SITE_PACKAGES``, separated by ``os.pathsep``)
to ``sys.path`` before running ``scripts/mt5_demo_write_bridge.py``.

``--check-import`` imports the bridge modules and exits without connecting to
MetaTrader 5 or binding a port. It is used to test the import path.
"""

from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BRIDGE_SCRIPT = REPO_ROOT / "scripts" / "mt5_demo_write_bridge.py"


def bootstrap_sys_path(
    *,
    repo_root: Path = REPO_ROOT,
    extra: str | None = None,
) -> list[str]:
    """Prepend repository sources and optional dependency dirs to ``sys.path``."""
    added: list[str] = []
    candidates = [repo_root / "src"]
    raw_extra = (
        os.environ.get("APEX_MT5_WINE_SITE_PACKAGES", "") if extra is None else extra
    )
    candidates.extend(Path(part) for part in raw_extra.split(os.pathsep) if part)
    for candidate in reversed(candidates):
        text = str(candidate)
        if text in sys.path:
            sys.path.remove(text)
        sys.path.insert(0, text)
        added.append(text)
    return added


def main(argv: list[str] | None = None) -> int:
    """Bootstrap imports, then run the bridge or only check that it imports."""
    args = list(sys.argv[1:] if argv is None else argv)
    bootstrap_sys_path()
    if "--check-import" in args:
        import apex
        import apex.execution.mt5_write_bridge
        import apex.risk.filelock
        import apex.risk.kill_switch
        import apex.risk.state

        sys.stdout.write(f"import-ok {apex.__file__}\n")
        return 0
    sys.argv = [str(BRIDGE_SCRIPT), *args]
    runpy.run_path(str(BRIDGE_SCRIPT), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
