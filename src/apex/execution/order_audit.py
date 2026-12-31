"""Durable, hash-chained JSONL audit log for order lifecycle evidence.

Every record is one canonical JSON line with ``seq`` (0-based, contiguous),
``prev_hash`` and ``record_hash``, where
``record_hash = sha256(canonical_json(record without record_hash))`` and the
first record's ``prev_hash`` is 64 zeros. Each append is flushed and fsynced
before returning, so evidence survives a process exit. Appends take an
exclusive cross-process lock through :mod:`apex.risk.filelock`.

The log is append-only. Verification recomputes every hash and checks sequence
continuity, so edits, deletions and reordering are detected.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from apex.risk.filelock import exclusive_file_lock

GENESIS_HASH = "0" * 64


def canonical_json(record: Mapping[str, object]) -> str:
    """Return deterministic JSON for hashing."""
    return json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)


def compute_record_hash(record: Mapping[str, object]) -> str:
    """Return the SHA-256 hash of ``record`` excluding ``record_hash``."""
    body = {k: v for k, v in record.items() if k != "record_hash"}
    return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


def _plain(value: object) -> object:
    """Convert dataclasses, enums and datetimes into JSON-safe values."""
    import dataclasses
    from enum import Enum

    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)
        }
    if isinstance(value, Enum):
        return _plain(value.value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


@dataclass(frozen=True, slots=True)
class AuditVerification:
    """Result of verifying an order audit log."""

    ok: bool
    records: int
    error: str | None = None


class OrderAuditLog:
    """Append-only hash-chained JSONL log of order lifecycle events."""

    def __init__(
        self,
        path: Path | str,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock_path = self._path.with_name(self._path.name + ".lock")
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))
        self._thread_lock = threading.Lock()

    @property
    def path(self) -> Path:
        """Return the log file path."""
        return self._path

    def append(
        self,
        event_type: str,
        payload: Mapping[str, object] | None = None,
        *,
        source: str = "apex",
        correlation_id: str = "",
    ) -> dict[str, object]:
        """Append one event durably and return the stored record."""
        with self._thread_lock, exclusive_file_lock(self._lock_path):
            records = list(self._read_unlocked())
            prev = str(records[-1]["record_hash"]) if records else GENESIS_HASH
            record: dict[str, object] = {
                "seq": len(records),
                "timestamp": self._clock().astimezone(UTC).isoformat(),
                "event_type": event_type,
                "source": source,
                "correlation_id": correlation_id,
                "payload": _plain(dict(payload or {})),
                "prev_hash": prev,
            }
            record["record_hash"] = compute_record_hash(record)
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(canonical_json(record) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            return record

    def _read_unlocked(self) -> Iterator[dict[str, object]]:
        if not self._path.exists():
            return
        with self._path.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    data = json.loads(line)
                    if not isinstance(data, dict):
                        msg = "audit log line is not a JSON object"
                        raise ValueError(msg)
                    yield data

    def read(self) -> list[dict[str, object]]:
        """Return all records in order."""
        with self._thread_lock, exclusive_file_lock(self._lock_path):
            return list(self._read_unlocked())

    def verify(self) -> AuditVerification:
        """Verify sequence continuity and hash linkage of the whole log."""
        prev = GENESIS_HASH
        count = 0
        try:
            records = self.read()
        except (ValueError, json.JSONDecodeError) as exc:
            return AuditVerification(False, 0, f"unreadable record: {exc}")
        for idx, rec in enumerate(records):
            if rec.get("seq") != idx:
                return AuditVerification(False, count, f"sequence break at {idx}")
            if rec.get("prev_hash") != prev:
                return AuditVerification(False, count, f"prev_hash mismatch at {idx}")
            if rec.get("record_hash") != compute_record_hash(rec):
                return AuditVerification(False, count, f"record_hash mismatch at {idx}")
            prev = str(rec["record_hash"])
            count += 1
        return AuditVerification(True, count)


@dataclass(frozen=True, slots=True)
class ReconstructedPosition:
    """Open position rebuilt from audit-log evidence alone."""

    ticket: str
    symbol: str
    side: str
    lots: float
    stop_price: float | None
    target_price: float | None


def reconstruct_open_positions(
    records: list[dict[str, object]],
) -> dict[str, ReconstructedPosition]:
    """Rebuild open broker positions from order audit log records.

    Entries are recognised from the ``order_send`` request logged in
    ``BROKER_CALL_BEFORE`` plus the matching ``ORDER_POST_SUBMIT_VERIFIED``
    result. Reduce-only closes remove the ticket named in the logged
    ``close_position`` request. ``POSITION_MODIFY_CONFIRMED`` updates stops.
    """
    open_positions: dict[str, ReconstructedPosition] = {}
    pending: dict[str, tuple[str, Mapping[str, object]]] = {}
    for rec in records:
        payload = rec.get("payload")
        if not isinstance(payload, Mapping):
            continue
        event = rec.get("event_type")
        if event == "BROKER_CALL_BEFORE":
            request = payload.get("request")
            if isinstance(request, Mapping):
                pending[str(payload.get("order_id"))] = (
                    str(payload.get("method")),
                    request,
                )
        elif event == "ORDER_POST_SUBMIT_VERIFIED":
            order_id = str(payload.get("order_id"))
            sent = pending.pop(order_id, None)
            if str(payload.get("status", "")).upper() not in (
                "FILLED",
                "PARTIALLY_FILLED",
            ):
                continue
            if payload.get("reduce_only"):
                if sent is not None and sent[1].get("position") is not None:
                    ticket_key = str(sent[1]["position"])
                    current = open_positions.get(ticket_key)
                    closed = float(str(sent[1].get("volume", 0.0) or 0.0))
                    if current is not None and closed + 1e-9 < current.lots:
                        open_positions[ticket_key] = ReconstructedPosition(
                            ticket=current.ticket,
                            symbol=current.symbol,
                            side=current.side,
                            lots=round(current.lots - closed, 8),
                            stop_price=current.stop_price,
                            target_price=current.target_price,
                        )
                    else:
                        open_positions.pop(ticket_key, None)
                continue
            ticket = payload.get("broker_order_id")
            if ticket is None:
                continue
            req: Mapping[str, object] = sent[1] if sent is not None else {}
            fills = payload.get("fills")
            lots = 0.0
            if isinstance(fills, list):
                lots = sum(
                    float(str(f.get("lots", 0.0)))
                    for f in fills
                    if isinstance(f, Mapping)
                )
            sl = req.get("sl")
            tp = req.get("tp")
            open_positions[str(ticket)] = ReconstructedPosition(
                ticket=str(ticket),
                symbol=str(req.get("symbol", "")),
                side="LONG" if int(str(req.get("type", 0))) == 0 else "SHORT",
                lots=lots or float(str(req.get("volume", 0.0))),
                stop_price=float(str(sl)) if sl else None,
                target_price=float(str(tp)) if tp else None,
            )
        elif event == "POSITION_MODIFY_CONFIRMED":
            ticket = str(payload.get("position_id"))
            current = open_positions.get(ticket)
            stop = payload.get("broker_stop_after")
            if current is not None:
                open_positions[ticket] = ReconstructedPosition(
                    ticket=ticket,
                    symbol=current.symbol,
                    side=current.side,
                    lots=current.lots,
                    stop_price=(
                        float(str(stop)) if isinstance(stop, int | float) else None
                    ),
                    target_price=current.target_price,
                )
    return open_positions


@dataclass(frozen=True, slots=True)
class OriginRecord:
    """Originating order, intent and strategy for a broker comment or ticket."""

    client_order_id: str
    intent_id: str
    strategy_id: str
    comment: str
    ticket: str | None


def reconstruct_origins(
    records: list[dict[str, object]],
) -> dict[str, OriginRecord]:
    """Map MT5 comments (``apex:<id>``) and tickets to their originating intent.

    Built only from ``BROKER_CALL_BEFORE`` entry requests and the matching
    ``ORDER_POST_SUBMIT_VERIFIED`` ticket, so a restarted adapter can recover
    the strategy behind a broker position whose comment is an idempotency key.
    Keys are both the comment and, when known, ``ticket:<ticket>``.
    """
    by_order: dict[str, OriginRecord] = {}
    origins: dict[str, OriginRecord] = {}
    for rec in records:
        payload = rec.get("payload")
        if not isinstance(payload, Mapping):
            continue
        event = rec.get("event_type")
        if event == "BROKER_CALL_BEFORE" and payload.get("method") == "order_send":
            if payload.get("reduce_only"):
                continue
            request = payload.get("request")
            comment = str(payload.get("comment") or "")
            if not comment and isinstance(request, Mapping):
                comment = str(request.get("comment") or "")
            order_id = str(payload.get("order_id"))
            origin = OriginRecord(
                client_order_id=order_id,
                intent_id=str(payload.get("intent_id") or ""),
                strategy_id=str(payload.get("strategy_id") or ""),
                comment=comment,
                ticket=None,
            )
            by_order[order_id] = origin
            if comment:
                origins[comment] = origin
        elif event == "ORDER_POST_SUBMIT_VERIFIED" and not payload.get("reduce_only"):
            found = by_order.get(str(payload.get("order_id")))
            ticket = payload.get("broker_order_id")
            if found is None or ticket is None:
                continue
            bound = OriginRecord(
                client_order_id=found.client_order_id,
                intent_id=found.intent_id,
                strategy_id=found.strategy_id,
                comment=found.comment,
                ticket=str(ticket),
            )
            if found.comment:
                origins[found.comment] = bound
            origins[f"ticket:{ticket}"] = bound
    return origins
