from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "apex_wine_recover.py"


@pytest.fixture
def wine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("apex_wine_recover", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "opt" / "wine-devel"
    (source / "bin").mkdir(parents=True)
    for name in ("wine", "wineserver"):
        binary = source / "bin" / name
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o755)
    (source / "bin" / "wineboot").symlink_to("wine")
    monkeypatch.setattr(module, "WINE_DIR", source)
    monkeypatch.setattr(module, "BACKUP_DIR", tmp_path / "backup")
    monkeypatch.setattr(module, "wine_packages", lambda: ["example:amd64"])
    original_run = module.run

    def fake_run(args: Sequence[str], *, capture: bool = False) -> str:
        command = list(args)
        if command[0] == "dpkg-query":
            return "11.23"
        if command[0] == "dpkg":
            return "i386"
        return str(original_run(command, capture=capture))

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(module, "restore_dependencies", lambda manifest: None)
    return module


def test_save_and_restore_missing_wine(wine: ModuleType) -> None:
    import shutil

    wine.save()
    shutil.rmtree(wine.WINE_DIR)
    wine.ensure()
    assert wine.present()
    assert str((wine.WINE_DIR / "bin" / "wineboot").readlink()) == "wine"
    manifest = json.loads((wine.BACKUP_DIR / "manifest.json").read_text())
    assert manifest["version"] == "11.23"


def test_existing_wine_does_not_require_backup(wine: ModuleType) -> None:
    wine.ensure()
    assert wine.present()
    assert not wine.BACKUP_DIR.exists()


def test_missing_backup_fails(
    wine: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    (wine.WINE_DIR / "bin" / "wine").unlink()
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "ensure"])
    assert wine.main() == 1


def test_corrupt_backup_is_rejected(wine: ModuleType) -> None:
    wine.save()
    (wine.WINE_DIR / "bin" / "wine").unlink()
    (wine.BACKUP_DIR / "wine-devel.tar.gz").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        wine.ensure()
    assert not wine.present()


def test_incomplete_installation_is_preserved_and_replaced(wine: ModuleType) -> None:
    wine.save()
    (wine.WINE_DIR / "bin" / "wineserver").unlink()
    wine.ensure()
    assert wine.present()
    assert (wine.WINE_DIR.with_name("wine-devel.incomplete") / "bin" / "wine").exists()


def test_dependency_restore_installs_only_missing_packages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = importlib.util.spec_from_file_location("apex_wine_recover_deps", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls: list[list[str]] = []

    def fake_run(args: Sequence[str], *, capture: bool = False) -> str:
        calls.append(list(args))
        return "i386" if list(args) == ["dpkg", "--print-foreign-architectures"] else ""

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(module, "root_command", lambda args: list(args))
    monkeypatch.setattr(module, "installed_packages", lambda: {"present:amd64"})
    module.restore_dependencies(
        {
            "dependency_packages": ["present:amd64", "missing:i386", "common:all"],
            "foreign_architectures": ["i386"],
        }
    )
    assert calls[-1][-2:] == ["missing:i386", "common"]
    assert "present:amd64" not in calls[-1]


def test_boot_recovery_runs_wine_check_before_starting_terminal() -> None:
    boot = (SCRIPT.parent / "apex_boot_recover.sh").read_text()
    assert boot.index('scripts/apex_wine_recover.py" ensure') < boot.index(
        "/workspace/mt5/bridge/start_terminal.sh"
    )
