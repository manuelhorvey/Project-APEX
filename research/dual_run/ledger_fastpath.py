"""Replay-only ledger append fast path for isolated dual-run state directories.

`HashChainedLedgerStore.append_record` re-verifies the whole ledger file on
every append, which is quadratic over a multi-year replay. For an isolated
replay directory written by a single process, the verified tail can be cached.

This module patches ledger store *instances* created inside one dual-run replay.
It does not modify `src/apex`. The cached tail is only trusted while the file
size equals the size recorded after this instance's own last write; any other
size falls back to full verification, which keeps the fail-closed behaviour for
truncation or foreign writes. The replay verifies every ledger chain in full at
the end.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from apex.monitoring.ledger import (
    RESERVED_RECORD_KEYS,
    HashChainedLedgerStore,
    LedgerIntegrityError,
    ledger_lock,
    verify_ledger_file,
)


def enable_cached_tail_appends(store: HashChainedLedgerStore) -> None:
    """Make `store.append_record` reuse its own last verified tail when safe."""
    cache: dict[str, Any] = {"head": None, "size": None}

    def append_record(
        record_type: str,
        payload: Mapping[str, Any],
        *,
        _body_complete: bool = False,
    ) -> dict[str, Any]:
        if record_type == "header":
            raise ValueError("Use write_header() for the header record")
        with ledger_lock(store.path):
            size_now = store.path.stat().st_size if store.path.exists() else 0
            if cache["head"] is not None and size_now == cache["size"]:
                seq, prev_hash = cache["head"]
            else:
                ver = verify_ledger_file(store.path)
                if not ver.valid:
                    raise LedgerIntegrityError(
                        f"Cannot append to ledger {store.path}: {ver.error}"
                    )
                seq, prev_hash = ver.record_count, ver.last_hash
            if _body_complete:
                body = dict(payload)
            else:
                clash = RESERVED_RECORD_KEYS.intersection(payload)
                if clash:
                    raise ValueError(
                        f"Payload may not set reserved keys: {sorted(clash)}"
                    )
                body = dict(payload)
                body["record_type"] = record_type
                body.setdefault("written_at_utc", datetime.now(UTC).isoformat())
            body["seq"] = seq
            body["prev_hash"] = prev_hash
            full = store._write_locked(body)
            cache["head"] = (seq + 1, str(full["record_hash"]))
            cache["size"] = Path(store.path).stat().st_size
            return full

    store.append_record = append_record  # type: ignore[method-assign]


def enable_for_pipeline(pipeline: object) -> None:
    """Enable the cached-tail fast path on every ledger store of `pipeline`."""
    target = cast(Any, pipeline)
    enable_cached_tail_appends(target._portfolio_ledger)
    for store in target._book_ledgers.values():
        enable_cached_tail_appends(store)
