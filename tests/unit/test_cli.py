"""Unit and failure-mode tests for apex.cli."""

from __future__ import annotations

from pathlib import Path

import pytest

from apex.cli import main


@pytest.mark.unit
def test_cli_status_and_help_exit_zero() -> None:
    assert main([]) == 0
    assert main(["status"]) == 0


@pytest.mark.unit
def test_cli_check_config_valid_file(tmp_path: Path) -> None:
    cfg = tmp_path / "valid.yaml"
    cfg.write_text("schema_version: '1.0'\n", encoding="utf-8")
    assert main(["check-config", str(cfg)]) == 0


@pytest.mark.failure
def test_cli_check_config_invalid_file_returns_nonzero(tmp_path: Path) -> None:
    assert main(["check-config", str(tmp_path / "missing.yaml")]) == 2
