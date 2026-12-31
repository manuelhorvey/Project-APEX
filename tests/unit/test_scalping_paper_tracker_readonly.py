"""Unit tests verifying read-only isolation and ledger integrity of paper_tracker.py."""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TRACKER_PATH = REPO_ROOT / "research/scalping/paper_tracker.py"
CONFIG_PATH = REPO_ROOT / "research/scalping/paper_tracker_config.json"


def _load_tracker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("paper_tracker_mod", TRACKER_PATH)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.unit
def test_paper_tracker_never_imports_write_bridge_or_order_paths() -> None:
    src = TRACKER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden_modules = {
        "apex.execution",
        "mt5_write_bridge",
        "mt5_demo_adapter",
        "demo_execution",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for bad in forbidden_modules:
                    assert bad not in alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for bad in forbidden_modules:
                assert bad not in node.module

    for forbidden_token in (
        "18813",
        "order_send",
        "order_check",
        "positions_close",
        "ExecutionInterlock",
    ):
        assert forbidden_token not in src


@pytest.mark.unit
def test_readonly_client_refuses_write_port_and_write_methods() -> None:
    mod = _load_tracker()
    with pytest.raises(ValueError, match="only read-only port 18812"):
        mod.ReadOnlyRpycClient(port=18813)

    client = mod.ReadOnlyRpycClient(port=18812)
    with pytest.raises(PermissionError, match="READ_ONLY_RPC_WHITELIST"):
        client.call_readonly("order_send", ())


@pytest.mark.unit
def test_hash_chained_ledger_verifies_and_detects_tampering(tmp_path: Path) -> None:
    mod = _load_tracker()
    ledger = mod.HashChainedLedger(tmp_path / "paper_ledger.jsonl")
    ledger.append("TRACKER_START", {"tracked_pairs": 10})
    ledger.append(
        "PAPER_EXIT",
        {"strategy_id": "R3_HTF_VWAP_REV_M15", "symbol": "EURUSD", "net_r": 2.65},
    )
    ok, count, msg = ledger.verify_chain()
    assert ok is True
    assert count == 2
    assert msg == "OK"

    lines = ledger.path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["payload"]["net_r"] = 99.0
    lines[1] = json.dumps(tampered)
    ledger.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok2, _, _ = ledger.verify_chain()
    assert ok2 is False


@pytest.mark.unit
def test_frozen_config_and_status_summary_render(tmp_path: Path) -> None:
    mod = _load_tracker()
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert cfg["bridge_port"] == 18812
    assert cfg["mode"] == "PAPER_ONLY_READ_ONLY"
    assert len(cfg["tracked_pairs"]) == 10
    summary = mod.format_status_summary(cfg, tmp_path)
    assert "PAPER_ONLY" in summary
    assert "NO ORDERS" in summary
    assert mod.compute_running_dsr([1.0, 1.2, 0.8, 1.1, 0.9, 1.3], 10) > 0.0
