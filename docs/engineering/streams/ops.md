# Stream 5: Monitoring, Governance & CLI (ops) — progress notes

Branch: `feat/apex-ops` (from develop c12a871).

## Status
- [x] LedgerStore: apexlive-compatible hash-chained JSONL, flock multi-process locking (`src/apex/monitoring/ledger.py`)
- [x] Anchoring: local-file + secret-gist backends, full-history verification (`src/apex/monitoring/anchor.py`)
- [x] Fixture copy of live shadow ledgers: `tests/fixtures/ops_shadow_ledgers/` (copied read-only)
- [x] DriftMonitor (`drift.py`), supervisor (`supervisor.py`), controls adapter (`controls.py`)
- [x] Governance: `audit.py`, `registry.py` (registry + Sha256CodeHashVerifier)
- [x] CLI: status, check-config, verify-ledgers, backup/anchor, kill-switch, suspend, resume, registry
- [x] Runbooks in `docs/runbooks/`
- [ ] Merge origin/develop, full checks, PR, CI, merge

## Notes for successors
- governance (L2) must not import monitoring (L7); audit trail has its own canonical JSON.
- `apex.risk` KillSwitch protocol has no release/resume; CLI uses `FileRiskControl` (apexlive controls file format). See PR "Needs contract change".
- Parity tests for the drift monitor run apexlive in `research/live/.venv` via subprocess (pandas not in root env); they skip if that venv is absent.
- Never point commands at /workspace/apex-shadow (production) from tests.
