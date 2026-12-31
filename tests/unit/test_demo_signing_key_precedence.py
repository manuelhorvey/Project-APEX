"""The demo key file is authoritative; inherited keys must match it."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

FILE_KEY = "unit-test-file-signing-key-not-secret"
OTHER_KEY = "unit-test-other-signing-key"
ROOT = Path(__file__).resolve().parents[2]


def _fp(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:12]


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    for name in (
        "demo_signing_key.sh",
        "demo_runner_supervisor.sh",
        "demo_runner_restart.sh",
    ):
        shutil.copy2(ROOT / "scripts" / name, repo / "scripts" / name)
    key = tmp_path / "risk_signing_key"
    key.write_text(FILE_KEY + "\n", encoding="utf-8")
    key.chmod(0o600)
    env = {k: v for k, v in os.environ.items() if not k.startswith("APEX_")}
    env.update(
        {
            "APEX_DEMO_ORDERS_ENABLED": "1",
            "APEX_MT5_DEMO_ALLOWLIST_LOGINS": "436921728",
            "APEX_RISK_SIGNING_KEY_FILE": str(key),
            "APEX_MT5_ROOT": str(tmp_path / "mt5"),
            "APEX_DEMO_RUN_DIR": str(tmp_path / "run"),
            "APEX_DEMO_LOG_DIR": str(tmp_path / "logs"),
        }
    )
    return repo, key, env


def _run(
    repo: Path, env: dict[str, str], script: str, action: str = "start"
) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash") or "/bin/bash"
    args = [bash, str(repo / "scripts" / script)]
    if script == "demo_runner_supervisor.sh":
        args.append(action)
    args.extend(["--config", str(repo / "missing.yaml")])
    res = subprocess.run(  # noqa: S603
        args, capture_output=True, text=True, env=env, check=False, cwd=repo
    )
    output = res.stdout + res.stderr
    assert FILE_KEY not in output
    assert OTHER_KEY not in output
    return res


SCRIPTS = ["demo_runner_supervisor.sh", "demo_runner_restart.sh"]


@pytest.mark.parametrize("script", SCRIPTS)
def test_start_refuses_mismatched_inherited_key(
    setup: tuple[Path, Path, dict[str, str]], script: str
) -> None:
    repo, _, env = setup
    env["APEX_RISK_SIGNING_KEY"] = OTHER_KEY
    res = _run(repo, env, script)
    assert res.returncode != 0
    assert "CRITICAL" in res.stderr
    assert "Refusing to start" in res.stderr
    assert _fp(FILE_KEY) in res.stderr
    assert _fp(OTHER_KEY) in res.stderr
    assert not (repo.parent / "run").exists()
    assert not (repo.parent / "mt5").exists()


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("inherited", [None, FILE_KEY])
def test_start_accepts_file_key_with_or_without_matching_environment(
    setup: tuple[Path, Path, dict[str, str]], script: str, inherited: str | None
) -> None:
    repo, _, env = setup
    if inherited is not None:
        env["APEX_RISK_SIGNING_KEY"] = inherited
    res = _run(repo, env, script)
    # The supervisor stops at the next guard because the config is missing.
    assert res.returncode != 0
    assert "--config <path.yaml> is required" in res.stderr
    assert "CRITICAL" not in res.stderr


@pytest.mark.parametrize("script", SCRIPTS)
@pytest.mark.parametrize("problem", ["missing", "permissions", "empty"])
def test_inherited_key_cannot_bypass_invalid_key_file(
    setup: tuple[Path, Path, dict[str, str]], script: str, problem: str
) -> None:
    repo, key, env = setup
    env["APEX_RISK_SIGNING_KEY"] = FILE_KEY
    if problem == "missing":
        key.unlink()
    elif problem == "permissions":
        key.chmod(0o644)
    else:
        key.write_text("", encoding="utf-8")
    res = _run(repo, env, script)
    assert res.returncode != 0
    assert "signing key file" in res.stderr
    assert "--config <path.yaml> is required" not in res.stderr


@pytest.mark.parametrize("inherited", [None, FILE_KEY])
def test_restart_exports_the_file_key(
    setup: tuple[Path, Path, dict[str, str]], inherited: str | None
) -> None:
    repo, _, env = setup
    if inherited is not None:
        env["APEX_RISK_SIGNING_KEY"] = inherited
    stub = repo / "scripts" / "demo_runner_supervisor.sh"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s' \"$APEX_RISK_SIGNING_KEY\" | sha256sum | cut -c1-12\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)
    res = _run(repo, env, "demo_runner_restart.sh")
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip() == _fp(FILE_KEY)


def test_emergency_kill_switch_warns_and_uses_file_key(
    setup: tuple[Path, Path, dict[str, str]],
) -> None:
    repo, key, env = setup
    env["APEX_RISK_SIGNING_KEY"] = OTHER_KEY
    res = _run(repo, env, "demo_runner_supervisor.sh", "kill-switch")
    assert "CRITICAL" in res.stderr
    assert "Using the key file" in res.stderr
    assert "--config <path.yaml> is required" in res.stderr

    bash = shutil.which("bash") or "/bin/bash"
    loaded = subprocess.run(  # noqa: S603
        [
            bash,
            "-c",
            'set -euo pipefail; source "$1"; KEY_FILE="$2"; '
            "load_signing_key emergency; "
            "printf '%s' \"$APEX_RISK_SIGNING_KEY\" | sha256sum | cut -c1-12",
            "_",
            str(repo / "scripts" / "demo_signing_key.sh"),
            str(key),
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert loaded.returncode == 0, loaded.stderr
    assert loaded.stdout.strip() == _fp(FILE_KEY)
    assert FILE_KEY not in loaded.stdout + loaded.stderr
    assert OTHER_KEY not in loaded.stdout + loaded.stderr
