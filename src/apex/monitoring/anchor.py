"""Off-box anchoring of ledger head hashes, with truncation/rewrite detection.

Ported from research/live/src/apexlive/anchor.py and
research/live/scripts/backup_ledgers.sh. The heads manifest keeps the apexlive
schema (schema_version 1, ledgers keyed by stem) so manifests written by either
implementation can be verified by the other.

Backends:
- LocalFileAnchorBackend: append-only JSONL of manifests (tests, local copies).
- SecretGistAnchorBackend: GitHub secret (unlisted) gist via the gh CLI.
  Every gist update adds an immutable revision, which forms the off-box anchor
  history. Verification checks the latest manifest and every historical
  revision, so truncating a ledger and re-anchoring it does not hide the loss.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from apex.domain import ApexError
from apex.monitoring.ledger import verify_ledger_file
from apex.observability import MetricsRegistry, get_logger

__all__ = [
    "MANIFEST_FILENAME",
    "AnchorBackend",
    "AnchorError",
    "AnchorVerification",
    "LocalFileAnchorBackend",
    "SecretGistAnchorBackend",
    "anchor_ledgers",
    "build_heads_manifest",
    "verify_against_anchors",
    "verify_against_manifest",
    "verify_shadow_anchors",
]

MANIFEST_FILENAME = "heads_manifest.json"
GIST_DESCRIPTION = (
    "Project APEX live shadow ledgers & anchor heads (paper only, no secrets)"
)

_logger = get_logger("apex.monitoring.anchor")


class AnchorError(ApexError):
    """Raised when an anchor backend cannot publish or read anchors."""


def build_heads_manifest(
    shadow_dir: Path,
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build the heads manifest for every ledger in shadow_dir/ledgers."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    ledgers_dir = Path(shadow_dir) / "ledgers"
    entries: dict[str, dict[str, Any]] = {}
    if ledgers_dir.exists():
        for lp in sorted(ledgers_dir.glob("*.jsonl")):
            ver = verify_ledger_file(lp)
            entries[lp.stem] = {
                "filename": lp.name,
                "valid": ver.valid,
                "record_count": ver.record_count,
                "decision_count": ver.decision_count,
                "head_hash": ver.last_hash,
                "forecast_commit_sha": ver.forecast_commit_sha,
                "error": ver.error,
            }
    return {
        "schema_version": 1,
        "anchored_at_utc": now.isoformat(),
        "shadow_dir": str(shadow_dir),
        "ledger_count": len(entries),
        "ledgers": entries,
    }


def verify_against_manifest(
    shadow_dir: Path,
    manifest: Mapping[str, Any],
) -> tuple[bool, list[str]]:
    """Verify local ledgers against one anchored heads manifest.

    Detects missing ledgers, corrupt chains, tail truncation (local record count
    below the anchored count) and history rewrites (hash at the anchored index
    differs from the anchored head hash).
    """
    errors: list[str] = []
    ledgers_dir = Path(shadow_dir) / "ledgers"
    anchored_raw = manifest.get("ledgers") or {}
    if not isinstance(anchored_raw, Mapping) or not anchored_raw:
        return False, ["Manifest contains no anchored ledgers"]

    for stem, meta in sorted(anchored_raw.items()):
        if not isinstance(meta, Mapping):
            errors.append(f"{stem}: MALFORMED_ANCHOR")
            continue
        fname = str(meta.get("filename") or f"{stem}.jsonl")
        lp = ledgers_dir / fname
        if not lp.exists():
            errors.append(f"{stem}: MISSING_LEDGER ({lp})")
            continue
        ver = verify_ledger_file(lp)
        if not ver.valid:
            errors.append(f"{stem}: INVALID_CHAIN ({ver.error})")
            continue
        try:
            anc_count = int(meta["record_count"])
            anc_hash = str(meta["head_hash"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{stem}: MALFORMED_ANCHOR")
            continue
        if meta.get("valid") is False:
            errors.append(f"{stem}: ANCHORED_WHILE_INVALID (anchor not trustworthy)")
            continue
        if ver.record_count < anc_count:
            errors.append(
                f"{stem}: TRUNCATION_DETECTED "
                f"(local={ver.record_count} < anchored={anc_count})"
            )
            continue
        if anc_count > 0:
            local_at_anchor = ver.record_hashes[anc_count - 1]
            if local_at_anchor != anc_hash:
                errors.append(
                    f"{stem}: REWRITE_DETECTED at seq={anc_count - 1} "
                    f"(local={local_at_anchor[:12]} != anchored={anc_hash[:12]})"
                )
    return len(errors) == 0, errors


def verify_against_anchors(
    shadow_dir: Path,
    manifests: Sequence[Mapping[str, Any]],
) -> tuple[bool, list[str]]:
    """Verify local ledgers against every anchored manifest in the anchor history."""
    if not manifests:
        return False, ["No anchors available (fail closed)"]
    errors: list[str] = []
    for idx, man in enumerate(manifests):
        ok, errs = verify_against_manifest(shadow_dir, man)
        if not ok:
            stamp = man.get("anchored_at_utc", "?")
            errors.extend(f"[anchor#{idx} {stamp}] {e}" for e in errs)
    seen: set[str] = set()
    uniq: list[str] = []
    for e in errors:
        key = e.split("] ", 1)[-1]
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return len(uniq) == 0, uniq


@dataclass(frozen=True, slots=True)
class AnchorVerification:
    """Result of verifying a shadow directory against its anchor history."""

    ok: bool
    anchors_checked: int
    errors: tuple[str, ...]


class AnchorBackend(Protocol):
    """Off-box (or test) storage for ledger heads manifests and ledger copies."""

    def publish(
        self,
        manifest: Mapping[str, Any],
        ledger_files: Sequence[Path],
    ) -> str:
        """Persist the manifest (and ledger copies); return a backend reference."""
        ...

    def fetch_manifests(self) -> list[dict[str, Any]]:
        """Return all anchored manifests, oldest first."""
        ...


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class LocalFileAnchorBackend:
    """Append-only local anchor log (anchors.jsonl) plus copies of ledgers."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @property
    def log_path(self) -> Path:
        """Path of the append-only anchor log."""
        return self.root / "anchors.jsonl"

    def publish(
        self,
        manifest: Mapping[str, Any],
        ledger_files: Sequence[Path],
    ) -> str:
        """Append the manifest to the anchor log and copy ledgers."""
        self.root.mkdir(parents=True, exist_ok=True)
        line = json.dumps(dict(manifest), sort_keys=True, separators=(",", ":"))
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        copies = self.root / "ledgers"
        copies.mkdir(exist_ok=True)
        for lp in ledger_files:
            shutil.copyfile(lp, copies / lp.name)
        _atomic_write_text(
            self.root / MANIFEST_FILENAME,
            json.dumps(dict(manifest), indent=2, sort_keys=True) + "\n",
        )
        return str(self.log_path)

    def fetch_manifests(self) -> list[dict[str, Any]]:
        """Read every anchored manifest from the log, oldest first."""
        if not self.log_path.exists():
            return []
        out: list[dict[str, Any]] = []
        try:
            for line in self.log_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    item = json.loads(line)
                    if not isinstance(item, dict):
                        raise AnchorError("Anchor log entry is not a JSON object")
                    out.append(item)
        except (OSError, json.JSONDecodeError) as exc:
            raise AnchorError(f"Anchor log unreadable: {exc}") from exc
        return out


Runner = Callable[[Sequence[str], str | None], str]


def _default_runner(args: Sequence[str], stdin: str | None) -> str:
    try:
        proc = subprocess.run(  # noqa: S603 - fixed executable, no shell
            list(args),
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AnchorError(f"gh invocation failed: {exc}") from exc
    if proc.returncode != 0:
        raise AnchorError(
            f"gh {' '.join(args[1:3])} failed (rc={proc.returncode}): "
            f"{proc.stderr.strip()[:300]}"
        )
    return proc.stdout


class SecretGistAnchorBackend:
    """GitHub secret-gist anchor backend (port of backup_ledgers.sh).

    The gist id is taken from gist_id, else from gist_id_file. When a new gist
    is created its id is saved to gist_id_file with mode 0600. No token is
    handled here: gh uses its own stored credentials.
    """

    def __init__(
        self,
        *,
        gist_id: str | None = None,
        gist_id_file: Path | None = None,
        runner: Runner | None = None,
        gh_executable: str = "gh",
    ) -> None:
        self._gist_id = gist_id
        self._gist_id_file = Path(gist_id_file) if gist_id_file else None
        self._runner: Runner = runner or _default_runner
        self._gh = gh_executable

    def resolve_gist_id(self) -> str | None:
        """Return the configured gist id, if any."""
        if self._gist_id:
            return self._gist_id
        if self._gist_id_file and self._gist_id_file.exists():
            value = self._gist_id_file.read_text(encoding="utf-8").strip()
            return value or None
        return None

    def publish(
        self,
        manifest: Mapping[str, Any],
        ledger_files: Sequence[Path],
    ) -> str:
        """Create or update the secret gist with the manifest and ledger copies."""
        files: dict[str, dict[str, str]] = {
            MANIFEST_FILENAME: {
                "content": json.dumps(dict(manifest), indent=2, sort_keys=True) + "\n"
            }
        }
        for lp in sorted(ledger_files):
            files[lp.name] = {"content": lp.read_text(encoding="utf-8")}
        gist_id = self.resolve_gist_id()
        if gist_id is None:
            with tempfile.TemporaryDirectory() as tmp:
                paths: list[str] = []
                for name, spec in files.items():
                    p = Path(tmp) / name
                    p.write_text(spec["content"], encoding="utf-8")
                    paths.append(str(p))
                out = self._runner(
                    [self._gh, "gist", "create", "--desc", GIST_DESCRIPTION, *paths],
                    None,
                )
            url = out.strip().splitlines()[-1] if out.strip() else ""
            new_id = url.rstrip("/").rsplit("/", 1)[-1]
            if not new_id:
                raise AnchorError("gh gist create returned no gist URL")
            if self._gist_id_file is not None:
                self._gist_id_file.parent.mkdir(parents=True, exist_ok=True)
                self._gist_id_file.write_text(new_id + "\n", encoding="utf-8")
                self._gist_id_file.chmod(0o600)
            self._gist_id = new_id
            _logger.info("Created secret anchor gist %s", new_id)
            return url
        payload = json.dumps({"description": GIST_DESCRIPTION, "files": files})
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "patch_payload.json"
            payload_path.write_text(payload, encoding="utf-8")
            out = self._runner(
                [
                    self._gh,
                    "api",
                    "-X",
                    "PATCH",
                    f"/gists/{gist_id}",
                    "--input",
                    str(payload_path),
                    "--jq",
                    ".html_url",
                ],
                None,
            )
        return out.strip()

    def fetch_manifests(self) -> list[dict[str, Any]]:
        """Fetch the manifest from every gist revision, oldest first."""
        gist_id = self.resolve_gist_id()
        if gist_id is None:
            raise AnchorError("No anchor gist id configured (run a backup first)")
        raw = self._runner(
            [self._gh, "api", f"/gists/{gist_id}", "--jq", "[.history[].version]"],
            None,
        )
        try:
            versions = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AnchorError(f"Cannot list gist revisions: {exc}") from exc
        if not isinstance(versions, list) or not versions:
            raise AnchorError("Anchor gist has no revisions")
        manifests: list[dict[str, Any]] = []
        for version in reversed([str(v) for v in versions]):
            content = self._runner(
                [
                    self._gh,
                    "api",
                    f"/gists/{gist_id}/{version}",
                    "--jq",
                    f'.files["{MANIFEST_FILENAME}"].content // empty',
                ],
                None,
            )
            if not content.strip():
                continue
            try:
                man = json.loads(content)
            except json.JSONDecodeError as exc:
                raise AnchorError(
                    f"Gist revision {version[:12]} manifest invalid"
                ) from exc
            if isinstance(man, dict):
                manifests.append(man)
        if not manifests:
            content = self._runner(
                [self._gh, "gist", "view", gist_id, "-f", MANIFEST_FILENAME], None
            )
            man = json.loads(content)
            if not isinstance(man, dict):
                raise AnchorError("Gist manifest is not a JSON object")
            manifests.append(man)
        return manifests


def anchor_ledgers(
    shadow_dir: Path,
    backend: AnchorBackend,
    *,
    now_utc: datetime | None = None,
    metrics: MetricsRegistry | None = None,
) -> dict[str, Any]:
    """Build the heads manifest and publish it with ledger copies.

    Refuses (fail closed) to anchor if any ledger fails chain verification, so a
    corrupted or truncated state is never blessed as the new anchor.
    """
    manifest = build_heads_manifest(shadow_dir, now_utc=now_utc)
    ledgers: dict[str, dict[str, Any]] = manifest["ledgers"]
    if not ledgers:
        raise AnchorError(f"No ledgers found under {Path(shadow_dir) / 'ledgers'}")
    invalid = sorted(k for k, v in ledgers.items() if not v["valid"])
    if invalid:
        if metrics is not None:
            metrics.inc("apex_anchor_refused_total")
        raise AnchorError(f"Refusing to anchor invalid ledgers: {invalid}")
    files = sorted((Path(shadow_dir) / "ledgers").glob("*.jsonl"))
    ref = backend.publish(manifest, files)
    if metrics is not None:
        metrics.inc("apex_anchor_published_total")
    _logger.info("Anchored %d ledgers to %s", len(ledgers), ref)
    manifest["backend_ref"] = ref
    return manifest


def verify_shadow_anchors(
    shadow_dir: Path, backend: AnchorBackend
) -> AnchorVerification:
    """Verify shadow_dir against the backend's full anchor history (fail closed)."""
    try:
        manifests = backend.fetch_manifests()
    except AnchorError as exc:
        return AnchorVerification(ok=False, anchors_checked=0, errors=(str(exc),))
    ok, errors = verify_against_anchors(shadow_dir, manifests)
    return AnchorVerification(
        ok=ok, anchors_checked=len(manifests), errors=tuple(errors)
    )
