"""Isolate tests from any operator calendar snapshot on the host."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_default_calendar(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point default calendar consumers at a per-test, initially missing file."""
    directory: Path = tmp_path_factory.mktemp("default-calendar")
    monkeypatch.setenv("APEX_CALENDAR__SNAPSHOT_PATH", str(directory / "snapshot.json"))
    monkeypatch.delenv("APEX_CALENDAR__STALE_AFTER_SECONDS", raising=False)
