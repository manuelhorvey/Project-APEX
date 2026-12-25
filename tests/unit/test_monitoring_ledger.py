"""Tests for apex.monitoring ledger store and off-box anchoring."""

from __future__ import annotations

import json
import multiprocessing as mp
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest

from apex.monitoring.anchor import (
    AnchorError,
    LocalFileAnchorBackend,
    SecretGistAnchorBackend,
    anchor_ledgers,
    build_heads_manifest,
    verify_against_manifest,
    verify_shadow_anchors,
)
from apex.monitoring.ledger import (
    HashChainedLedgerStore,
    LedgerIntegrityError,
    read_ledger_records,
    verify_ledger_file,
)

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "tests" / "fixtures" / "ops_shadow_ledgers"
LIVE_SRC = REPO / "research" / "live" / "src"


def _shadow_copy(tmp_path: Path) -> Path:
    shadow = tmp_path / "shadow"
    shutil.copytree(FIXTURES, shadow / "ledgers")
    return shadow


@pytest.mark.integration
def test_existing_apexlive_ledgers_verify_with_parity(tmp_path: Path) -> None:
    sys.path.insert(0, str(LIVE_SRC))
    try:
        from apexlive import anchor as live_anchor  # type: ignore[import-not-found]
        from apexlive import ledger as live_ledger
    finally:
        sys.path.remove(str(LIVE_SRC))
    shadow = _shadow_copy(tmp_path)
    files = sorted((shadow / "ledgers").glob("*.jsonl"))
    assert len(files) == 11
    for p in files:
        ours = verify_ledger_file(p)
        theirs = live_ledger.verify_ledger(p)
        assert ours.valid and theirs.valid, p.name
        assert ours.record_count == theirs.record_count
        assert ours.decision_count == theirs.decision_count
        assert ours.last_hash == theirs.last_hash
        assert ours.forecast_commit_sha == theirs.forecast_commit_sha
    fixed = datetime(2026, 12, 25, tzinfo=UTC)
    ours_m = build_heads_manifest(shadow, now_utc=fixed)
    theirs_m = live_anchor.build_heads_manifest(shadow, now_utc=fixed)
    assert ours_m == theirs_m
    assert verify_against_manifest(shadow, theirs_m) == (True, [])
    assert live_anchor.verify_against_manifest(shadow, ours_m) == (True, [])


@pytest.mark.integration
def test_append_to_existing_ledger_is_readable_by_apexlive(tmp_path: Path) -> None:
    sys.path.insert(0, str(LIVE_SRC))
    try:
        from apexlive import ledger as live_ledger
    finally:
        sys.path.remove(str(LIVE_SRC))
    shadow = _shadow_copy(tmp_path)
    p = shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl"
    before = p.read_bytes()
    store = HashChainedLedgerStore(p)
    rec = store.append_record("kill_switch", {"action": "ACTIVATE", "reason": "test"})
    assert p.read_bytes().startswith(before)
    theirs = live_ledger.verify_ledger(p)
    assert theirs.valid
    assert theirs.last_hash == rec["record_hash"]
    # apexlive writer can continue the chain after our append
    live = live_ledger.HashChainLedger(p)
    live.append_event("book_suspension", {"action": "SUSPEND"})
    assert verify_ledger_file(p).valid
    assert verify_ledger_file(p).record_count == theirs.record_count + 1


@pytest.mark.unit
def test_domain_event_append_roundtrip(tmp_path: Path) -> None:
    from apex.domain import LedgerEvent

    store = HashChainedLedgerStore(tmp_path / "l.jsonl")
    store.write_header({"config_id": "X"})
    ev = store.append(
        LedgerEvent(
            sequence=0,
            event_type="decision",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            payload={"equity_usd": 500.0},
            correlation_id="cid",
        )
    )
    assert ev.sequence == 1
    assert ev.prev_hash != "" and ev.event_hash != ""
    assert store.verify_chain()
    assert store.head() == (2, ev.event_hash)
    with pytest.raises(ValueError):
        store.append(
            LedgerEvent(
                sequence=0,
                event_type="decision",
                timestamp=datetime.now(UTC),
                payload={"seq": 9},
            )
        )
    with pytest.raises(ValueError):
        store.append_record("header", {})
    with pytest.raises(ValueError):
        store.append_record("decision", {"record_hash": "x"})
    assert store.write_header({"config_id": "Y"})["config_id"] == "X"


def _worker(path: str, n: int) -> None:
    store = HashChainedLedgerStore(Path(path))
    for i in range(n):
        store.append_record("decision", {"i": i})


@pytest.mark.integration
def test_multiprocess_appends_keep_chain_intact(tmp_path: Path) -> None:
    p = tmp_path / "mp.jsonl"
    HashChainedLedgerStore(p).write_header({"config_id": "MP"})
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=_worker, args=(str(p), 25)) for _ in range(4)]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join(60)
        assert pr.exitcode == 0
    ver = verify_ledger_file(p)
    assert ver.valid, ver.error
    assert ver.record_count == 1 + 100


@pytest.mark.failure
@pytest.mark.parametrize("mode", ["tamper", "truncate_line", "delete_middle", "torn"])
def test_chain_tampering_detected(tmp_path: Path, mode: str) -> None:
    p = tmp_path / "t.jsonl"
    store = HashChainedLedgerStore(p)
    store.write_header({"config_id": "T"})
    for i in range(4):
        store.append_record("decision", {"i": i})
    lines = p.read_text().splitlines(keepends=True)
    if mode == "tamper":
        rec = json.loads(lines[2])
        rec["i"] = 99
        lines[2] = json.dumps(rec) + "\n"
    elif mode == "truncate_line":
        lines = lines[:-1]
    elif mode == "delete_middle":
        del lines[2]
    else:
        lines[-1] = lines[-1][:-5]
    p.write_text("".join(lines))
    if mode == "truncate_line":
        # A clean tail truncation leaves a valid chain: only anchors reveal it.
        assert verify_ledger_file(p).valid
        return
    assert not verify_ledger_file(p).valid
    with pytest.raises(LedgerIntegrityError):
        store.append_record("decision", {"i": 5})


@pytest.mark.failure
def test_missing_and_empty_ledgers_invalid(tmp_path: Path) -> None:
    assert not verify_ledger_file(tmp_path / "nope.jsonl").valid
    (tmp_path / "e.jsonl").write_text("")
    assert not verify_ledger_file(tmp_path / "e.jsonl").valid
    (tmp_path / "h.jsonl").write_text('{"record_type":"decision"}\n')
    assert not verify_ledger_file(tmp_path / "h.jsonl").valid
    (tmp_path / "b.jsonl").write_text("not json\n")
    assert not verify_ledger_file(tmp_path / "b.jsonl").valid
    (tmp_path / "a.jsonl").write_text("[1]\n")
    assert not verify_ledger_file(tmp_path / "a.jsonl").valid


@pytest.mark.integration
def test_anchor_roundtrip_and_growth_ok(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    backend = LocalFileAnchorBackend(tmp_path / "anchors")
    anchor_ledgers(shadow, backend)
    p = shadow / "ledgers" / "T09_BTC_D1_CENT.jsonl"
    HashChainedLedgerStore(p).append_record(
        "decision",
        {"equity_usd": 500.0, "bar_open_time_utc": "x", "bar_close_time_utc": "x"},
    )
    anchor_ledgers(shadow, backend)
    res = verify_shadow_anchors(shadow, backend)
    assert res.ok, res.errors
    assert res.anchors_checked == 2


@pytest.mark.failure
def test_anchor_detects_truncation_even_after_reanchor(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    backend = LocalFileAnchorBackend(tmp_path / "anchors")
    anchor_ledgers(shadow, backend)
    p = shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl"
    lines = p.read_text().splitlines(keepends=True)
    p.write_text("".join(lines[:-2]))
    res = verify_shadow_anchors(shadow, backend)
    assert not res.ok
    assert any("TRUNCATION_DETECTED" in e for e in res.errors)
    # Re-anchoring a valid-but-truncated chain must not erase the older anchor.
    anchor_ledgers(shadow, backend)
    res2 = verify_shadow_anchors(shadow, backend)
    assert not res2.ok
    assert any("TRUNCATION_DETECTED" in e for e in res2.errors)


@pytest.mark.failure
def test_anchor_detects_rewrite_and_missing(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    backend = LocalFileAnchorBackend(tmp_path / "anchors")
    anchor_ledgers(shadow, backend)
    p = shadow / "ledgers" / "T09_BTC_H4_CENT.jsonl"
    recs = read_ledger_records(p)
    p.unlink()
    store = HashChainedLedgerStore(p)
    store.write_header({"config_id": "rewritten"})
    for r in recs[1:]:
        store.append_record(str(r["record_type"]), {"changed": True})
    res = verify_shadow_anchors(shadow, backend)
    assert any("REWRITE_DETECTED" in e for e in res.errors)
    (shadow / "ledgers" / "T09_BTC_D1_CENT.jsonl").unlink()
    res = verify_shadow_anchors(shadow, backend)
    assert any("MISSING_LEDGER" in e for e in res.errors)


@pytest.mark.failure
def test_anchor_refuses_invalid_and_empty(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    backend = LocalFileAnchorBackend(tmp_path / "anchors")
    p = shadow / "ledgers" / "T09_BTC_D1_CENT.jsonl"
    p.write_text(p.read_text() + "{bad\n")
    with pytest.raises(AnchorError):
        anchor_ledgers(shadow, backend)
    with pytest.raises(AnchorError):
        anchor_ledgers(tmp_path / "empty", backend)
    res = verify_shadow_anchors(shadow, backend)
    assert not res.ok  # no anchors yet -> fail closed


@pytest.mark.failure
def test_manifest_malformed_entries(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    assert verify_against_manifest(shadow, {"ledgers": {}})[0] is False
    ok, errs = verify_against_manifest(shadow, {"ledgers": {"X": "bad"}})
    assert not ok and "MALFORMED_ANCHOR" in errs[0]
    ok, errs = verify_against_manifest(
        shadow, {"ledgers": {"T09_BTC_D1_CENT": {"record_count": "x"}}}
    )
    assert not ok
    ok, errs = verify_against_manifest(
        shadow,
        {
            "ledgers": {
                "T09_BTC_D1_CENT": {"record_count": 1, "head_hash": "a", "valid": False}
            }
        },
    )
    assert not ok and "ANCHORED_WHILE_INVALID" in errs[0]


class _FakeGh:
    def __init__(self) -> None:
        self.revisions: list[dict[str, str]] = []
        self.calls: list[list[str]] = []

    def __call__(self, args: Sequence[str], stdin: str | None) -> str:
        a = list(args)
        self.calls.append(a)
        if a[1:3] == ["gist", "create"]:
            files = {Path(x).name: Path(x).read_text() for x in a[5:]}
            assert "--public" not in a
            self.revisions.append(files)
            return "https://gist.github.com/manuelhorvey/abc123\n"
        if a[1] == "api" and "-X" in a:
            payload = json.loads(Path(a[a.index("--input") + 1]).read_text())
            self.revisions.append(
                {k: v["content"] for k, v in payload["files"].items()}
            )
            return "https://gist.github.com/abc123\n"
        if a[1] == "api" and a[2].count("/") == 2:
            return json.dumps([f"v{i}" for i in range(len(self.revisions))][::-1])
        if a[1] == "api":
            idx = int(a[2].rsplit("/", 1)[-1][1:])
            return self.revisions[idx].get("heads_manifest.json", "")
        if a[1:3] == ["gist", "view"]:
            return self.revisions[-1]["heads_manifest.json"]
        raise AssertionError(a)


@pytest.mark.integration
def test_secret_gist_backend_with_fake_gh(tmp_path: Path) -> None:
    shadow = _shadow_copy(tmp_path)
    gh = _FakeGh()
    id_file = shadow / "anchor_gist_id.txt"
    backend = SecretGistAnchorBackend(gist_id_file=id_file, runner=gh)
    assert backend.resolve_gist_id() is None
    anchor_ledgers(shadow, backend)
    assert id_file.read_text().strip() == "abc123"
    assert (id_file.stat().st_mode & 0o777) == 0o600
    HashChainedLedgerStore(shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl").append_record(
        "config_change", {"reason": "x"}
    )
    anchor_ledgers(shadow, backend)
    assert len(gh.revisions) == 2
    res = verify_shadow_anchors(shadow, backend)
    assert res.ok and res.anchors_checked == 2
    p = shadow / "ledgers" / "T09_BTC_H1_CENT.jsonl"
    p.write_text("".join(p.read_text().splitlines(keepends=True)[:2]))
    assert not verify_shadow_anchors(shadow, backend).ok


@pytest.mark.failure
def test_gist_backend_without_id_fails_closed(tmp_path: Path) -> None:
    backend = SecretGistAnchorBackend(runner=_FakeGh())
    res = verify_shadow_anchors(tmp_path, backend)
    assert not res.ok
