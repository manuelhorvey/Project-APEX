"""Import-path checks for the Wine write-bridge launcher and portable locks."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAUNCHER = REPO / "scripts" / "mt5_demo_write_bridge_launcher.py"
START = REPO / "scripts" / "start_mt5_demo_write_bridge.sh"


def test_start_script_uses_launcher_not_pythonpath() -> None:
    text = START.read_text(encoding="utf-8")
    assert "mt5_demo_write_bridge_launcher.py" in text
    assert "export PYTHONPATH" not in text


def test_launcher_imports_apex_in_isolated_mode_without_pythonpath(
    tmp_path: Path,
) -> None:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PYTHONPATH"] = str(tmp_path / "does-not-exist")
    proc = subprocess.run(  # noqa: S603 - fixed interpreter and repo script
        [sys.executable, "-I", str(LAUNCHER), "--check-import"],
        cwd=tmp_path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "import-ok" in proc.stdout
    assert str(REPO / "src") in proc.stdout


def test_risk_modules_do_not_import_fcntl_directly() -> None:
    for name in ("kill_switch.py", "state.py"):
        source = (REPO / "src" / "apex" / "risk" / name).read_text(encoding="utf-8")
        assert "import fcntl" not in source
        assert "apex.risk.filelock" in source


def test_filelock_round_trip(tmp_path: Path) -> None:
    from apex.risk.filelock import exclusive_file_lock

    lock = tmp_path / "x.lock"
    with exclusive_file_lock(lock):
        assert lock.exists()
