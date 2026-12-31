#!/usr/bin/env python3
"""Safe, SHA-256-verified MT5 common.ini AlgoTrading controller.

Implements the terminal common.ini method verified during the 2026-12-31
micro-order test (docs/verification/mt5-demo-micro-order-verification-2026-12-31.md):
- enable: backs up common.ini with a SHA-256 manifest, sets
  [Experts] AllowLiveTrading=1 and Enabled=1 atomically, and optionally
  restarts the Wine MT5 terminal and logs back in via the read-only 18812 bridge.
- restore: verifies the backup SHA-256, restores the exact original common.ini
  bytes atomically, and optionally restarts the terminal and logs back in via
  18812 so terminal trade_allowed returns to False while 18812 stays healthy.
- status: reports current [Experts] AllowLiveTrading / Enabled flags and backup state.

Never prints or logs passwords or secrets.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_COMMON_INI = Path("/workspace/mt5/terminal-data/Config/common.ini")
DEFAULT_BACKUP_DIR = Path("/workspace/mt5/run/algotrading_backup")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_encoding(raw: bytes) -> tuple[str, bool]:
    """Detect UTF-16LE BOM (standard MT5 INI encoding) vs UTF-8."""
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le", True
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", False
    return "utf-8", False


def _decode_ini(raw: bytes) -> tuple[str, str, bool]:
    enc, has_utf16_bom = _detect_encoding(raw)
    if has_utf16_bom:
        return raw[2:].decode("utf-16-le"), enc, True
    return raw.decode(enc), enc, False


def _encode_ini(text: str, enc: str, has_utf16_bom: bool) -> bytes:
    if has_utf16_bom:
        return b"\xff\xfe" + text.encode("utf-16-le")
    return text.encode(enc)


def set_experts_flags(text: str, *, allow_live: int, enabled: int) -> str:
    """Return INI text with [Experts] AllowLiveTrading and Enabled set."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    out: list[str] = []
    in_experts = False
    found_experts = False
    wrote_allow = False
    wrote_enabled = False

    section_re = re.compile(r"^\s*\[(.+?)\]\s*$")
    key_re = re.compile(r"^\s*([^=;#]+?)\s*=\s*(.*)$")

    for line in lines:
        sec_m = section_re.match(line)
        if sec_m:
            if in_experts:
                if not wrote_allow:
                    out.append(f"AllowLiveTrading={allow_live}")
                    wrote_allow = True
                if not wrote_enabled:
                    out.append(f"Enabled={enabled}")
                    wrote_enabled = True
            in_experts = sec_m.group(1).strip().lower() == "experts"
            if in_experts:
                found_experts = True
            out.append(line)
            continue

        if in_experts:
            km = key_re.match(line)
            if km:
                k = km.group(1).strip().lower()
                if k == "allowlivetrading":
                    out.append(f"AllowLiveTrading={allow_live}")
                    wrote_allow = True
                    continue
                if k == "enabled":
                    out.append(f"Enabled={enabled}")
                    wrote_enabled = True
                    continue
        out.append(line)

    if in_experts:
        if not wrote_allow:
            out.append(f"AllowLiveTrading={allow_live}")
        if not wrote_enabled:
            out.append(f"Enabled={enabled}")
    elif not found_experts:
        if out and out[-1].strip():
            out.append("")
        out.append("[Experts]")
        out.append(f"AllowLiveTrading={allow_live}")
        out.append(f"Enabled={enabled}")

    return newline.join(out) + newline


def read_experts_flags(ini_path: Path) -> dict[str, Any]:
    """Read current [Experts] AllowLiveTrading and Enabled values from common.ini."""
    if not ini_path.exists():
        return {"exists": False, "allow_live_trading": None, "enabled": None}
    raw = ini_path.read_bytes()
    text, enc, _ = _decode_ini(raw)
    in_experts = False
    allow_val: str | None = None
    enabled_val: str | None = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_experts = s[1:-1].strip().lower() == "experts"
            continue
        if in_experts and "=" in s and not s.startswith((";", "#")):
            k, _, v = s.partition("=")
            kl = k.strip().lower()
            if kl == "allowlivetrading":
                allow_val = v.strip()
            elif kl == "enabled":
                enabled_val = v.strip()
    return {
        "exists": True,
        "encoding": enc,
        "sha256": _sha256_bytes(raw),
        "allow_live_trading": allow_val,
        "enabled": enabled_val,
    }


def enable_algotrading(ini_path: Path, backup_dir: Path) -> dict[str, Any]:
    """Back up common.ini (if not already backed up) and enable [Experts] flags."""
    if not ini_path.exists():
        raise FileNotFoundError(f"MT5 common.ini not found: {ini_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_file = backup_dir / "common.ini.orig"
    manifest_file = backup_dir / "common.ini.manifest.json"

    orig_bytes = ini_path.read_bytes()
    orig_sha = _sha256_bytes(orig_bytes)

    if not backup_file.exists():
        tmp_bak = backup_dir / "common.ini.orig.tmp"
        tmp_bak.write_bytes(orig_bytes)
        tmp_bak.replace(backup_file)
        manifest = {
            "source_path": str(ini_path),
            "orig_sha256": orig_sha,
            "backed_up_at_utc": datetime.now(UTC).isoformat(),
        }
        tmp_man = backup_dir / "common.ini.manifest.json.tmp"
        tmp_man.write_text(
            json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
        )
        tmp_man.replace(manifest_file)

    text, enc, has_bom = _decode_ini(orig_bytes)
    updated_text = set_experts_flags(text, allow_live=1, enabled=1)
    updated_bytes = _encode_ini(updated_text, enc, has_bom)
    tmp_ini = ini_path.with_suffix(ini_path.suffix + ".tmp")
    tmp_ini.write_bytes(updated_bytes)
    tmp_ini.replace(ini_path)

    return {
        "action": "enable",
        "ini_path": str(ini_path),
        "backup_file": str(backup_file),
        "orig_sha256": orig_sha,
        "new_sha256": _sha256_bytes(updated_bytes),
    }


def restore_algotrading(ini_path: Path, backup_dir: Path) -> dict[str, Any]:
    """Verify backup SHA-256 and restore original common.ini atomically."""
    backup_file = backup_dir / "common.ini.orig"
    manifest_file = backup_dir / "common.ini.manifest.json"
    if not backup_file.exists() or not manifest_file.exists():
        raise FileNotFoundError(
            f"Backup or manifest missing in {backup_dir}; refusing to guess common.ini."
        )
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    expected_sha = str(manifest["orig_sha256"])
    backup_bytes = backup_file.read_bytes()
    actual_sha = _sha256_bytes(backup_bytes)
    if actual_sha != expected_sha:
        raise ValueError(
            f"Backup SHA-256 mismatch: expected {expected_sha}, got {actual_sha}"
        )
    tmp_ini = ini_path.with_suffix(ini_path.suffix + ".tmp")
    tmp_ini.write_bytes(backup_bytes)
    tmp_ini.replace(ini_path)
    return {
        "action": "restore",
        "ini_path": str(ini_path),
        "restored_sha256": actual_sha,
    }


def restart_terminal_and_relogin(
    *,
    mt5_root: Path = Path("/workspace/mt5"),
    readonly_port: int = 18812,
    wait_seconds: float = 8.0,
) -> dict[str, Any]:
    """Briefly restart Wine MT5 terminal and re-login via read-only bridge 18812."""
    bridge_dir = mt5_root / "bridge"
    pkill = shutil.which("pkill") or "/usr/bin/pkill"
    subprocess.run([pkill, "-f", "terminal64.exe /portable"], check=False)  # noqa: S603
    time.sleep(2.0)
    subprocess.run([str(bridge_dir / "start_terminal.sh")], check=True)  # noqa: S603
    time.sleep(wait_seconds)
    login = login_demo_terminal(mt5_root=mt5_root)
    return {
        "restarted": True,
        "readonly_port": readonly_port,
        "readonly_bridge_ok": bool(login.get("ok")),
        "login": login,
    }


def login_demo_terminal(*, mt5_root: Path = Path("/workspace/mt5")) -> dict[str, Any]:
    """Log the demo account in through the read-only bridge and verify equity."""
    script = Path(__file__).resolve().parent / "mt5_readonly_login.py"
    bridge_python = mt5_root / "bridge" / ".venv" / "bin" / "python"
    python = str(bridge_python) if bridge_python.exists() else sys.executable
    proc = subprocess.run(  # noqa: S603
        [python, str(script), "--bridge-dir", str(mt5_root / "bridge")],
        check=False,
        capture_output=True,
        text=True,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="MT5 common.ini AlgoTrading controller")
    p.add_argument("action", choices=["enable", "restore", "status"])
    p.add_argument("--ini-path", type=Path, default=DEFAULT_COMMON_INI)
    p.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    p.add_argument("--restart-and-relogin", action="store_true")
    p.add_argument("--mt5-root", type=Path, default=Path("/workspace/mt5"))
    p.add_argument("--readonly-port", type=int, default=18812)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.action == "status":
        out = read_experts_flags(args.ini_path)
        out["backup_exists"] = (args.backup_dir / "common.ini.orig").exists()
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    if args.action == "enable":
        res = enable_algotrading(args.ini_path, args.backup_dir)
    else:
        res = restore_algotrading(args.ini_path, args.backup_dir)
    if args.restart_and_relogin:
        res["terminal"] = restart_terminal_and_relogin(
            mt5_root=args.mt5_root,
            readonly_port=args.readonly_port,
        )
        if not res["terminal"].get("readonly_bridge_ok"):
            print(json.dumps(res, indent=2, sort_keys=True))
            return 1
    elif args.action == "enable":
        res["login"] = login_demo_terminal(mt5_root=args.mt5_root)
        if not res["login"].get("ok"):
            print(json.dumps(res, indent=2, sort_keys=True))
            return 1
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
