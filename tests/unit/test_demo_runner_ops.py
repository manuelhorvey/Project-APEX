"""Tests for MT5 common.ini AlgoTrading controller and demo supervisor script.

All tests run on temporary files — never touches real /workspace/mt5 or MT5 terminal.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest


def _load_algotrading_ctl() -> ModuleType:
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "scripts" / "mt5_algotrading_ctl.py"
    spec = importlib.util.spec_from_file_location("mt5_algotrading_ctl", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ctl = _load_algotrading_ctl()
enable_algotrading = _ctl.enable_algotrading
read_experts_flags = _ctl.read_experts_flags
restore_algotrading = _ctl.restore_algotrading


def test_algotrading_ctl_utf8_enable_and_exact_restore(tmp_path: Path) -> None:
    ini = tmp_path / "common.ini"
    bak = tmp_path / "backup"
    original = "[Common]\nLogin=436921728\n[Experts]\nAllowLiveTrading=0\nEnabled=0\n"
    ini.write_text(original, encoding="utf-8")

    en = enable_algotrading(ini, bak)
    assert en["action"] == "enable"
    st = read_experts_flags(ini)
    assert st["allow_live_trading"] == "1"
    assert st["enabled"] == "1"

    rest = restore_algotrading(ini, bak)
    assert rest["action"] == "restore"
    assert ini.read_text(encoding="utf-8") == original


def test_algotrading_ctl_utf16le_bom_and_missing_section(tmp_path: Path) -> None:
    ini = tmp_path / "common.ini"
    bak = tmp_path / "backup"
    orig_text = "[Common]\r\nServer=Exness-MT5Trial9\r\n"
    orig_bytes = b"\xff\xfe" + orig_text.encode("utf-16-le")
    ini.write_bytes(orig_bytes)

    enable_algotrading(ini, bak)
    assert ini.read_bytes().startswith(b"\xff\xfe")
    st = read_experts_flags(ini)
    assert st["allow_live_trading"] == "1"
    assert st["enabled"] == "1"

    restore_algotrading(ini, bak)
    assert ini.read_bytes() == orig_bytes


def test_algotrading_ctl_refuses_tampered_backup(tmp_path: Path) -> None:
    ini = tmp_path / "common.ini"
    bak = tmp_path / "backup"
    ini.write_text("[Common]\nLogin=436921728\n", encoding="utf-8")
    enable_algotrading(ini, bak)
    (bak / "common.ini.orig").write_text("tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        restore_algotrading(ini, bak)


def test_demo_supervisor_script_syntax_and_guard_refusal(tmp_path: Path) -> None:
    script = Path("scripts/demo_runner_supervisor.sh")
    assert script.exists()
    bash_bin = shutil.which("bash") or "/bin/bash"
    syntax = subprocess.run(  # noqa: S603
        [bash_bin, "-n", str(script)], capture_output=True, text=True, check=False
    )
    assert syntax.returncode == 0, syntax.stderr

    # Without APEX_DEMO_ORDERS_ENABLED=1, start must fail closed immediately
    env = {k: v for k, v in os.environ.items() if not k.startswith("APEX_")}
    env["APEX_DEMO_RUN_DIR"] = str(tmp_path / "run")
    env["APEX_DEMO_LOG_DIR"] = str(tmp_path / "logs")
    res = subprocess.run(  # noqa: S603
        [bash_bin, str(script), "start"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert res.returncode != 0
    assert "APEX_DEMO_ORDERS_ENABLED" in res.stderr


def test_supervisor_loads_mode_600_key_file_without_printing(tmp_path: Path) -> None:
    script = Path("scripts/demo_runner_supervisor.sh")
    bash_bin = shutil.which("bash") or "/bin/bash"
    key_file = tmp_path / "risk_signing_key"
    sample_key = "unit-test-signing-key-not-a-real-secret"
    key_file.write_text(sample_key + chr(10), encoding="utf-8")
    key_file.chmod(0o600)
    env = {k: v for k, v in os.environ.items() if not k.startswith("APEX_")}
    env["APEX_DEMO_ORDERS_ENABLED"] = "1"
    env["APEX_MT5_DEMO_ALLOWLIST_LOGINS"] = "436921728"
    env["APEX_RISK_SIGNING_KEY_FILE"] = str(key_file)
    env["APEX_DEMO_RUN_DIR"] = str(tmp_path / "run")
    env["APEX_DEMO_LOG_DIR"] = str(tmp_path / "logs")
    res = subprocess.run(  # noqa: S603
        [bash_bin, str(script), "start", "--config", str(tmp_path / "missing.yaml")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert res.returncode != 0
    combined = res.stdout + res.stderr
    assert sample_key not in combined
    assert "signing key file" not in combined
    assert "--config" in combined


def test_supervisor_refuses_key_file_with_open_permissions(tmp_path: Path) -> None:
    script = Path("scripts/demo_runner_supervisor.sh")
    bash_bin = shutil.which("bash") or "/bin/bash"
    key_file = tmp_path / "risk_signing_key"
    key_file.write_text(
        "unit-test-signing-key-not-a-real-secret" + chr(10), encoding="utf-8"
    )
    key_file.chmod(0o644)
    env = {k: v for k, v in os.environ.items() if not k.startswith("APEX_")}
    env["APEX_DEMO_ORDERS_ENABLED"] = "1"
    env["APEX_MT5_DEMO_ALLOWLIST_LOGINS"] = "436921728"
    env["APEX_RISK_SIGNING_KEY_FILE"] = str(key_file)
    res = subprocess.run(  # noqa: S603
        [bash_bin, str(script), "start", "--config", str(tmp_path / "missing.yaml")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert res.returncode != 0
    assert "mode 600" in res.stderr
    assert "unit-test-signing-key" not in res.stdout + res.stderr
