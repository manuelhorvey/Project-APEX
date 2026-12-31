"""Unit tests for opt-in Tier-1 shadow portfolio profiles."""

from __future__ import annotations

from pathlib import Path

import pytest

from apex.runtime.config import (
    MonitoringRuntimeConfig,
    RuntimeConfig,
    load_runtime_config,
)
from apex.runtime.shadow_profiles import (
    CORE_8_BOOK_IDS,
    EIGHT_BOOK_STATIC_INVOL_1PCT,
    TEN_BOOK_ERC_CENT_500,
    core_8_books,
    ten_book_books,
)
from apex.strategies.mean_reversion import (
    AUDCAD_H4_MR_STRATEGY_ID,
    GBPAUD_H4_MR_STRATEGY_ID,
)


@pytest.mark.unit
def test_core_8_and_ten_book_membership() -> None:
    core = core_8_books(slot_risk_pct=0.01)
    ten = ten_book_books()
    assert tuple(book.book_id for book in core) == CORE_8_BOOK_IDS
    assert len(ten) == 10
    assert ten[-2].strategy_id == AUDCAD_H4_MR_STRATEGY_ID
    assert ten[-1].strategy_id == GBPAUD_H4_MR_STRATEGY_ID
    assert {book.broker_profile for book in ten} == {"exness-standard-cent"}
    assert all(book.slot_risk_pct == 0.005 for book in ten)


@pytest.mark.unit
def test_load_runtime_config_expands_ten_book_erc_profile(tmp_path: Path) -> None:
    path = tmp_path / "ten-book.yaml"
    path.write_text(
        "schema_version: '1.0'\n"
        "shadow_profile: ten_book_erc_cent_500\n"
        "monitoring:\n"
        f"  state_dir: {tmp_path / 'state'}\n",
        encoding="utf-8",
    )
    cfg = load_runtime_config(path)
    assert cfg.shadow_profile == TEN_BOOK_ERC_CENT_500
    assert cfg.initial_equity_usd == 500.0
    assert cfg.broker_profile == "exness-standard-cent"
    assert cfg.portfolio_sizing.mode == "risk_parity_erc"
    assert cfg.portfolio_sizing.base_risk_pct == 0.005
    assert cfg.portfolio_sizing.suspended_books == ("T09_BTC_H1_CENT",)
    assert cfg.regime.hysteresis_band == 0.15
    assert cfg.regime.vol_contraction_half_size is True
    assert cfg.pretrade_hygiene.enabled is True
    assert cfg.pretrade_hygiene.spread_caps_points["USDJPY"] == 15.0
    assert cfg.trade_management_enabled is False
    assert cfg.execution_safety.live_broker_enabled is False
    assert cfg.risk.limits.max_currency_risk_pct == 1.5
    assert cfg.risk.limits.daily_drawdown_halt_pct == 2.5
    assert cfg.risk.limits.rolling_drawdown_action == "hard"
    assert cfg.risk.limits.rolling_5d_drawdown_halt_pct == 4.0
    assert cfg.risk.limits.rolling_20d_drawdown_halt_pct == 6.0
    assert len(cfg.books) == 10
    assert "T09_BTC_H1_CENT" in {book.book_id for book in cfg.books}


@pytest.mark.unit
def test_eight_book_static_invvol_profile_is_selectable(tmp_path: Path) -> None:
    path = tmp_path / "eight-book.yaml"
    path.write_text(
        "schema_version: '1.0'\n"
        "shadow_profile: eight_book_static_invvol_1pct\n"
        "monitoring:\n"
        f"  state_dir: {tmp_path / 'state'}\n",
        encoding="utf-8",
    )
    cfg = load_runtime_config(path)
    assert cfg.shadow_profile == EIGHT_BOOK_STATIC_INVOL_1PCT
    assert cfg.portfolio_sizing.mode == "inverse_volatility"
    assert cfg.portfolio_sizing.base_risk_pct == 0.01
    assert cfg.portfolio_sizing.lookback_mode == "static"
    assert len(cfg.books) == 8
    assert cfg.regime.hysteresis_band == 0.0
    assert cfg.pretrade_hygiene.enabled is False


@pytest.mark.unit
def test_default_runtime_config_keeps_equal_weight(tmp_path: Path) -> None:
    cfg = RuntimeConfig(
        monitoring=MonitoringRuntimeConfig(state_dir=str(tmp_path / "state")),
        books=core_8_books(slot_risk_pct=0.005)[:1],
    )
    assert cfg.shadow_profile is None
    assert cfg.portfolio_sizing.mode == "equal_weight"
    assert cfg.regime.hysteresis_band == 0.0
    assert cfg.regime.vol_contraction_half_size is False
    assert cfg.pretrade_hygiene.enabled is False
