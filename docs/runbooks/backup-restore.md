# Backup, Anchoring and Restore

## What is backed up

Every `ledgers/*.jsonl` plus `heads_manifest.json` (record count and head hash
per ledger), stored in a GitHub **secret** gist. A secret gist is unlisted, not
private; ledgers contain only paper decisions and no secrets. Each update adds
an immutable gist revision, forming the anchor history.

This backup does not include `bars/bars.sqlite`. The paper shadow service uses that bar store to
restore each book's original warmup history; keep a separate local copy of it while the service is
stopped. Without it, restart recovery depends on the feed supplying the missing history.

## Back up

```bash
uv run apex backup --shadow-dir /workspace/apex-shadow --backend gist
# local copy instead:
uv run apex backup --shadow-dir /workspace/apex-shadow --anchor-dir /path/to/anchor-copy
```
The gist id is read from `/workspace/apex-shadow/anchor_gist_id.txt` (mode 0600)
or `--gist-id`. `gh` uses its own stored login; no token is handled by APEX.

## Verify

```bash
uv run apex verify-ledgers --shadow-dir /workspace/apex-shadow --gist
```
Checks all gist revisions, so a truncation followed by re-anchoring is detected.

## Restore

1. Engage the kill switch and stop the shadow service.
2. Preserve the current (suspect) ledgers in an evidence folder.
3. Download the ledger copies from the latest gist revision that verifies.
4. Place them in `ledgers/` and run `verify-ledgers` against all anchors.
5. Decisions made after that revision are lost; record the gap in the incident log.
6. Restart the service and release the kill switch only after verification passes.
