"""Live runtime for the equal-weight shadow portfolio (paper only)."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from apexbt.config import recommended_risk_config

from apexlive import research_strategies as rs
from apexlive.feed import DataFeedAdapter, FeedBar, validate_bars
from apexlive.ledger import HashChainLedger
from apexlive.portfolio import EqualWeightPortfolioBook, PortfolioSlot
from apexlive.registry import (
    BTC_SWAP_15,
    MT5_PRICE_SOURCE,
    NZDJPY_SWAP,
    SHADOW_FORECAST_COMMIT_SHA,
    SHADOW_FORECAST_FILE,
    XAUUSD_SWAP,
    StrategySpec,
    build_config_backtest_config,
    load_profile_for_spec,
)

LOGGER = logging.getLogger("apexlive.portfolio")

PORTFOLIO_ID = "PORTFOLIO_EQW_M6"
WARMUP_BARS = 700

SLOT_DEFS: list[dict[str, Any]] = [
    {
        "slot_id": "BTC_T09_H4_STOP3",
        "symbol": "BTCUSD",
        "profile_id": "exness-standard-cent",
        "feed": "binance",
        "swap": BTC_SWAP_15,
        "builder": rs.build_btc_t09_replica_stop3,
        "aux": (),
    },
    {
        "slot_id": "XAU_T09_H4",
        "symbol": "XAUUSD",
        "profile_id": "exness-standard-cent",
        "feed": "mt5",
        "swap": XAUUSD_SWAP,
        "builder": rs.build_xau_t09,
        "aux": (),
    },
    {
        "slot_id": "NZDJPY_SQZ_H4",
        "symbol": "NZDJPY",
        "profile_id": "exness-standard",
        "feed": "mt5",
        "swap": NZDJPY_SWAP,
        "builder": rs.build_nzdjpy_squeeze,
        "aux": ("USDJPY",),
    },
    {
        "slot_id": "BTC_ROC_EXITS_H4",
        "symbol": "BTCUSD",
        "profile_id": "exness-standard-cent",
        "feed": "binance",
        "swap": BTC_SWAP_15,
        "builder": rs.build_btc_roc,
        "aux": (),
    },
]


def _slot_spec(d: dict[str, Any]) -> StrategySpec:
    return StrategySpec(
        config_id=d["slot_id"],
        strategy_id=d["slot_id"],
        symbol=d["symbol"],
        timeframe="H4",
        profile_id=d["profile_id"],
        params={},
        warmup_bars=WARMUP_BARS,
        status="portfolio_slot",
        builder=d["builder"],
        swap=d["swap"],
    )


def build_portfolio_book(ledger: HashChainLedger | None) -> EqualWeightPortfolioBook:
    slots: list[PortfolioSlot] = []
    for d in SLOT_DEFS:
        spec = _slot_spec(d)
        cfg = build_config_backtest_config(spec)
        # Portfolio-level risk authority: owner limits + rolling 5d 4% / 20d 6% breaker.
        cfg = replace(cfg, risk=recommended_risk_config())
        slots.append(
            PortfolioSlot(
                slot_id=d["slot_id"],
                symbol=d["symbol"],
                profile=load_profile_for_spec(spec),
                config=cfg,
                strategy=d["builder"](),
                aux_symbols=tuple(d["aux"]),
            )
        )
    return EqualWeightPortfolioBook(slots=slots, ledger=ledger, slot_risk_pct=0.005)


class PortfolioRuntime:
    def __init__(
        self,
        *,
        output_dir: Any,
        feeds: dict[str, DataFeedAdapter],
        code_commit_sha: str | None,
    ) -> None:
        from pathlib import Path

        self.output_dir = Path(output_dir)
        self.feeds = feeds
        self.ledger = HashChainLedger(self.output_dir / "ledgers" / f"{PORTFOLIO_ID}.jsonl")
        self.ledger.write_header(
            config_id=PORTFOLIO_ID,
            strategy_name="M6_EQUAL_WEIGHT",
            profile_id="mixed: cent slots + NZDJPY on exness-standard (USD)",
            symbol="PORTFOLIO",
            timeframe="H4",
            params={
                d["slot_id"]: {"symbol": d["symbol"], "profile": d["profile_id"]} for d in SLOT_DEFS
            },
            initial_equity_usd=500.0,
            forecast_commit_sha=SHADOW_FORECAST_COMMIT_SHA,
            code_commit_sha=code_commit_sha,
            extra={
                "forecast_id": PORTFOLIO_ID,
                "forecast_file": f"research/live/forecasts/{SHADOW_FORECAST_FILE}",
                "slot_risk_pct": 0.005,
                "owner_limits": {
                    "max_risk_per_trade": 0.01,
                    "max_concurrent_positions": 4,
                    "max_aggregate_open_risk": 0.02,
                    "daily_dd_halt": 0.025,
                },
                "rolling_dd_breaker": [[5, 0.04], [20, 0.06]],
                "price_sources": {
                    "BTCUSD": "binance_public BTCUSDT spot klines",
                    "XAUUSD": MT5_PRICE_SOURCE,
                    "NZDJPY": MT5_PRICE_SOURCE,
                    "USDJPY": MT5_PRICE_SOURCE,
                },
                "orders": "none (paper shadow only)",
            },
        )
        self.book = build_portfolio_book(self.ledger)
        self.initialized = False
        self.series: dict[str, dict[datetime, FeedBar]] = {}

    def _fetch(self, symbol: str, feed_name: str, since: datetime | None) -> None:
        feed = self.feeds[feed_name]
        if since is None:
            bars = feed.fetch_closed_bars(symbol, "H4", limit=WARMUP_BARS + 10)
        else:
            bars = feed.fetch_closed_bars(
                symbol, "H4", start_time=since - timedelta(days=7), limit=WARMUP_BARS + 60
            )
        cleaned, _ = validate_bars(bars, "H4")
        store = self.series.setdefault(symbol, {})
        for b in cleaned:
            store[b.open_time.astimezone(UTC)] = b

    def _refresh(self, since: datetime | None) -> None:
        seen: set[tuple[str, str]] = set()
        for d in SLOT_DEFS:
            key = (d["symbol"], d["feed"])
            if key not in seen:
                seen.add(key)
                self._fetch(d["symbol"], d["feed"], since)
            for aux in d["aux"]:
                if (aux, d["feed"]) not in seen:
                    seen.add((aux, d["feed"]))
                    self._fetch(aux, d["feed"], since)

    def _timeline(self) -> list[datetime]:
        ts: set[datetime] = set()
        for d in SLOT_DEFS:
            ts.update(self.series.get(d["symbol"], {}).keys())
        return sorted(ts)

    def _slice(self, ts: datetime) -> list[FeedBar]:
        out: list[FeedBar] = []
        syms: list[str] = []
        for d in SLOT_DEFS:
            for s in (d["symbol"], *d["aux"]):
                if s not in syms:
                    syms.append(s)
        for s in syms:
            b = self.series.get(s, {}).get(ts)
            if b is not None:
                out.append(b)
        traded = {d["symbol"] for d in SLOT_DEFS}
        if not any(b.symbol.upper() in traded for b in out):
            return []
        return out

    def _aux_only_context(self, ts: datetime) -> None:
        traded = {d["symbol"] for d in SLOT_DEFS}
        for s, store in self.series.items():
            if s not in traded and ts in store:
                self.book.ingest_context_bar(store[ts])

    def poll(self) -> int:
        if not self.initialized:
            return self._bootstrap()
        last = self.book.last_processed_open_time()
        self._refresh(last)
        count = 0
        for ts in self._timeline():
            if last is not None and ts <= last:
                continue
            sl = self._slice(ts)
            if not sl:
                self._aux_only_context(ts)
                continue
            self.book.on_bars(sl, record_to_ledger=True)
            count += 1
        return count

    def _bootstrap(self) -> int:
        self._refresh(None)
        timeline = self._timeline()
        if not timeline:
            LOGGER.warning("No bars for portfolio bootstrap")
            return 0
        logged = {
            datetime.fromisoformat(str(r["bar_open_time_utc"])).astimezone(UTC)
            for r in self.ledger.read_records()
            if r.get("record_type") == "decision"
        }
        count = 0
        if not logged:
            for ts in timeline[:-1]:
                sl = self._slice(ts)
                if sl:
                    self.book.warmup(sl)
                else:
                    self._aux_only_context(ts)
            sl = self._slice(timeline[-1])
            if sl:
                self.book.on_bars(sl, record_to_ledger=True)
                count = 1
        else:
            first = min(logged)
            for ts in timeline:
                sl = self._slice(ts)
                if ts < first:
                    if sl:
                        self.book.warmup(sl)
                    else:
                        self._aux_only_context(ts)
                    continue
                if not sl:
                    self._aux_only_context(ts)
                    continue
                if ts in logged:
                    self.book.on_bars(sl, record_to_ledger=False)
                else:
                    self.book.on_bars(sl, record_to_ledger=True)
                    count += 1
        self.initialized = True
        LOGGER.info("Bootstrapped %s: %d timeline bars", PORTFOLIO_ID, len(timeline))
        return count
