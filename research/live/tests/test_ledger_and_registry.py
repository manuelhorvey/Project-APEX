"""Unit tests for apexlive.ledger and apexlive.registry."""

from __future__ import annotations

import json
from pathlib import Path

from apexlive.ledger import HashChainLedger, verify_ledger
from apexlive.registry import default_registry


def test_default_registry_contains_three_t09_configs() -> None:
    reg = default_registry()
    ids = [s.config_id for s in reg.list_specs()]
    assert ids == ["T09_BTC_D1_CENT", "T09_BTC_H1_CENT", "T09_BTC_H4_CENT"]
    strat = reg.build("T09_BTC_H1_CENT")
    assert strat.params()["mode"] == "long_only"
    assert strat.params()["channels"] == [48, 96, 192, 384]


def test_hash_chain_ledger_roundtrip_resume_and_tamper_detection(tmp_path: Path) -> None:
    ledger_path = tmp_path / "decisions.jsonl"
    ledger = HashChainLedger(ledger_path)
    ledger.write_header(
        config_id="T09_BTC_D1_CENT",
        strategy_name="T09_BTC_DONCHIAN_ENSEMBLE",
        profile_id="exness-standard-cent",
        symbol="BTCUSD",
        timeframe="D1",
        params={"channels": [10, 20, 40, 80]},
        initial_equity_usd=500.0,
        forecast_commit_sha="abc1234",
    )
    ledger.append_decision({"equity_usd": 500.0, "signals": []})
    ledger.append_decision({"equity_usd": 501.25, "signals": [{"direction": 1}]})

    res = verify_ledger(ledger_path)
    assert res.valid
    assert res.record_count == 3
    assert res.decision_count == 2
    assert res.forecast_commit_sha == "abc1234"

    # Resume existing ledger and append one more decision
    resumed = HashChainLedger(ledger_path)
    resumed.append_decision({"equity_usd": 502.5, "signals": []})
    res2 = verify_ledger(ledger_path)
    assert res2.valid
    assert res2.record_count == 4
    assert res2.decision_count == 3

    # Tamper with line 2 equity_usd -> verification must fail
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[1])
    tampered["equity_usd"] = 999.0
    lines[1] = json.dumps(tampered)
    ledger_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    bad = verify_ledger(ledger_path)
    assert not bad.valid
    assert bad.error is not None
    assert "tampered" in bad.error
