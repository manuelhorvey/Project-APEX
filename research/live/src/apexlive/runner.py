"""Persistent Engine 02 live shadow runner managing multiple registered strategy configs."""

from __future__ import annotations

import json
import logging
import signal
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from apexbt.broker import BrokerProfile, load_profile
from apexbt.config import ResearchOverrides

from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import BarStore, DataFeedAdapter, FeedBar, validate_bars
from apexlive.ledger import HashChainLedger
from apexlive.monitor import evaluate_shadow_dir, render_daily_summary_markdown
from apexlive.registry import (
    StrategyRegistry,
    build_btc_cent_backtest_config,
    default_registry,
)

LOGGER = logging.getLogger("apexlive.runner")


class _ConfigRuntime:
    def __init__(
        self,
        *,
        config_id: str,
        symbol: str,
        timeframe: str,
        warmup_bars: int,
        loop: ShadowDecisionLoop,
        ledger: HashChainLedger,
    ) -> None:
        self.config_id = config_id
        self.symbol = symbol
        self.timeframe = timeframe
        self.warmup_bars = warmup_bars
        self.loop = loop
        self.ledger = ledger
        self.initialized = False


class ShadowService:
    """Runs one or more registered strategies in live shadow mode (no orders, no broker)."""

    def __init__(
        self,
        *,
        output_dir: Path,
        profile_path: Path,
        forecast_path: Path,
        forecast_commit_sha: str,
        feed: DataFeedAdapter,
        config_ids: list[str] | None = None,
        registry: StrategyRegistry | None = None,
        code_commit_sha: str | None = None,
    ) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        (self.output_dir / "ledgers").mkdir(parents=True, exist_ok=True)
        (self.output_dir / "reports").mkdir(parents=True, exist_ok=True)

        self.profile_path = Path(profile_path)
        self.forecast_path = Path(forecast_path)
        self.forecast_commit_sha = forecast_commit_sha
        self.code_commit_sha = code_commit_sha
        self.feed = feed
        self.registry = registry or default_registry()
        self.store = BarStore(self.output_dir / "bars")
        self.profile: BrokerProfile = load_profile(
            self.profile_path,
            overrides=ResearchOverrides(volume_step_fallback=0.01),
        )

        selected = config_ids or [s.config_id for s in self.registry.list_specs()]
        self.runtimes: dict[str, _ConfigRuntime] = {}
        for cid in selected:
            spec = self.registry.get(cid)
            bt_cfg = build_btc_cent_backtest_config(spec.timeframe)
            ledger = HashChainLedger(self.output_dir / "ledgers" / f"{cid}.jsonl")
            ledger.write_header(
                config_id=spec.config_id,
                strategy_name=spec.strategy_id,
                profile_id=self.profile.profile_id,
                symbol=spec.symbol,
                timeframe=spec.timeframe,
                params=spec.params,
                initial_equity_usd=bt_cfg.risk.initial_equity_usd,
                forecast_commit_sha=self.forecast_commit_sha,
                code_commit_sha=self.code_commit_sha,
                extra={"feed_source": self.feed.source_name},
            )
            loop = ShadowDecisionLoop(
                profile=self.profile,
                config=bt_cfg,
                strategy=spec.builder(),
                ledger=ledger,
            )
            self.runtimes[cid] = _ConfigRuntime(
                config_id=cid,
                symbol=spec.symbol,
                timeframe=spec.timeframe,
                warmup_bars=spec.warmup_bars,
                loop=loop,
                ledger=ledger,
            )

        self._stop_requested = False

    def request_stop(self) -> None:
        self._stop_requested = True

    def _bootstrap_runtime(self, rt: _ConfigRuntime) -> int:
        """Backfill warmup bars and replay any prior ledger bars without duplicating entries."""
        raw_bars = self.feed.fetch_closed_bars(rt.symbol, rt.timeframe, limit=rt.warmup_bars + 10)
        skew = self.feed.measure_clock_skew_ms()
        cleaned, dq = validate_bars(raw_bars, rt.timeframe, clock_skew_ms=skew)
        if not cleaned:
            LOGGER.warning("No bars returned during bootstrap for %s", rt.config_id)
            return 0
        self.store.upsert_bars(cleaned, export_parquet=True)
        LOGGER.info(
            "Bootstrapped %s (%s %s): %d closed bars, gaps=%d, skew=%.0fms",
            rt.config_id,
            rt.symbol,
            rt.timeframe,
            dq.total_bars,
            len(dq.gaps),
            skew,
        )

        existing_records = rt.ledger.read_records()
        existing_decisions = [r for r in existing_records if r.get("record_type") == "decision"]
        existing_open_times = {
            datetime.fromisoformat(str(d["bar_open_time_utc"])).astimezone(UTC)
            for d in existing_decisions
        }

        logged_now = 0
        if not existing_open_times:
            for bar in cleaned[:-1]:
                rt.loop.warmup_bar(bar)
            rt.loop.on_closed_bar(cleaned[-1], record_to_ledger=True)
            logged_now = 1
        else:
            first_logged = min(existing_open_times)
            for bar in cleaned:
                if bar.open_time < first_logged:
                    rt.loop.warmup_bar(bar)
                elif bar.open_time in existing_open_times:
                    rt.loop.on_closed_bar(bar, record_to_ledger=False)
                else:
                    rt.loop.on_closed_bar(bar, record_to_ledger=True)
                    logged_now += 1

        rt.initialized = True
        return logged_now

    def _poll_runtime(self, rt: _ConfigRuntime) -> int:
        if not rt.initialized:
            return self._bootstrap_runtime(rt)

        last_ts = rt.loop.last_processed_open_time(rt.symbol)
        new_bars: list[FeedBar] = self.feed.poll_new_closed_bars(
            rt.symbol,
            rt.timeframe,
            last_open_time=last_ts,
            warmup_bars=rt.warmup_bars,
        )
        if not new_bars:
            return 0
        skew = self.feed.measure_clock_skew_ms()
        cleaned, dq = validate_bars(new_bars, rt.timeframe, clock_skew_ms=skew)
        if not cleaned:
            return 0
        self.store.upsert_bars(cleaned, export_parquet=True)
        count = 0
        for bar in cleaned:
            if last_ts is not None and bar.open_time <= last_ts:
                continue
            rt.loop.on_closed_bar(bar, record_to_ledger=True)
            count += 1
        if count > 0:
            LOGGER.info(
                "Processed %d new closed bar(s) for %s (latest=%s, gaps=%d)",
                count,
                rt.config_id,
                cleaned[-1].open_time.isoformat(),
                len(dq.gaps),
            )
        return count

    def run_once(self) -> dict[str, Any]:
        """Run one full poll + decision + monitor cycle across all registered configs."""
        processed: dict[str, int] = {}
        errors: dict[str, str] = {}
        for cid, rt in self.runtimes.items():
            try:
                processed[cid] = self._poll_runtime(rt)
            except Exception as exc:
                LOGGER.exception("Poll error for %s: %s", cid, exc)
                errors[cid] = str(exc)

        summary = evaluate_shadow_dir(
            shadow_dir=self.output_dir,
            forecast_path=self.forecast_path,
            config_ids=list(self.runtimes.keys()),
        )
        (self.output_dir / "reports" / "latest_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        (self.output_dir / "reports" / "latest_summary.md").write_text(
            render_daily_summary_markdown(summary) + "\n", encoding="utf-8"
        )

        heartbeat = {
            "updated_at_utc": datetime.now(UTC).isoformat(),
            "overall_status": summary["overall_status"],
            "processed_bars": processed,
            "errors": errors,
            "forecast_commit_sha": self.forecast_commit_sha,
            "configs": list(self.runtimes.keys()),
        }
        (self.output_dir / "heartbeat.json").write_text(
            json.dumps(heartbeat, indent=2) + "\n", encoding="utf-8"
        )
        return heartbeat

    def run_forever(self, *, poll_interval_s: float = 60.0) -> None:
        """Run continuous polling loop until SIGTERM/SIGINT."""

        def _handle_signal(signum: int, _frame: Any) -> None:
            LOGGER.info("Received signal %d; stopping gracefully.", signum)
            self.request_stop()

        signal.signal(signal.SIGTERM, _handle_signal)
        signal.signal(signal.SIGINT, _handle_signal)

        LOGGER.info(
            "Starting Engine 02 live shadow service (configs=%s, poll=%ss, output=%s)",
            list(self.runtimes.keys()),
            poll_interval_s,
            self.output_dir,
        )
        while not self._stop_requested:
            self.run_once()
            slept = 0.0
            while not self._stop_requested and slept < poll_interval_s:
                step = min(1.0, poll_interval_s - slept)
                time.sleep(step)
                slept += step
        LOGGER.info("Engine 02 live shadow service stopped cleanly.")
