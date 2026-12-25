"""Unit and failure-mode tests for apex.execution.ExecutionInterlock."""

from __future__ import annotations

import pytest

from apex.config import ExecutionSafetyConfig
from apex.domain import ExecutionInterlockError
from apex.execution import ExecutionInterlock, ExecutionMode


@pytest.mark.failure
def test_interlock_hard_disabled_by_default() -> None:
    interlock = ExecutionInterlock(ExecutionSafetyConfig())
    assert interlock.mode is ExecutionMode.SIMULATED
    with pytest.raises(ExecutionInterlockError, match="hard-disabled"):
        interlock.assert_live_allowed()


@pytest.mark.failure
def test_interlock_rejects_missing_owner_token_or_readonly_creds() -> None:
    cfg_no_token = ExecutionSafetyConfig(
        live_broker_enabled=True,
        owner_authorization_ref="   ",
    )
    interlock_no_token = ExecutionInterlock(
        cfg_no_token,
        has_non_readonly_credentials=True,
    )
    assert interlock_no_token.mode is ExecutionMode.SIMULATED
    with pytest.raises(ExecutionInterlockError, match="owner_authorization_ref"):
        interlock_no_token.assert_live_allowed()

    cfg_with_token = ExecutionSafetyConfig(
        live_broker_enabled=True,
        owner_authorization_ref="OWNER-APPROVED-DEMO-001",
    )
    interlock_readonly = ExecutionInterlock(
        cfg_with_token,
        has_non_readonly_credentials=False,
    )
    assert interlock_readonly.mode is ExecutionMode.SIMULATED
    with pytest.raises(ExecutionInterlockError, match="non-read-only"):
        interlock_readonly.assert_live_allowed()


@pytest.mark.unit
def test_interlock_allows_live_only_when_all_three_guards_pass() -> None:
    cfg = ExecutionSafetyConfig(
        live_broker_enabled=True,
        owner_authorization_ref="OWNER-APPROVED-DEMO-001",
    )
    interlock = ExecutionInterlock(cfg, has_non_readonly_credentials=True)
    assert interlock.mode is ExecutionMode.LIVE_BROKER
    interlock.assert_live_allowed()
