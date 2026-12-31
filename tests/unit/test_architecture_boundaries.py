"""Automated import-boundary enforcement for ADR-0005.

Parses every Python source file under `src/apex/` with `ast` and verifies that
no subpackage violates the directed acyclic dependency rules in
`docs/decisions/0005-production-package-architecture.md`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
APEX_SRC = REPO_ROOT / "src" / "apex"

# Allowed `apex.<target>` imports per `apex.<source>` subpackage (ADR-0005).
ALLOWED_IMPORTS: dict[str, frozenset[str]] = {
    "domain": frozenset(),
    "config": frozenset({"domain"}),
    "observability": frozenset({"domain"}),
    "data": frozenset({"domain", "config", "observability"}),
    "brokers": frozenset({"domain", "config", "observability"}),
    "governance": frozenset({"domain", "config", "observability"}),
    "strategies": frozenset(
        {"domain", "config", "observability", "data", "governance"}
    ),
    "regimes": frozenset({"domain", "config", "observability", "data", "governance"}),
    "selection": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "governance",
            "strategies",
            "regimes",
        }
    ),
    "trade_management": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
        }
    ),
    "portfolio": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
            "selection",
        }
    ),
    "risk": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "portfolio",
        }
    ),
    "execution": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "risk",
        }
    ),
    "simulation": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "trade_management",
            "risk",
            "execution",
        }
    ),
    "reconciliation": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "risk",
            "execution",
        }
    ),
    "monitoring": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
            "selection",
            "portfolio",
            "trade_management",
            "risk",
            "execution",
            "simulation",
            "reconciliation",
        }
    ),
    "runtime": frozenset(
        {
            "domain",
            "scalping",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
            "selection",
            "portfolio",
            "trade_management",
            "risk",
            "execution",
            "simulation",
            "reconciliation",
            "monitoring",
        }
    ),
    "scalping": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
            "selection",
            "portfolio",
            "trade_management",
            "risk",
            "execution",
            "simulation",
            "reconciliation",
            "runtime",
        }
    ),
    "cli": frozenset(
        {
            "domain",
            "config",
            "observability",
            "data",
            "brokers",
            "governance",
            "strategies",
            "regimes",
            "selection",
            "portfolio",
            "trade_management",
            "risk",
            "execution",
            "simulation",
            "reconciliation",
            "monitoring",
            "runtime",
        }
    ),
}


def extract_apex_imports(source_code: str) -> set[str]:
    """Return all top-level `apex.<subpackage>` names imported by `source_code`."""
    tree = ast.parse(source_code)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if len(parts) >= 2 and parts[0] == "apex":
                    imported.add(parts[1])
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.level == 0
        ):
            parts = node.module.split(".")
            if len(parts) >= 2 and parts[0] == "apex":
                imported.add(parts[1])
    return imported


def find_boundary_violations(
    subpackage: str,
    source_code: str,
) -> list[str]:
    """Return human-readable violation strings for forbidden imports."""
    allowed = ALLOWED_IMPORTS[subpackage]
    violations: list[str] = []
    for target in sorted(extract_apex_imports(source_code)):
        if target == subpackage:
            continue
        if target not in allowed:
            violations.append(
                f"Forbidden import: apex.{subpackage} -> apex.{target} "
                f"(allowed: {sorted(allowed)})"
            )
    return violations


@pytest.mark.unit
def test_all_subpackages_registered_in_boundary_map() -> None:
    actual_subpackages = {
        p.name
        for p in APEX_SRC.iterdir()
        if p.is_dir() and (p / "__init__.py").exists()
    }
    assert actual_subpackages == set(ALLOWED_IMPORTS)


@pytest.mark.unit
def test_src_apex_respects_adr0005_dependency_boundaries() -> None:
    all_violations: list[str] = []
    for py_file in sorted(APEX_SRC.rglob("*.py")):
        rel = py_file.relative_to(APEX_SRC)
        if len(rel.parts) < 2:
            continue
        subpackage = rel.parts[0]
        source = py_file.read_text(encoding="utf-8")
        for violation in find_boundary_violations(subpackage, source):
            all_violations.append(f"{rel}: {violation}")

    assert not all_violations, "\n".join(all_violations)


@pytest.mark.failure
@pytest.mark.parametrize(
    ("subpackage", "snippet"),
    [
        ("strategies", "from apex.execution import ExecutionInterlock"),
        ("strategies", "import apex.risk.interfaces"),
        ("domain", "from apex.config import ApexSettings"),
        ("risk", "from apex.strategies import Strategy"),
        ("execution", "from apex.strategies import Strategy"),
    ],
)
def test_boundary_checker_catches_forbidden_imports(
    subpackage: str,
    snippet: str,
) -> None:
    violations = find_boundary_violations(subpackage, snippet)
    assert len(violations) == 1
