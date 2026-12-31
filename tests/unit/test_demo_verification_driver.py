"""No-retry and duplicate-safe guards for the demo verification driver."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "verify_mt5_demo_micro_order",
    REPO / "scripts" / "verify_mt5_demo_micro_order.py",
)
assert _spec is not None and _spec.loader is not None
driver = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = driver
_spec.loader.exec_module(driver)


def _ok_kwargs(state_dir: Path) -> dict[str, object]:
    return {
        "state_dir": state_dir,
        "run_id": "run-1",
        "positions": [],
        "orders": [],
        "history_orders": [],
        "history_deals": [],
        "trade_allowed": True,
        "trade_mode": 0,
        "login": 436921728,
    }


def test_expected_comment_matches_recorded_demo_entry() -> None:
    assert driver.expected_entry_comment() == "apex:apex-03b3c450868911d5"


def test_algo_trading_off_blocks_entry(tmp_path: Path) -> None:
    kwargs = _ok_kwargs(tmp_path)
    kwargs["trade_allowed"] = False
    result = driver.guard_new_entry(**kwargs)
    assert not result.allowed
    assert "AlgoTrading" in result.reason


def test_prior_entry_attempt_blocks_duplicate(tmp_path: Path) -> None:
    driver.append_ledger(tmp_path, "ENTRY_ATTEMPTED", run_id="earlier")
    result = driver.guard_new_entry(**_ok_kwargs(tmp_path))
    assert not result.allowed
    assert "duplicate" in result.reason


def test_history_comment_blocks_duplicate(tmp_path: Path) -> None:
    kwargs = _ok_kwargs(tmp_path)
    kwargs["history_deals"] = [{"comment": driver.expected_entry_comment()}]
    result = driver.guard_new_entry(**kwargs)
    assert not result.allowed
    assert "history" in result.reason


def test_evidence_is_not_overwritten(tmp_path: Path) -> None:
    path = driver.evidence_path(tmp_path, "run-1")
    driver.write_evidence(path, {"ok": True})
    try:
        driver.write_evidence(path, {"ok": False})
    except FileExistsError:
        pass
    else:
        raise AssertionError("evidence overwrite was allowed")
    assert '"ok": true' in path.read_text(encoding="utf-8")


def test_default_invocation_sends_no_orders() -> None:
    assert driver.main([]) == 0


def test_historical_other_intent_does_not_block_new_intent(tmp_path: Path) -> None:
    driver.append_ledger(
        tmp_path,
        "HISTORICAL_RUN",
        intent_id="demo-micro-btcusd-entry-1",
        comment="apex:apex-03b3c450868911d5",
    )
    driver.append_ledger(
        tmp_path,
        "ENTRY_ATTEMPTED",
        intent_id="demo-micro-btcusd-entry-1",
    )
    kwargs = _ok_kwargs(tmp_path)
    kwargs["intent_id"] = "demo-micro-btcusd-entry-rerun-0931"
    kwargs["history_deals"] = [{"comment": "apex:apex-03b3c450868911d5"}]
    result = driver.guard_new_entry(**kwargs)
    assert result.allowed


def test_same_new_intent_cannot_be_attempted_twice(tmp_path: Path) -> None:
    driver.append_ledger(
        tmp_path,
        "ENTRY_ATTEMPTED",
        intent_id="demo-micro-btcusd-entry-rerun-0931",
    )
    kwargs = _ok_kwargs(tmp_path)
    kwargs["intent_id"] = "demo-micro-btcusd-entry-rerun-0931"
    result = driver.guard_new_entry(**kwargs)
    assert not result.allowed
    assert "duplicate" in result.reason
