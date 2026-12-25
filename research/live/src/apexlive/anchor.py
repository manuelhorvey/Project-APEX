"""Off-box ledger head-hash manifest builder and tamper/truncation verifier (WP-04g).

Designed to pair with scripts/backup_ledgers.sh, which uploads shadow ledgers and
heads_manifest.json to a GitHub secret gist owned by the operator. Each gist update
creates an immutable revision in GitHub's gist revision history acting as an off-box
anchor log. Note: a GitHub secret gist is unlisted (not private); shadow ledgers
contain only paper decisions and never any secrets or credentials.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apexlive.ledger import HashChainLedger, verify_ledger


def build_heads_manifest(
    shadow_dir: Path,
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build a JSON-serializable manifest of verified chain-head hashes for every ledger."""
    now = (now_utc or datetime.now(UTC)).astimezone(UTC)
    ledgers_dir = Path(shadow_dir) / "ledgers"
    entries: dict[str, dict[str, Any]] = {}
    if ledgers_dir.exists():
        for lp in sorted(ledgers_dir.glob("*.jsonl")):
            ver = verify_ledger(lp)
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
    manifest: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Verify local ledgers against an anchored heads manifest.

    Detects:
      - missing/deleted ledgers
      - corrupted local hash chains
      - tail truncation (local record_count < anchored record_count)
      - history rewrite/fork (record hash at anchored index != anchored head_hash)
    """
    errors: list[str] = []
    ledgers_dir = Path(shadow_dir) / "ledgers"
    anchored: dict[str, Any] = manifest.get("ledgers") or {}
    if not anchored:
        return False, ["Manifest contains no anchored ledgers"]

    for stem, meta in sorted(anchored.items()):
        fname = str(meta.get("filename") or f"{stem}.jsonl")
        lp = ledgers_dir / fname
        if not lp.exists():
            errors.append(f"{stem}: MISSING_LEDGER ({lp})")
            continue
        ver = verify_ledger(lp)
        if not ver.valid:
            errors.append(f"{stem}: INVALID_CHAIN ({ver.error})")
            continue
        anc_count = int(meta["record_count"])
        anc_hash = str(meta["head_hash"])
        if ver.record_count < anc_count:
            errors.append(
                f"{stem}: TRUNCATION_DETECTED (local={ver.record_count} < anchored={anc_count})"
            )
            continue
        if anc_count > 0:
            records = HashChainLedger(lp).read_records()
            local_at_anchor = str(records[anc_count - 1].get("record_hash", ""))
            if local_at_anchor != anc_hash:
                errors.append(
                    f"{stem}: REWRITE_DETECTED at seq={anc_count - 1} "
                    f"(local={local_at_anchor[:12]} != anchored={anc_hash[:12]})"
                )
    return len(errors) == 0, errors


def fetch_manifest_from_gist(gist_id: str, filename: str = "heads_manifest.json") -> dict[str, Any]:
    """Fetch heads_manifest.json from a GitHub secret gist via the gh CLI."""
    out = subprocess.check_output(
        ["gh", "gist", "view", gist_id, "-f", filename],
        text=True,
    )
    data = json.loads(out)
    if not isinstance(data, dict):
        raise ValueError("Gist manifest is not a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="APEX off-box ledger anchor manifest & verifier.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_man = sub.add_parser("manifest", help="Build heads_manifest.json for local ledgers.")
    p_man.add_argument("--shadow-dir", type=Path, default=Path("/workspace/apex-shadow"))
    p_man.add_argument("--out", type=Path, default=None)

    p_ver = sub.add_parser("verify", help="Verify local ledgers against an anchored manifest.")
    p_ver.add_argument("--shadow-dir", type=Path, default=Path("/workspace/apex-shadow"))
    src = p_ver.add_mutually_exclusive_group(required=True)
    src.add_argument("--manifest", type=Path, help="Path to local heads_manifest.json")
    src.add_argument(
        "--gist-id", type=str, help="GitHub secret gist ID holding heads_manifest.json"
    )

    args = parser.parse_args(argv)
    if args.cmd == "manifest":
        man = build_heads_manifest(args.shadow_dir)
        text = json.dumps(man, indent=2, sort_keys=True) + "\n"
        if args.out is not None:
            args.out.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    if args.cmd == "verify":
        if args.manifest is not None:
            man = json.loads(args.manifest.read_text(encoding="utf-8"))
        else:
            man = fetch_manifest_from_gist(args.gist_id)
        ok, errs = verify_against_manifest(args.shadow_dir, man)
        print(
            json.dumps(
                {
                    "ok": ok,
                    "anchored_at_utc": man.get("anchored_at_utc"),
                    "ledger_count": len(man.get("ledgers") or {}),
                    "errors": errs,
                },
                indent=2,
            )
        )
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
