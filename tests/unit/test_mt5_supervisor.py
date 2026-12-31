"""Exercise the MT5 supervisor entirely against fake commands."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from subprocess import CompletedProcess, run

import pytest

ROOT = Path(__file__).resolve().parents[2]
SUPERVISOR = ROOT / "research" / "live" / "scripts" / "mt5_supervisor.sh"

FAKE = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

base = Path(os.environ["FAKE_ROOT"])
state_path = base / "state.json"
state = json.loads(state_path.read_text())
name = Path(sys.argv[0]).name
args = sys.argv[1:]

def save():
    state_path.write_text(json.dumps(state))

def event(value):
    state["events"].append(value)
    save()

if name == "ss":
    if state["listening"]:
        print("LISTEN 0 128 127.0.0.1:18812 0.0.0.0:*")
elif name == "pgrep":
    sys.exit(0)
elif name == "uv":
    steps = state["probes"]
    step = steps.pop(0) if len(steps) > 1 else steps[0]
    event("probe:" + step)
    if step == "ok":
        print("mt5_bridge_health ok=True port=18812 detail=ok")
    elif step in ("disconnected", "legacy_disconnected"):
        print("mt5_bridge_health ok=False port=18812 "
              "detail=terminal reports connected=False")
        sys.exit(3 if step == "disconnected" else 1)
    elif step == "timeout":
        sys.exit(124)
    elif step == "no_tick":
        print("mt5_bridge_health ok=False port=18812 "
              "detail=symbol_info_tick(BTCUSD) returned None")
        sys.exit(1)
    elif step == "port_lost":
        state["listening"] = False
        save()
        sys.exit(1)
elif name == "pkill":
    event("kill")
    state["listening"] = False
    save()
elif name == "sleep":
    event("sleep:" + args[0])
elif name == "start_bridge.sh":
    event("start")
    state["listening"] = True
    save()
elif name == "start_terminal.sh":
    event("start_terminal")
else:
    sys.exit(99)
"""


def exercise(
    tmp_path: Path,
    probes: list[str],
    *,
    listening: bool = True,
    command: str = "ensure",
    extra_env: dict[str, str] | None = None,
) -> tuple[CompletedProcess[str], list[str], str]:
    binary = tmp_path / "bin"
    bridge = tmp_path / "mt5" / "bridge"
    binary.mkdir()
    bridge.mkdir(parents=True)
    for directory, names in (
        (binary, ["ss", "pgrep", "uv", "pkill", "sleep"]),
        (bridge, ["start_bridge.sh", "start_terminal.sh"]),
    ):
        for name in names:
            path = directory / name
            path.write_text(FAKE.replace("/usr/bin/env python3", sys.executable))
            path.chmod(0o755)
    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps({"listening": listening, "probes": probes, "events": []})
    )
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("APEX_MT5_")
    }
    env.update(
        {
            "PATH": f"{binary}{os.pathsep}{os.environ['PATH']}",
            "FAKE_ROOT": str(tmp_path),
            "APEX_MT5_ROOT": str(tmp_path / "mt5"),
        }
    )
    env.update(extra_env or {})
    result = run(  # noqa: S603
        ["/bin/bash", str(SUPERVISOR), command],
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    log_path = tmp_path / "mt5" / "logs" / "mt5_supervisor.log"
    log = log_path.read_text() if log_path.exists() else ""
    return result, json.loads(state_path.read_text())["events"], log


def test_healthy_bridge_is_left_running(tmp_path: Path) -> None:
    result, events, log = exercise(tmp_path, ["ok"])
    assert result.returncode == 0, result.stderr
    assert events == ["probe:ok"]
    assert log == ""


@pytest.mark.parametrize("probe", ["disconnected", "legacy_disconnected"])
def test_broker_disconnect_does_not_restart_responsive_bridge(
    tmp_path: Path, probe: str
) -> None:
    result, events, log = exercise(tmp_path, [probe])
    assert result.returncode == 0, result.stderr
    assert events == [f"probe:{probe}"]
    assert "terminal is disconnected from broker; bridge left running" in log
    assert "HUNG" not in log


def test_transient_failure_recovers_without_restart(tmp_path: Path) -> None:
    result, events, log = exercise(tmp_path, ["timeout", "no_tick", "ok"])
    assert result.returncode == 0, result.stderr
    assert events == [
        "probe:timeout",
        "sleep:5",
        "probe:no_tick",
        "sleep:5",
        "probe:ok",
    ]
    assert "exit 124" in log
    assert "recovered on probe 3/3" in log


def test_retry_can_identify_broker_disconnect(tmp_path: Path) -> None:
    result, events, _ = exercise(tmp_path, ["no_tick", "disconnected"])
    assert result.returncode == 0, result.stderr
    assert events == ["probe:no_tick", "sleep:5", "probe:disconnected"]


def test_repeated_failures_restart_bridge(tmp_path: Path) -> None:
    result, events, log = exercise(tmp_path, ["timeout"])
    assert result.returncode == 0, result.stderr
    assert events == [
        "probe:timeout",
        "sleep:5",
        "probe:timeout",
        "sleep:5",
        "probe:timeout",
        "kill",
        "sleep:2",
        "start",
    ]
    assert "bridge HUNG on port 18812" in log


def test_missing_bridge_starts_immediately(tmp_path: Path) -> None:
    result, events, _ = exercise(tmp_path, ["ok"], listening=False)
    assert result.returncode == 0, result.stderr
    assert events == ["start"]


def test_bridge_disappearing_during_probe_is_started(tmp_path: Path) -> None:
    result, events, _ = exercise(tmp_path, ["port_lost"])
    assert result.returncode == 0, result.stderr
    assert events == ["probe:port_lost", "sleep:5", "start"]


def test_status_still_reports_broker_disconnect(tmp_path: Path) -> None:
    result, events, _ = exercise(tmp_path, ["disconnected"], command="status")
    assert result.returncode == 0, result.stderr
    assert events == ["probe:disconnected"]
    assert "bridge: HUNG (listening but read probe failed)" in result.stdout


def test_invalid_retry_configuration_fails(tmp_path: Path) -> None:
    result, events, _ = exercise(
        tmp_path, ["ok"], extra_env={"APEX_MT5_HEALTH_ATTEMPTS": "0"}
    )
    assert result.returncode == 2
    assert events == []
