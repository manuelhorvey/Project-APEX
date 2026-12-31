#!/usr/bin/env python3
"""Save and restore the Wine installation used by the MT5 host scripts.

The snapshot lives under /workspace, which survives replacement of the box.
This script never stops or starts the MT5 terminal or either bridge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

WINE_DIR = Path(os.environ.get("APEX_WINE_DIR", "/opt/wine-devel"))
BACKUP_DIR = Path(
    os.environ.get("APEX_WINE_BACKUP_DIR", "/workspace/mt5/wine-persistent")
)


def log(message: str) -> None:
    print(f"[apex-wine-recover] {message}", flush=True)


def run(args: Sequence[str], *, capture: bool = False) -> str:
    result = subprocess.run(  # noqa: S603
        list(args),
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        env={**os.environ, "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"},
    )
    return result.stdout if capture else ""


def present() -> bool:
    return all(
        os.access(WINE_DIR / "bin" / name, os.X_OK) for name in ("wine", "wineserver")
    )


def privileged(args: Sequence[str]) -> list[str]:
    if os.geteuid() == 0 or os.access(WINE_DIR.parent, os.W_OK):
        return list(args)
    return ["sudo", "-n", *args]


def root_command(args: Sequence[str]) -> list[str]:
    return list(args) if os.geteuid() == 0 else ["sudo", "-n", *args]


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def installed_packages() -> set[str]:
    fmt = (
        "\t".join(["${binary:Package}", "${db:Status-Abbrev}", "${Architecture}"])
        + "\n"
    )
    output = run(["dpkg-query", "-W", "-f=" + fmt], capture=True)
    installed: set[str] = set()
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[1].startswith("ii"):
            installed.add(f"{parts[0].split(':')[0]}:{parts[2]}")
    return installed


def wine_packages() -> list[str]:
    installed = installed_packages()
    roots = [
        name
        for name in sorted(installed)
        if name.split(":")[0].startswith("wine-devel")
    ]
    native = run(["dpkg", "--print-architecture"], capture=True).strip()
    selected: set[str] = set()
    for root in roots:
        root_arch = root.rsplit(":", 1)[1]
        output = run(
            ["apt-cache", "depends", "--recurse", "--installed", root],
            capture=True,
        )
        for line in output.splitlines():
            if not line or line[0].isspace() or line.startswith("<"):
                continue
            if ":" in line:
                candidates = [line]
            else:
                candidates = [f"{line}:{root_arch}", f"{line}:{native}", f"{line}:all"]
            for candidate in candidates:
                if candidate in installed:
                    selected.add(candidate)
                    break
    # Wine itself is restored from the persistent archive, without WineHQ.
    return sorted(
        name for name in selected if not name.split(":")[0].startswith("wine-devel")
    )


def save() -> None:
    if not present():
        raise RuntimeError(f"cannot save Wine: {WINE_DIR} is incomplete")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    packages = wine_packages()
    version = run(
        ["dpkg-query", "-W", "-f=${Version}", "wine-devel"], capture=True
    ).strip()
    foreign = run(["dpkg", "--print-foreign-architectures"], capture=True).split()
    with tempfile.TemporaryDirectory(prefix=".save-", dir=BACKUP_DIR) as temporary:
        tmp = Path(temporary)
        archive = tmp / "wine-devel.tar.gz"
        run(["tar", "-C", str(WINE_DIR), "-czf", str(archive), "."])
        run(["gzip", "-t", str(archive)])
        manifest = {
            "sha256": digest(archive),
            "version": version,
            "dependency_packages": packages,
            "foreign_architectures": foreign,
        }
        archive.replace(BACKUP_DIR / "wine-devel.tar.gz")
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        (tmp / "manifest.json").replace(BACKUP_DIR / "manifest.json")
    log(f"saved Wine {version} to {BACKUP_DIR}")


def restore_dependencies(manifest: dict[str, Any]) -> None:
    packages = [str(name) for name in manifest.get("dependency_packages", [])]
    if not packages:
        return
    installed = installed_packages()
    missing = [name for name in packages if name not in installed]
    if not missing:
        return
    log(f"installing {len(missing)} missing Wine dependency packages")
    current = run(["dpkg", "--print-foreign-architectures"], capture=True).split()
    for arch in manifest.get("foreign_architectures", []):
        if str(arch) not in current:
            run(root_command(["dpkg", "--add-architecture", str(arch)]))
    run(root_command(["apt-get", "update"]))
    run(
        root_command(
            [
                "env",
                "DEBIAN_FRONTEND=noninteractive",
                "apt-get",
                "install",
                "-y",
                "--no-install-recommends",
                *[name.removesuffix(":all") for name in missing],
            ]
        )
    )


def ensure() -> None:
    if present():
        log(f"Wine already present at {WINE_DIR}")
        return
    archive = BACKUP_DIR / "wine-devel.tar.gz"
    manifest_path = BACKUP_DIR / "manifest.json"
    if not archive.is_file() or not manifest_path.is_file():
        raise RuntimeError(
            "Wine is missing at "
            f"{WINE_DIR} and no persistent snapshot exists in {BACKUP_DIR}"
        )
    manifest = json.loads(manifest_path.read_text())
    if digest(archive) != manifest.get("sha256"):
        raise RuntimeError(f"Wine snapshot checksum mismatch: {archive}")

    # Restore dependencies first so a failed attempt leaves Wine absent and is retried.
    restore_dependencies(manifest)

    staging = Path(
        run(
            privileged(
                ["mktemp", "-d", str(WINE_DIR.parent / ".apex-wine-restore.XXXXXX")]
            ),
            capture=True,
        ).strip()
    )
    try:
        run(privileged(["tar", "-xzf", str(archive), "-C", str(staging)]))
        for name in ("wine", "wineserver"):
            if not os.access(staging / "bin" / name, os.X_OK):
                raise RuntimeError(f"Wine snapshot does not contain bin/{name}")
        if WINE_DIR.is_symlink() or WINE_DIR.exists():
            previous = WINE_DIR.with_name(f"{WINE_DIR.name}.incomplete")
            if previous.exists() or previous.is_symlink():
                raise RuntimeError(
                    f"cannot move incomplete Wine installation; {previous} exists"
                )
            run(privileged(["mv", "-T", str(WINE_DIR), str(previous)]))
            log(f"moved incomplete Wine installation to {previous}")
        run(privileged(["chmod", "755", str(staging)]))
        run(privileged(["mv", "-T", str(staging), str(WINE_DIR)]))
    finally:
        if staging.exists():
            run(privileged(["rm", "-rf", "--", str(staging)]))
    if not present():
        raise RuntimeError(
            f"Wine restore did not produce an executable installation at {WINE_DIR}"
        )
    log(f"restored Wine {manifest.get('version', 'unknown')} to {WINE_DIR}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["save", "ensure"])
    args = parser.parse_args()
    try:
        if args.command == "save":
            save()
        else:
            ensure()
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"[apex-wine-recover] ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
