"""Git commit, command, and timestamp helpers for the visual manifest."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path


def utc_timestamp(override: str | None = None) -> str:
    """Return an ISO-8601 UTC timestamp. Tests may inject a fixed value."""
    if override:
        return override
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def git_commit(repo_root: Path | None = None) -> str:
    """Return HEAD SHA, or ``unknown`` when git metadata is unavailable."""
    root = repo_root if repo_root is not None else Path.cwd()
    git_dir = root / ".git"
    head_path = git_dir / "HEAD"
    if not head_path.is_file():
        return "unknown"
    head = head_path.read_text(encoding="utf-8").strip()
    if head.startswith("ref:"):
        ref = head.split(" ", 1)[1].strip()
        ref_path = git_dir / ref
        if ref_path.is_file():
            return ref_path.read_text(encoding="utf-8").strip() or "unknown"
        packed = git_dir / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                if line.startswith("#") or not line.strip():
                    continue
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
        return "unknown"
    return head or "unknown"
