"""Persistent Engine 02 live shadow runner managing multiple registered strategy configs."""

from __future__ import annotations

import json
import logging
import signal
import time
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from apexbt.broker import BrokerProfile, load_profile
from apexbt.config import ResearchOverrides

from apexlive.controls import (
    is_book_suspended,
    read_kill_switch,
    read_suspended_books,
    suspend_book,
)
from apexlive.engine import ShadowDecisionLoop
from apexlive.feed import (
    BarStore,
    DataFeedAdapter,
    FeedBar,
    evaluate_bar_data_quality,
    get_timeframe_spec,
    validate_bars,
)
from apexlive.ledger import HashChainLedger
from apexlive.monitor import evaluate_shadow_dir, render_daily_summary_markdown
from apexlive.monitor_candidates import evaluate_all
from apexlive.registry import (
    StrategyRegistry,
    StrategySpec,
    build_config_backtest_config,
    default_registry,
)

LOGGER = logging.getLogger("apexlive.runner")


PROFILES_DIR = Path(__file__).resolve().parents[4] / "research" / "brokers" / "profiles"


def load_profile_by_id(profile_id: str) -> BrokerProfile:
    return load_profile(
        PROFILES_DIR / f"{profile_id}.json",
        overrides=ResearchOverrides(volume_step_fallback=0.01),
    )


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
        self.aux_symbols: tuple[str, ...] = ()
        self.feed: DataFeedAdapter | None = None
        self.aux_bars: dict[str, dict[datetime, FeedBar]] = {}
        self.aux_last: dict[str, datetime] = {}
        self.last_dq_unhealthy_log: datetime | None = None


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
        feeds: dict[str, DataFeedAdapter] | None = None,
        enable_portfolio: bool = False,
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
        self.feeds: dict[str, DataFeedAdapter] = {"binance": feed}
        if feeds:
            self.feeds.update(feeds)
        self.registry = registry or default_registry()
        self.store = BarStore(self.output_dir / "bars")
        self.profile: BrokerProfile = load_profile(
            self.profile_path,
            overrides=ResearchOverrides(volume_step_fallback=0.01),
        )
        self._profiles: dict[str, BrokerProfile] = {}

        selected = config_ids or [s.config_id for s in self.registry.list_specs()]
        self.runtimes: dict[str, _ConfigRuntime] = {}
        for cid in selected:
            spec = self.registry.get(cid)
            self._add_runtime(spec)

        self.portfolio = None
        self.challengers = None
        if enable_portfolio:
            from apexlive.challengers import ChallengerLogger
            from apexlive.portfolio_runtime import PortfolioRuntime

            self.portfolio = PortfolioRuntime(
                output_dir=self.output_dir,
                feeds=self.feeds,
                code_commit_sha=self.code_commit_sha,
            )
            self.challengers = ChallengerLogger(
                self.output_dir, code_commit_sha=self.code_commit_sha
            )

        self._stop_requested = False

    def _profile_for(self, spec: StrategySpec) -> BrokerProfile:
        if spec.profile_id == self.profile.profile_id:
            return self.profile
        if spec.profile_id not in self._profiles:
            self._profiles[spec.profile_id] = load_profile_by_id(spec.profile_id)
        return self._profiles[spec.profile_id]

    def _add_runtime(self, spec: StrategySpec) -> None:
        cid = spec.config_id
        bt_cfg = build_config_backtest_config(spec)
        profile = self._profile_for(spec)
        feed = self.feeds.get(spec.feed)
        if feed is None:
            raise RuntimeError(f"Config {cid} needs feed '{spec.feed}', which is not configured")
        ledger = HashChainLedger(self.output_dir / "ledgers" / f"{cid}.jsonl")
        had_existing_header = ledger.has_header
        desired_breaker: list[list[float | int]] | str = (
            [[int(d), float(p)] for d, p in spec.rolling_dd_windows]
            if spec.rolling_dd_windows is not None
            else "off"
        )
        extra: dict[str, Any] = {
            "feed_source": feed.source_name,
            "rolling_dd_breaker": desired_breaker,
            "owner_limits": {
                "max_risk_per_trade": bt_cfg.risk.risk_per_trade_pct,
                "max_concurrent_positions": bt_cfg.risk.max_concurrent_positions,
                "max_aggregate_open_risk": bt_cfg.risk.max_aggregate_open_risk_pct,
                "daily_dd_halt": bt_cfg.risk.daily_dd_halt_pct,
            },
            "forecast_calibration_note": (
                "Standalone forecast bands were calibrated without rolling drawdown breakers; "
                "forecasts are unchanged."
            ),
            "orders": "none (paper shadow only)",
        }
        if spec.forecast_commit_sha is not None:
            extra.update(
                {
                    "forecast_id": spec.forecast_config_id or cid,
                    "forecast_file": f"research/live/forecasts/{spec.forecast_file}",
                    "price_source": spec.price_source,
                    "sizing_profile_id": spec.profile_id,
                    "risk_per_trade_pct": spec.risk_per_trade_pct,
                    "aux_symbols": list(spec.aux_symbols),
                }
            )
        ledger.write_header(
            config_id=spec.config_id,
            strategy_name=spec.strategy_id,
            profile_id=profile.profile_id,
            symbol=spec.symbol,
            timeframe=spec.timeframe,
            params=spec.params,
            initial_equity_usd=bt_cfg.risk.initial_equity_usd,
            forecast_commit_sha=spec.forecast_commit_sha or self.forecast_commit_sha,
            code_commit_sha=self.code_commit_sha,
            extra=extra,
        )
        if had_existing_header:
            self._maybe_record_breaker_config_change(ledger, cid, desired_breaker)
        loop = ShadowDecisionLoop(
            profile=profile,
            config=bt_cfg,
            strategy=spec.builder(),
            ledger=ledger,
        )
        rt = _ConfigRuntime(
            config_id=cid,
            symbol=spec.symbol,
            timeframe=spec.timeframe,
            warmup_bars=spec.warmup_bars,
            loop=loop,
            ledger=ledger,
        )
        rt.aux_symbols = tuple(spec.aux_symbols)
        rt.feed = feed
        self.runtimes[cid] = rt

    def _maybe_record_breaker_config_change(
        self,
        ledger: HashChainLedger,
        config_id: str,
        desired_breaker: list[list[float | int]] | str,
    ) -> None:
        records = ledger.read_records()
        recorded_breaker: Any = "off"
        for rec in records:
            rtype = rec.get("record_type")
            if rtype == "header":
                hdr_extra = rec.get("extra") or {}
                if "rolling_dd_breaker" in hdr_extra:
                    recorded_breaker = hdr_extra["rolling_dd_breaker"]
            elif rtype == "config_change":
                changes = rec.get("changes") or {}
                if "rolling_dd_breaker" in changes:
                    val = changes["rolling_dd_breaker"]
                    recorded_breaker = val.get("new") if isinstance(val, dict) else val
        if recorded_breaker != desired_breaker:
            ledger.append_config_change(
                config_id=config_id,
                changes={
                    "rolling_dd_breaker": {
                        "previous": recorded_breaker,
                        "new": desired_breaker,
                    }
                },
                reason=(
                    "Owner-approved rolling drawdown breakers (5d 4%, 20d 6%) "
                    "enabled on all shadow books"
                ),
                code_commit_sha=self.code_commit_sha,
                note=(
                    "Standalone forecast bands were calibrated without rolling drawdown breakers; "
                    "pre-registered forecasts are unchanged."
                ),
            )

    def request_stop(self) -> None:
        self._stop_requested = True

    def _load_aux(self, rt: _ConfigRuntime, *, since: datetime) -> None:
        """Fetch conversion-only series covering the primary bars since ``since``."""
        feed = rt.feed or self.feed
        for aux in rt.aux_symbols:
            try:
                bars = feed.fetch_closed_bars(
                    aux,
                    rt.timeframe,
                    start_time=since - timedelta(days=7),
                    limit=rt.warmup_bars + 60,
                )
            except Exception as exc:  # conversion falls back to last close / fallback rate
                LOGGER.warning("Aux %s fetch failed for %s: %s", aux, rt.config_id, exc)
                continue
            store = rt.aux_bars.setdefault(aux, {})
            for b in bars:
                store[b.open_time] = b

    def _feed_aux(self, rt: _ConfigRuntime, ts: datetime, *, include_current: bool = False) -> None:
        """Ingest aux bars strictly before ``ts`` (warmup) or up to ``ts`` (processed bars)."""
        for aux in rt.aux_symbols:
            store = rt.aux_bars.get(aux, {})
            pending = sorted(t for t in store if (t <= ts if include_current else t < ts))
            for t in pending:
                rt.loop.ingest_context_bar(store[t])

    def _slice(self, rt: _ConfigRuntime, bar: FeedBar) -> list[FeedBar]:
        out = [bar]
        for aux in rt.aux_symbols:
            b = rt.aux_bars.get(aux, {}).get(bar.open_time)
            if b is not None:
                out.append(b)
        return out

    def _restore_bootstrap_history(
        self,
        rt: _ConfigRuntime,
        cleaned: list[FeedBar],
        recorded_times: set[datetime],
    ) -> list[FeedBar]:
        """Combine recent feed bars with persisted history from the book's original start."""
        first_logged = min(recorded_times)
        last_logged = max(recorded_times)
        latest = cleaned[-1].open_time.astimezone(UTC)
        feed = rt.feed or self.feed

        merged: dict[datetime, FeedBar] = {}
        stored, _ = validate_bars(self.store.load_bars(rt.symbol, rt.timeframe), rt.timeframe)
        for bar in stored:
            ts = bar.open_time.astimezone(UTC)
            if ts <= latest:
                merged[ts] = bar
        for bar in cleaned:
            merged[bar.open_time.astimezone(UTC)] = bar

        step = timedelta(seconds=get_timeframe_spec(rt.timeframe).duration_seconds)
        missing = sorted(ts for ts in recorded_times if ts not in merged)
        fetched_start = cleaned[0].open_time.astimezone(UTC)
        downtime_gap = fetched_start > last_logged + step
        warmup_available = sum(1 for ts in merged if ts < first_logged)
        initial_warmup = rt.warmup_bars + 9
        recovery_start: datetime | None = None
        if missing:
            recovery_start = missing[0]
        if downtime_gap:
            recovery_start = (
                min(recovery_start, last_logged + step)
                if recovery_start is not None
                else last_logged + step
            )
        # If the local bar store lost the original warmup, ask the feed for the earlier range.
        # Allow for weekends and holidays when choosing the start of that range.
        if warmup_available < min(rt.warmup_bars, initial_warmup) and recorded_times:
            warmup_start = first_logged - step * (initial_warmup * 2 + 1)
            if missing or not stored:
                recovery_start = (
                    min(recovery_start, warmup_start)
                    if recovery_start is not None
                    else warmup_start
                )
        if recovery_start is not None:
            try:
                extra = feed.fetch_closed_bars(
                    rt.symbol,
                    rt.timeframe,
                    start_time=recovery_start,
                    limit=max(rt.warmup_bars + 10, len(merged)),
                )
            except Exception:
                if missing:
                    raise
                LOGGER.warning(
                    "Could not fetch additional bootstrap history for %s",
                    rt.config_id,
                    exc_info=True,
                )
                extra = []
            extra_clean, _ = validate_bars(extra, rt.timeframe)
            added: list[FeedBar] = []
            for bar in extra_clean:
                ts = bar.open_time.astimezone(UTC)
                if ts <= latest and ts not in merged:
                    merged[ts] = bar
                    added.append(bar)
            if added:
                self.store.upsert_bars(added, export_parquet=False)

        missing = sorted(ts for ts in recorded_times if ts not in merged)
        if missing:
            raise RuntimeError(
                f"Cannot restore {rt.config_id}: {len(missing)} recorded bar(s) missing "
                f"from feed and bar store (first missing {missing[0].isoformat()}). "
                "Refusing to rebuild the book from incomplete history."
            )

        ordered = [merged[ts] for ts in sorted(merged)]
        warmup = [bar for bar in ordered if bar.open_time.astimezone(UTC) < first_logged]
        trading = [bar for bar in ordered if bar.open_time.astimezone(UTC) >= first_logged]
        # The initial bootstrap fetched warmup_bars + 10 bars and traded only on the last one.
        # Other books can share this symbol and store a longer history, so anchor to this book.
        keep = (
            {bar.open_time.astimezone(UTC): bar for bar in warmup[-initial_warmup:]}
            if (initial_warmup > 0)
            else {}
        )
        for bar in cleaned:
            ts = bar.open_time.astimezone(UTC)
            if ts < first_logged:
                keep[ts] = bar
        warmup = [keep[ts] for ts in sorted(keep)]
        if len(warmup) < rt.warmup_bars:
            LOGGER.warning(
                "Restored %s with %d warmup bar(s); original configuration used %d",
                rt.config_id,
                len(warmup),
                rt.warmup_bars,
            )
        return warmup + trading

    def _bootstrap_runtime(self, rt: _ConfigRuntime) -> int:
        """Backfill warmup bars and replay any prior ledger bars without duplicating entries."""
        raw_bars = (rt.feed or self.feed).fetch_closed_bars(
            rt.symbol, rt.timeframe, limit=rt.warmup_bars + 10
        )
        skew = (rt.feed or self.feed).measure_clock_skew_ms()
        cleaned, dq = validate_bars(raw_bars, rt.timeframe, clock_skew_ms=skew)
        if not cleaned:
            LOGGER.warning("No bars returned during bootstrap for %s", rt.config_id)
            return 0
        self.store.upsert_bars(cleaned, export_parquet=True)
        self._load_aux(rt, since=cleaned[0].open_time)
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
        existing_by_time = {
            datetime.fromisoformat(str(d["bar_open_time_utc"])).astimezone(UTC): d
            for d in existing_decisions
        }

        logged_now = 0
        if not existing_by_time:
            for bar in cleaned[:-1]:
                self._feed_aux(rt, bar.open_time, include_current=True)
                rt.loop.warmup_bar(bar)
            self._feed_aux(rt, cleaned[-1].open_time, include_current=False)
            rt.loop.on_closed_bars(self._slice(rt, cleaned[-1]), record_to_ledger=True)
            logged_now = 1
        else:
            first_logged = min(existing_by_time)
            restored = self._restore_bootstrap_history(rt, cleaned, set(existing_by_time))
            if rt.aux_symbols and restored[0].open_time < cleaned[0].open_time:
                self._load_aux(rt, since=restored[0].open_time)
            for bar in restored:
                bar_time = bar.open_time.astimezone(UTC)
                if bar_time < first_logged:
                    self._feed_aux(rt, bar.open_time, include_current=True)
                    rt.loop.warmup_bar(bar)
                elif bar_time in existing_by_time:
                    self._feed_aux(rt, bar.open_time, include_current=False)
                    recorded = existing_by_time[bar_time]
                    # Legacy decisions without this field were processed without entry blocks.
                    blocks = tuple(
                        str(code) for code in (recorded.get("blocked_reason_codes") or ())
                    )
                    rt.loop.on_closed_bars(
                        self._slice(rt, bar),
                        record_to_ledger=False,
                        entry_block_reasons=blocks,
                    )
                else:
                    self._feed_aux(rt, bar.open_time, include_current=False)
                    rt.loop.on_closed_bars(self._slice(rt, bar), record_to_ledger=True)
                    logged_now += 1

        rt.initialized = True
        return logged_now

    def _log_dq_block_event(
        self,
        rt: _ConfigRuntime,
        reason_codes: tuple[str, ...],
        details: dict[str, Any],
    ) -> None:
        now = datetime.now(UTC)
        if (
            "DQ_FEED_UNHEALTHY" in reason_codes
            and rt.last_dq_unhealthy_log is not None
            and (now - rt.last_dq_unhealthy_log).total_seconds() < 300.0
        ):
            return
        if "DQ_FEED_UNHEALTHY" in reason_codes:
            rt.last_dq_unhealthy_log = now
        rt.ledger.append_event(
            "dq_block",
            {
                "config_id": rt.config_id,
                "symbol": rt.symbol,
                "timeframe": rt.timeframe,
                "decision_action": "NO_TRADE",
                "dq_blocked": True,
                "blocked_reason_codes": list(reason_codes),
                "details": details,
            },
        )

    def _poll_runtime(self, rt: _ConfigRuntime) -> int:
        if not rt.initialized:
            return self._bootstrap_runtime(rt)

        feed = rt.feed or self.feed
        feed_ok, feed_msg = feed.check_health()
        if not feed_ok:
            LOGGER.warning("Feed health check failed for %s: %s", rt.config_id, feed_msg)
            self._log_dq_block_event(
                rt,
                ("DQ_FEED_UNHEALTHY",),
                {"feed_source": feed.source_name, "error": feed_msg},
            )
            return 0

        last_ts = rt.loop.last_processed_open_time(rt.symbol)
        try:
            new_bars: list[FeedBar] = feed.poll_new_closed_bars(
                rt.symbol,
                rt.timeframe,
                last_open_time=last_ts,
                warmup_bars=rt.warmup_bars,
            )
        except Exception as exc:
            LOGGER.warning("Feed poll error for %s: %s", rt.config_id, exc)
            self._log_dq_block_event(
                rt,
                ("DQ_FEED_UNHEALTHY",),
                {"feed_source": feed.source_name, "error": str(exc)},
            )
            raise

        if not new_bars:
            return 0
        skew = feed.measure_clock_skew_ms()
        cleaned, dq = validate_bars(new_bars, rt.timeframe, clock_skew_ms=skew)
        if not cleaned:
            gate = evaluate_bar_data_quality(
                bar=None,
                dq=dq,
                prev_open_time=last_ts,
                timeframe=rt.timeframe,
                symbol=rt.symbol,
                clock_skew_ms=skew,
                feed_healthy=feed_ok,
                feed_health_detail=feed_msg,
                check_staleness=False,
            )
            reasons = gate.reason_codes or ("DQ_BAD_OHLC",)
            LOGGER.warning("DQ gate blocked all bars for %s: %s", rt.config_id, reasons)
            self._log_dq_block_event(rt, reasons, gate.details)
            return 0
        self.store.upsert_bars(cleaned, export_parquet=True)
        count = 0
        if rt.aux_symbols:
            self._load_aux(rt, since=cleaned[0].open_time)
        prev_ts = last_ts
        ks = read_kill_switch(self.output_dir)
        susp = is_book_suspended(self.output_dir, rt.config_id)
        control_reasons: list[str] = []
        if ks.active:
            control_reasons.append("KILL_SWITCH_ACTIVE")
            if ks.flatten_paper_positions and rt.loop.open_positions:
                rt.loop.flatten_open_positions(reason=ks.reason or "kill_switch")
        if susp is not None:
            control_reasons.append(f"BOOK_{susp.state}")

        for bar in cleaned:
            if last_ts is not None and bar.open_time <= last_ts:
                continue
            gate = evaluate_bar_data_quality(
                bar=bar,
                dq=dq,
                prev_open_time=prev_ts,
                timeframe=rt.timeframe,
                symbol=rt.symbol,
                clock_skew_ms=skew,
                feed_healthy=feed_ok,
                feed_health_detail=feed_msg,
                check_staleness=True,
            )
            if not gate.allowed:
                LOGGER.warning(
                    "DQ gate NO_TRADE for %s @ %s: %s",
                    rt.config_id,
                    bar.open_time.isoformat(),
                    gate.reason_codes,
                )
            self._feed_aux(rt, bar.open_time, include_current=False)
            combined_blocks = tuple(control_reasons) + gate.reason_codes
            rt.loop.on_closed_bars(
                self._slice(rt, bar),
                record_to_ledger=True,
                entry_block_reasons=combined_blocks,
            )
            prev_ts = bar.open_time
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
        feed_health: dict[str, dict[str, Any]] = {}
        feed_health_bool: dict[str, bool] = {}
        for fname, fadapter in self.feeds.items():
            ok, detail = fadapter.check_health()
            feed_health[fname] = {
                "ok": ok,
                "detail": detail,
                "checked_at_utc": datetime.now(UTC).isoformat(),
            }
            feed_health_bool[fname] = ok

        processed: dict[str, int] = {}
        errors: dict[str, str] = {}
        for cid, rt in self.runtimes.items():
            try:
                processed[cid] = self._poll_runtime(rt)
            except Exception as exc:
                LOGGER.exception("Poll error for %s: %s", cid, exc)
                errors[cid] = str(exc)

        if self.portfolio is not None:
            try:
                processed["PORTFOLIO_EQW_M6"] = self.portfolio.poll()
            except Exception as exc:
                LOGGER.exception("Portfolio poll error: %s", exc)
                errors["PORTFOLIO_EQW_M6"] = str(exc)
        if self.challengers is not None:
            try:
                self.challengers.maybe_log()
            except Exception as exc:
                LOGGER.exception("Challenger logging error: %s", exc)
                errors["CHALLENGERS_M3_M4"] = str(exc)

        ids = list(self.runtimes.keys())
        if self.portfolio is not None:
            ids.append("PORTFOLIO_EQW_M6")
        ks_now = read_kill_switch(self.output_dir)
        if ks_now.active and ks_now.flatten_paper_positions:
            for rt in self.runtimes.values():
                if rt.loop.open_positions:
                    rt.loop.flatten_open_positions(reason=ks_now.reason or "kill_switch")

        if any(not cid.startswith("T09_BTC_") for cid in ids):
            summary = evaluate_all(self.output_dir, config_ids=ids, feed_health=feed_health_bool)
            for c_rep in summary.get("configs", []):
                rec_state = str(c_rep.get("recommended_state", "ACTIVE"))
                if rec_state in ("DISABLE", "SUSPEND"):
                    al_codes = [str(a.get("code", "")) for a in c_rep.get("alarms", [])]
                    suspend_book(
                        self.output_dir,
                        str(c_rep["config_id"]),
                        state=rec_state,
                        reason=(
                            f"Monitor recommended {rec_state} due to alarms: {', '.join(al_codes)}"
                        ),
                        alarms=al_codes,
                        source="monitor",
                    )
        else:
            summary = evaluate_shadow_dir(
                shadow_dir=self.output_dir,
                forecast_path=self.forecast_path,
                config_ids=ids,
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
            "feed_health": feed_health,
            "kill_switch": asdict(read_kill_switch(self.output_dir)),
            "suspended_books": sorted(read_suspended_books(self.output_dir).keys()),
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
