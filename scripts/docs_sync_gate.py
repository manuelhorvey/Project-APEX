#!/usr/bin/env python3
"""Documentation synchronization gate for Project APEX.

Implements the CI checks required by docs/governance/documentation-protocol.md:

* links    - internal Markdown links and anchors resolve.
* examples - documentation configuration examples load through
             apex.config.load_config_file / apex.runtime.load_runtime_config.
* sync     - a pull request that changes risk, execution, broker, scalping,
             runtime, config or live-shadow code also changes docs/ or
             CHANGELOG.md (unless overridden).
* all      - run every check.

Uses only the Python standard library plus the installed apex package.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

EXCLUDED_DIRS = {".git", ".venv", "node_modules", ".mypy_cache", ".ruff_cache"}

# Pre-registered research records are not edited after registration. Their
# relative links to the strategy registry point one directory too high.
LINK_CHECK_SKIP = {
    "research/live/forecasts/T09_btc_cent_forecast.md",
    "research/live/forecasts/shadow_candidates_p1_p3_forecast.md",
    "research/live/forecasts/shadow_candidates_p4_forecast.md",
}

SYNC_PREFIXES = (
    "src/apex/risk/",
    "src/apex/execution/",
    "src/apex/brokers/",
    "src/apex/scalping/",
    "src/apex/runtime/",
    "src/apex/config/",
    "research/live/",
)
OVERRIDE_LABEL = "docs-not-needed"
OVERRIDE_TRAILER = re.compile(
    r"^Docs-Not-Needed:\s*\S.*$", re.MULTILINE | re.IGNORECASE
)

LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*(<[^>]+>|[^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
HTML_ANCHOR_RE = re.compile(r"<a\s+(?:name|id)=\"([^\"]+)\"")
FENCE_RE = re.compile(r"^\s*(`{3}|~~~)")


def _markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*.md"):
        if EXCLUDED_DIRS.intersection(path.relative_to(root).parts):
            continue
        files.append(path)
    return sorted(files)


def _strip_code(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else line)
    return "\n".join(out)


def github_slug(heading: str) -> str:
    """Approximate GitHub's heading anchor generation."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace(chr(96), "")
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors_of(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    anchors: set[str] = set(HTML_ANCHOR_RE.findall(text))
    seen: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING_RE.match(line)
        if not match:
            continue
        slug = github_slug(match.group(2))
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        anchors.add(slug if count == 0 else f"{slug}-{count}")
    return anchors


def check_links(root: Path) -> list[str]:
    problems: list[str] = []
    anchor_cache: dict[Path, set[str]] = {}
    for md in _markdown_files(root):
        rel = md.relative_to(root).as_posix()
        if rel in LINK_CHECK_SKIP:
            continue
        text = _strip_code(md.read_text(encoding="utf-8", errors="replace"))
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip("<>")
            if target in {"...", "…"}:
                continue  # placeholder such as the literal syntax example ![alt](...)
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith(
                "//"
            ):
                continue
            path_part, _, fragment = target.partition("#")
            path_part = urllib.parse.unquote(path_part)
            fragment = urllib.parse.unquote(fragment)
            if path_part:
                base = root if path_part.startswith("/") else md.parent
                resolved = (base / path_part.lstrip("/")).resolve()
            else:
                resolved = md.resolve()
            if not resolved.exists():
                problems.append(f"{rel}: broken link -> {target}")
                continue
            if fragment and resolved.suffix.lower() == ".md":
                anchors = anchor_cache.setdefault(resolved, anchors_of(resolved))
                if fragment.lower() not in anchors:
                    problems.append(f"{rel}: missing anchor -> {target}")
    return problems


def check_examples(root: Path) -> list[str]:
    problems: list[str] = []
    sys.path.insert(0, str(root / "src"))
    from apex.config import load_config_file
    from apex.domain import ConfigError
    from apex.runtime.config import load_runtime_config

    examples = root / "docs" / "handbook" / "examples"
    files = sorted(
        p for p in examples.glob("*") if p.suffix in {".yaml", ".yml", ".json"}
    )
    if not files:
        return [f"no configuration examples found in {examples.relative_to(root)}"]
    for path in files:
        rel = path.relative_to(root).as_posix()
        loaded = False
        errors: list[str] = []
        for loader in (load_config_file, load_runtime_config):
            try:
                loader(path)
                loaded = True
                break
            except ConfigError as exc:
                errors.append(f"{loader.__name__}: {str(exc).splitlines()[0]}")
        if loaded:
            print(f"ok  {rel}")
        else:
            problems.append(f"{rel}: " + " | ".join(errors))

    env_example = root / ".env.example"
    if env_example.exists():
        lines = env_example.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            if re.search(r"PASSWORD|SECRET|TOKEN|API_KEY", key) and value.strip():
                problems.append(
                    f".env.example:{number}: {key} must be empty (placeholder only)"
                )
    return problems


def _git(root: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607 - fixed git command, no shell
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def evaluate_sync(
    changed: list[str], labels: list[str], commit_messages: list[str]
) -> tuple[bool, str]:
    code = [p for p in changed if p.startswith(SYNC_PREFIXES)]
    if not code:
        return True, "no watched code paths changed"
    docs = [p for p in changed if p.startswith("docs/") or p == "CHANGELOG.md"]
    if docs:
        return True, f"documentation updated alongside {len(code)} watched code file(s)"
    if OVERRIDE_LABEL in labels:
        return True, f"override label '{OVERRIDE_LABEL}' present"
    if any(OVERRIDE_TRAILER.search(msg) for msg in commit_messages):
        return True, "override trailer 'Docs-Not-Needed:' present"
    listing = "\n  ".join(code)
    return False, (
        "watched code changed without a docs/ or CHANGELOG.md update:\n  "
        + listing
        + "\nUpdate the affected documentation "
        "(see docs/governance/documentation-protocol.md), "
        f"or add the '{OVERRIDE_LABEL}' label / a 'Docs-Not-Needed: <reason>' "
        "commit trailer."
    )


def check_sync(
    root: Path, base: str, head: str, event_path: str | None
) -> tuple[bool, str]:
    diff = _git(root, "diff", "--name-only", f"{base}...{head}")
    changed = [line for line in diff.splitlines() if line]
    labels: list[str] = []
    if event_path and Path(event_path).exists():
        event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        pr = event.get("pull_request") or {}
        labels = [str(item.get("name", "")) for item in pr.get("labels", [])]
    log = _git(root, "log", "--format=%B%x00", f"{base}..{head}")
    return evaluate_sync(changed, labels, log.split("\x00"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=["links", "examples", "sync", "all"])
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--base", default=os.environ.get("DOCS_GATE_BASE", ""))
    parser.add_argument("--head", default=os.environ.get("DOCS_GATE_HEAD", "HEAD"))
    parser.add_argument("--event-path", default=os.environ.get("GITHUB_EVENT_PATH"))
    args = parser.parse_args(argv)
    root = args.root.resolve()

    failed = False
    if args.check in {"links", "all"}:
        problems = check_links(root)
        print(f"links: {len(problems)} problem(s)")
        for problem in problems:
            print(f"  {problem}")
        failed |= bool(problems)
    if args.check in {"examples", "all"}:
        problems = check_examples(root)
        print(f"examples: {len(problems)} problem(s)")
        for problem in problems:
            print(f"  {problem}")
        failed |= bool(problems)
    if args.check == "sync" or (args.check == "all" and args.base):
        if not args.base:
            print("sync: --base is required")
            return 2
        ok, message = check_sync(root, args.base, args.head, args.event_path)
        print(f"sync: {'ok' if ok else 'FAIL'} - {message}")
        failed |= not ok
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
