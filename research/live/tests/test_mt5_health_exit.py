import sys

import pytest

from apexlive import mt5_client


@pytest.mark.parametrize(
    ("ok", "detail", "expected"),
    [
        (True, "ok", 0),
        (False, "terminal reports connected=False", 3),
        (False, "sync_request_timeout", 1),
        (False, "symbol_info_tick(BTCUSD) returned None", 1),
    ],
)
def test_health_check_exit_codes(
    monkeypatch: pytest.MonkeyPatch, ok: bool, detail: str, expected: int
) -> None:
    monkeypatch.setattr(sys, "argv", ["mt5_client", "--health-check"])
    monkeypatch.setattr(mt5_client, "check_bridge_health", lambda **_: (ok, detail))
    with pytest.raises(SystemExit) as exc:
        mt5_client.main()
    assert exc.value.code == expected
