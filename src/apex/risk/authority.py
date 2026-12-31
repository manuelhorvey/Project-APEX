"""Independent Risk Authority with unconditional veto power over every OrderIntent.

Architectural invariant (ADR-0005):
- Decoupled from strategies and execution; cannot be bypassed by strategy code.
- Enforces all owner-ratified limits from `apex.config.RiskLimitsConfig`:
  * 1.0% max risk per trade (fixed-fractional ATR sizing rounded DOWN to lot_step)
  * Skip when below min_lot or min_lot risk exceeds budget
  * Min 1:2.5 reward-to-risk ratio when target is present (or always in strict mode)
  * Max 4 concurrent positions
  * 2.0% aggregate open risk cap
  * 2.5% equity-based daily drawdown halt with UTC rollover reset
  * Rolling 5-day 4.0% and 20-day 6.0% drawdown circuit breakers (hard halts)
- Enforces audit-requested enterprise limits (CODE-14):
  * Per-currency exposure caps
  * Correlation / concentration cluster caps
  * Margin utilization and effective leverage checks against `BrokerProfile`
  * Broker `stops_level_points` minimum stop-distance enforcement
  * File-backed, atomic, audited global kill switch & per-strategy suspension
  * Atomic, tamper-evident `FileRiskStateStore` with restart recovery
- Fails closed on missing specs, missing FX rates, corrupted state, or clock anomalies.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import time
import uuid
import warnings
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from threading import RLock

from apex.brokers import BrokerProfile, SymbolSpec
from apex.config import RiskLimitsConfig
from apex.domain import (
    OrderIntent,
    Position,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
)
from apex.domain.trade_management import (
    BrokerSpecView,
    ManagedPosition,
    ManagementProposal,
    ModificationDecision,
    QuoteView,
)
from apex.domain.trade_management_modification import ModificationRiskGate
from apex.observability import (
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    MetricsRegistry,
    get_correlation_id,
    get_logger,
)
from apex.portfolio import PortfolioState
from apex.risk.drawdown import (
    DailyDrawdownTracker,
    RollingDrawdownBreaker,
    RollingDrawdownWindow,
    rolling_reason_code,
    rolling_throttle_reason_code,
)
from apex.risk.exposure import (
    ExtendedRiskLimits,
    check_correlation_concentration,
    check_currency_exposure,
    check_margin_and_leverage,
)
from apex.risk.interfaces import KillSwitch, KillSwitchState, RiskAuthority, RiskState
from apex.risk.reasons import RiskReasonCode
from apex.risk.sizing import (
    compute_position_risk_usd,
    min_stop_distance_price,
    size_fixed_fractional,
)
from apex.risk.state import FileRiskStateStore, RiskStateCorruptionError

__all__ = [
    "IndependentRiskAuthority",
    "generate_signing_key",
    "sign_decision",
    "verify_decision_signature",
]

_LOGGER = get_logger("apex.risk.authority")


def generate_signing_key() -> bytes:
    """Return a cryptographically random 32-byte HMAC key."""
    return secrets.token_bytes(32)


def sign_decision(
    *,
    decision_id: str,
    intent_id: str,
    verdict: RiskVerdict,
    decided_at: datetime,
    approved_lots: float,
    reasons: tuple[str, ...],
    authority_id: str,
    signing_key: bytes,
    intent: OrderIntent,
) -> str:
    """Compute an HMAC-SHA256 signature binding a decision to its order intent.

    The canonical payload includes `strategy_id`, `symbol`, `side`, `order_type`,
    and requested `lots` so post-approval tampering of those fields fails closed.
    """
    if not signing_key:
        msg = "Risk decision signing_key must be non-empty"
        raise ValueError(msg)
    payload = "|".join(
        [
            authority_id,
            decision_id,
            intent_id,
            intent.strategy_id,
            intent.symbol,
            intent.side.value,
            intent.order_type.value,
            f"{intent.lots:.8f}",
            f"reduce_only={int(bool(intent.reduce_only))}",
            *(
                (f"reduce_position_id={intent.reduce_position_id}",)
                if intent.reduce_position_id
                else ()
            ),
            verdict.value,
            decided_at.astimezone(UTC).isoformat(),
            f"{approved_lots:.8f}",
            ",".join(reasons),
        ]
    ).encode("utf-8")
    return hmac.new(signing_key, payload, hashlib.sha256).hexdigest()


def verify_decision_signature(
    decision: RiskDecision,
    *,
    intent: OrderIntent,
    authority_id: str,
    signing_key: bytes,
) -> bool:
    """Verify that `decision.authority_signature` binds `intent` to this authority."""
    if decision.intent_id != intent.intent_id:
        return False
    expected = sign_decision(
        decision_id=decision.decision_id,
        intent_id=decision.intent_id,
        verdict=decision.verdict,
        decided_at=decision.decided_at,
        approved_lots=decision.approved_lots,
        reasons=decision.reasons,
        authority_id=authority_id,
        signing_key=signing_key,
        intent=intent,
    )
    return hmac.compare_digest(decision.authority_signature, expected)


class IndependentRiskAuthority(RiskAuthority):
    """Stateful, fail-closed, thread-safe independent risk gate."""

    def __init__(
        self,
        *,
        limits: RiskLimitsConfig,
        broker_profile: BrokerProfile,
        kill_switch: KillSwitch,
        state_store: FileRiskStateStore | None = None,
        extended_limits: ExtendedRiskLimits | None = None,
        fx_rates_provider: Callable[[], Mapping[str, float]] | None = None,
        default_fx_to_usd: Mapping[str, float] | None = None,
        metrics: MetricsRegistry | None = None,
        alerts: AlertDispatcher | None = None,
        clock: Callable[[], datetime] | None = None,
        enforce_wall_clock: bool = False,
        authority_id: str = "apex-risk-authority-v1",
        signing_key: bytes | None = None,
    ) -> None:
        # Revalidate to reject instances altered with model_copy()/model_construct().
        self._limits = RiskLimitsConfig.model_validate(limits.model_dump())
        self._profile = broker_profile
        self._kill_switch = kill_switch
        self._state_store = state_store
        if extended_limits is not None:
            warnings.warn(
                "Passing extended_limits directly to IndependentRiskAuthority is "
                "deprecated; configure these fields on RiskLimitsConfig instead.",
                DeprecationWarning,
                stacklevel=2,
            )
            self._ext = extended_limits
        else:
            self._ext = ExtendedRiskLimits.from_config(limits)
        self._fx_provider = fx_rates_provider
        self._default_fx: dict[str, float] = (
            dict(default_fx_to_usd) if default_fx_to_usd is not None else {}
        )
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._alerts = alerts
        self._clock = clock if clock is not None else lambda: datetime.now(UTC)
        self._enforce_wall_clock = enforce_wall_clock
        self._authority_id = authority_id
        if signing_key is not None and not signing_key:
            msg = "IndependentRiskAuthority signing_key must be non-empty"
            raise ValueError(msg)
        self._signing_key = (
            signing_key if signing_key is not None else generate_signing_key()
        )
        self._lock = RLock()
        self._modification_gate = ModificationRiskGate(signing_key=self._signing_key)

        self._daily_tracker = DailyDrawdownTracker(
            halt_pct=self._limits.daily_drawdown_halt_pct / 100.0,
            reset_hour_utc=self._ext.daily_reset_hour_utc,
        )
        self._rolling_breaker = RollingDrawdownBreaker(
            windows=(
                RollingDrawdownWindow(
                    days=5,
                    limit_pct=self._limits.rolling_5d_drawdown_halt_pct / 100.0,
                ),
                RollingDrawdownWindow(
                    days=20,
                    limit_pct=self._limits.rolling_20d_drawdown_halt_pct / 100.0,
                ),
            ),
            enabled=self._ext.rolling_breakers_enabled,
            action=self._limits.rolling_drawdown_action,
            soft_risk_multiplier=self._limits.rolling_drawdown_soft_risk_multiplier,
        )
        self._last_seen_at: datetime | None = None
        self._state_corrupted_reason: str | None = None
        self._last_risk_state: RiskState | None = None

        self._recover_persisted_state()

    @property
    def authority_id(self) -> str:
        """Return the identifier of this risk authority instance."""
        return self._authority_id

    @property
    def signing_key(self) -> bytes:
        """Return the HMAC signing key shared with the OMS verifier."""
        return self._signing_key

    @property
    def metrics(self) -> MetricsRegistry:
        """Return the in-process metrics registry used by this authority."""
        return self._metrics

    @property
    def kill_switch(self) -> KillSwitch:
        """Return the kill switch attached to this authority."""
        return self._kill_switch

    @property
    def is_state_corrupted(self) -> bool:
        """Return True if persisted risk state failed integrity verification."""
        return self._state_corrupted_reason is not None

    def current_state(self) -> RiskState | None:
        """Return the most recent `RiskState` snapshot, or None if never evaluated."""
        with self._lock:
            return self._last_risk_state

    def _recover_persisted_state(self) -> None:
        if self._state_store is None or not self._state_store.exists():
            return
        try:
            snap = self._state_store.load_snapshot()
            self._daily_tracker = DailyDrawdownTracker.from_dict(
                snap.daily_tracker,
                halt_pct=self._limits.daily_drawdown_halt_pct / 100.0,
                reset_hour_utc=self._ext.daily_reset_hour_utc,
            )
            self._rolling_breaker.load_history(snap.rolling_history)
            self._last_seen_at = snap.last_seen_at
            self._last_risk_state = snap.risk_state
            self._state_corrupted_reason = None
        except (RiskStateCorruptionError, ValueError) as exc:
            self._state_corrupted_reason = str(exc)
            self._emit_alert(
                AlertSeverity.CRITICAL,
                "Risk state file corrupted on startup; trading HALTED",
                {"error": str(exc)},
            )

    def _resolve_fx_rates(
        self,
        override: Mapping[str, float] | None,
    ) -> dict[str, float]:
        rates = dict(self._default_fx)
        if self._fx_provider is not None:
            rates.update(self._fx_provider())
        if override is not None:
            rates.update(override)
        return rates

    def _emit_alert(
        self,
        severity: AlertSeverity,
        message: str,
        context: Mapping[str, object],
        *,
        code: str = "RISK_ALERT",
    ) -> None:
        if self._alerts is None:
            return
        self._alerts.emit(
            AlertEvent(
                code=code,
                severity=severity,
                source=self._authority_id,
                message=message,
                timestamp=self._clock().astimezone(UTC),
                correlation_id=get_correlation_id(),
                context=dict(context),
            )
        )

    def _build_decision(
        self,
        *,
        intent: OrderIntent,
        verdict: RiskVerdict,
        decided_at: datetime,
        reason_codes: tuple[RiskReasonCode, ...],
        approved_lots: float,
        detail: str,
        start_perf: float,
    ) -> RiskDecision:
        decision_id = f"rdec-{uuid.uuid4().hex[:16]}"
        reason_strings = tuple(code.value for code in reason_codes)
        sig = sign_decision(
            decision_id=decision_id,
            intent_id=intent.intent_id,
            verdict=verdict,
            decided_at=decided_at,
            approved_lots=approved_lots,
            reasons=reason_strings,
            authority_id=self._authority_id,
            signing_key=self._signing_key,
            intent=intent,
        )
        decision = RiskDecision(
            decision_id=decision_id,
            intent_id=intent.intent_id,
            verdict=verdict,
            decided_at=decided_at,
            reasons=reason_strings,
            approved_lots=approved_lots,
            authority_signature=sig,
        )

        elapsed_ms = (time.perf_counter() - start_perf) * 1000.0
        self._metrics.inc("risk.decisions.total")
        self._metrics.observe("risk.eval_duration_ms", elapsed_ms)
        if verdict is RiskVerdict.APPROVED:
            self._metrics.inc("risk.decisions.approved")
            if RiskReasonCode.APPROVED_RESIZED in reason_codes:
                self._metrics.inc("risk.decisions.resized")
        elif verdict is RiskVerdict.HALTED:
            self._metrics.inc("risk.decisions.halted")
        else:
            self._metrics.inc("risk.decisions.rejected")
        for code in reason_codes:
            self._metrics.inc(f"risk.reason.{code.value}")

        log_payload: dict[str, object] = {
            "decision_id": decision_id,
            "intent_id": intent.intent_id,
            "strategy_id": intent.strategy_id,
            "symbol": intent.symbol,
            "side": intent.side.value,
            "requested_lots": intent.lots,
            "approved_lots": approved_lots,
            "verdict": verdict.value,
            "reasons": list(reason_strings),
            "detail": detail,
            "correlation_id": intent.correlation_id or get_correlation_id(),
            "eval_duration_ms": round(elapsed_ms, 3),
            "rolling_risk_multiplier": self._rolling_breaker.risk_multiplier,
            "rolling_drawdown_action": self._rolling_breaker.action,
            "rolling_breached_windows": [
                w.days for w in self._rolling_breaker.breached
            ],
        }
        if verdict is RiskVerdict.APPROVED:
            _LOGGER.info("Risk decision APPROVED", extra={"extra": log_payload})
        elif verdict is RiskVerdict.HALTED:
            _LOGGER.error("Risk decision HALTED", extra={"extra": log_payload})
        else:
            _LOGGER.warning("Risk decision REJECTED", extra={"extra": log_payload})

        return decision

    def evaluate(
        self,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
    ) -> RiskDecision:
        """Evaluate `intent` against all owner & enterprise risk limits."""
        return self.evaluate_with_context(intent, portfolio_state)

    def evaluate_with_context(
        self,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
        *,
        fx_to_usd: Mapping[str, float] | None = None,
        bar_spread_price: float | None = None,
        strength: float = 1.0,
        vol_scale: float = 1.0,
        rt_cost_per_lot_override_usd: float | None = None,
        now: datetime | None = None,
    ) -> RiskDecision:
        """Evaluate `intent` with optional per-call market/FX context."""
        start_perf = time.perf_counter()
        with self._lock:
            eval_now = now if now is not None else self._clock()
            decided_at = (
                eval_now.astimezone(UTC)
                if eval_now.tzinfo is not None
                else datetime.now(UTC)
            )

            # 0. Verify persisted state integrity on every call (detect tampering)
            if self._state_store is not None and self._state_store.exists():
                try:
                    self._state_store.load_snapshot()
                except RiskStateCorruptionError as exc:
                    self._state_corrupted_reason = str(exc)

            if self._state_corrupted_reason is not None:
                self._emit_alert(
                    AlertSeverity.CRITICAL,
                    "Risk evaluation halted due to corrupted state file",
                    {"error": self._state_corrupted_reason},
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.HALTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.STATE_CORRUPTED_HALT,),
                    approved_lots=0.0,
                    detail=self._state_corrupted_reason,
                    start_perf=start_perf,
                )

            # 1. Clock integrity checks (fail-closed on naive or anomalous timestamps)
            clock_error = self._validate_clocks(
                intent_ts=intent.created_at,
                portfolio_ts=portfolio_state.timestamp,
                eval_now=eval_now,
            )
            if clock_error is not None:
                self._emit_alert(
                    AlertSeverity.CRITICAL,
                    "Risk evaluation halted due to clock anomaly",
                    {"detail": clock_error},
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.HALTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.CLOCK_ANOMALY_HALT,),
                    approved_lots=0.0,
                    detail=clock_error,
                    start_perf=start_perf,
                )

            ts_utc = portfolio_state.timestamp.astimezone(UTC)

            # 2. Kill switch & per-strategy suspension (fail-closed)
            ks_state: KillSwitchState = self._kill_switch.status()
            if ks_state.global_halted and not intent.reduce_only:
                self._emit_alert(
                    AlertSeverity.CRITICAL,
                    "Order vetoed: global kill switch active",
                    {"reason": ks_state.reason, "intent_id": intent.intent_id},
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.HALTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.KILL_SWITCH_GLOBAL,),
                    approved_lots=0.0,
                    detail=f"Global kill switch active: {ks_state.reason}",
                    start_perf=start_perf,
                )

            if (
                intent.strategy_id in ks_state.suspended_strategies
                and not intent.reduce_only
            ):
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.STRATEGY_SUSPENDED,),
                    approved_lots=0.0,
                    detail=f"Strategy {intent.strategy_id!r} is suspended",
                    start_perf=start_perf,
                )

            # 3. Equity & drawdown circuit breakers (daily 2.5%, rolling 5d 4%, 20d 6%)
            equity_usd = float(portfolio_state.equity_usd)
            if not math.isfinite(equity_usd) or equity_usd <= 0.0:
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.INSUFFICIENT_EQUITY,),
                    approved_lots=0.0,
                    detail=f"Equity <= 0 or non-finite ({equity_usd})",
                    start_perf=start_perf,
                )

            daily_dd_frac, daily_halted = self._daily_tracker.update(ts_utc, equity_usd)
            rolling_halted, binding_window = self._rolling_breaker.update(
                ts_utc, equity_usd
            )
            self._last_seen_at = ts_utc

            self._metrics.set_gauge("risk.equity_usd", equity_usd)
            self._metrics.set_gauge("risk.daily_dd_pct", daily_dd_frac * 100.0)
            self._metrics.set_gauge(
                "risk.rolling_5d_dd_pct",
                self._rolling_breaker.drawdowns.get(5, 0.0) * 100.0,
            )
            self._metrics.set_gauge(
                "risk.rolling_20d_dd_pct",
                self._rolling_breaker.drawdowns.get(20, 0.0) * 100.0,
            )
            self._metrics.set_gauge(
                "risk.rolling_risk_multiplier",
                self._rolling_breaker.risk_multiplier,
            )

            # Persist updated drawdown state atomically even if subsequent checks reject
            fx_rates = self._resolve_fx_rates(fx_to_usd)
            open_risk_usd, open_risk_err = self._compute_open_risk(
                portfolio_state, fx_rates
            )
            self._persist_state(
                ts_utc=ts_utc,
                equity_usd=equity_usd,
                open_risk_usd=open_risk_usd if open_risk_err is None else 0.0,
                ks_state=ks_state,
            )

            if daily_halted and not intent.reduce_only:
                self._emit_alert(
                    AlertSeverity.CRITICAL,
                    "Daily drawdown halt active",
                    {
                        "daily_dd_pct": round(daily_dd_frac * 100.0, 3),
                        "limit_pct": self._limits.daily_drawdown_halt_pct,
                    },
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.HALTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.DAILY_DD_HALT,),
                    approved_lots=0.0,
                    detail=(
                        f"Daily drawdown {daily_dd_frac:.2%} >= halt "
                        f"{self._limits.daily_drawdown_halt_pct:.2f}%"
                    ),
                    start_perf=start_perf,
                )

            if (
                rolling_halted
                and binding_window is not None
                and not intent.reduce_only
            ):
                code = rolling_reason_code(binding_window)
                self._emit_alert(
                    AlertSeverity.CRITICAL,
                    f"Rolling {binding_window.days}D drawdown breaker active",
                    {
                        "window_days": binding_window.days,
                        "limit_pct": binding_window.limit_pct * 100.0,
                    },
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.HALTED,
                    decided_at=decided_at,
                    reason_codes=(code,),
                    approved_lots=0.0,
                    detail=(
                        f"Rolling {binding_window.days}D drawdown halt active "
                        f"(limit {binding_window.limit_pct:.2%})"
                    ),
                    start_perf=start_perf,
                )

            rolling_multiplier = float(self._rolling_breaker.risk_multiplier)
            throttle_codes = tuple(
                rolling_throttle_reason_code(window)
                for window in self._rolling_breaker.breached
            )
            if throttle_codes:
                self._emit_alert(
                    AlertSeverity.WARNING,
                    "Rolling drawdown soft-scale active",
                    {
                        "risk_multiplier": rolling_multiplier,
                        "breached_windows": [
                            w.days for w in self._rolling_breaker.breached
                        ],
                    },
                )

            if intent.reduce_only:
                return self._evaluate_reduce_only(
                    intent, portfolio_state, decided_at, start_perf
                )

            # 4. Concurrent position cap
            open_positions = portfolio_state.open_positions
            if len(open_positions) >= self._limits.max_concurrent_positions:
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.MAX_POSITIONS_REACHED,),
                    approved_lots=0.0,
                    detail=(
                        f"Open positions {len(open_positions)} >= "
                        f"max {self._limits.max_concurrent_positions}"
                    ),
                    start_perf=start_perf,
                )

            # 5. Broker symbol specification lookup (fail-closed)
            spec = self._profile.symbols.get(intent.symbol)
            if spec is None:
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(RiskReasonCode.SYMBOL_NOT_OFFERED,),
                    approved_lots=0.0,
                    detail=(
                        f"Symbol {intent.symbol!r} not offered on "
                        f"{self._profile.profile_id}"
                    ),
                    start_perf=start_perf,
                )

            if open_risk_err is not None:
                reason = (
                    RiskReasonCode.MISSING_FX_RATE
                    if "FX" in open_risk_err
                    else RiskReasonCode.MISSING_SIZING_SPEC
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(reason,),
                    approved_lots=0.0,
                    detail=open_risk_err,
                    start_perf=start_perf,
                )

            # 6. Stop / target geometry, stops_level, and 1:2.5 R:R check
            geom_res = self._validate_stop_and_target(intent, spec)
            if isinstance(geom_res[0], RiskReasonCode):
                err_code = geom_res[0]
                err_detail = str(geom_res[1])
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(err_code,),
                    approved_lots=0.0,
                    detail=err_detail,
                    start_perf=start_perf,
                )
            stop_distance = float(geom_res[0])
            target_distance = (
                float(geom_res[1]) if isinstance(geom_res[1], (int, float)) else None
            )

            # 7. Fixed-fractional ATR sizing rounded DOWN to lot_step
            # Owner ruling (ADR-0012): minimum-lot risk exception NEVER applies
            # to scalping intents.
            is_scalping = intent.correlation_id.startswith(
                "horizon:SCALPING"
            ) or intent.strategy_id.upper().startswith("SCALP_")
            open_min_lot_exceptions = self._count_open_min_lot_exceptions(
                portfolio_state, fx_rates, equity_usd
            )
            sizing = size_fixed_fractional(
                symbol=intent.symbol,
                equity_usd=equity_usd,
                current_open_risk_usd=open_risk_usd,
                stop_distance=stop_distance,
                target_distance=target_distance,
                requested_lots=intent.lots,
                spec=spec,
                profile=self._profile,
                fx_to_usd=fx_rates,
                max_risk_per_trade_frac=self._limits.max_risk_per_trade_pct / 100.0,
                max_aggregate_risk_frac=self._limits.max_aggregate_risk_pct / 100.0,
                strength=strength,
                vol_scale=vol_scale * rolling_multiplier,
                include_costs_in_risk_budget=self._ext.include_costs_in_risk_budget,
                bar_spread_price=bar_spread_price,
                rt_cost_per_lot_override_usd=rt_cost_per_lot_override_usd,
                allow_min_lot_exception=not is_scalping,
                min_lot_exception_max_risk_frac=(
                    self._limits.min_lot_exception_max_risk_pct / 100.0
                ),
                min_lot_exception_max_concurrent=(
                    self._limits.min_lot_exception_max_concurrent
                ),
                open_min_lot_exceptions=open_min_lot_exceptions,
            )
            if not sizing.approved:
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(sizing.reason_code,),
                    approved_lots=0.0,
                    detail=sizing.detail,
                    start_perf=start_perf,
                )

            # 8. Audit-requested limits: currency exposure, correlation, margin
            try:
                ccy_check = check_currency_exposure(
                    candidate_symbol=intent.symbol,
                    candidate_spec=spec,
                    candidate_risk_usd=sizing.risk_usd,
                    open_positions=open_positions,
                    equity_usd=equity_usd,
                    profile=self._profile,
                    fx_to_usd=fx_rates,
                    max_currency_risk_pct=(
                        max(
                            self._ext.max_currency_risk_pct,
                            self._limits.min_lot_exception_max_risk_pct,
                        )
                        if sizing.used_min_lot_exception
                        else self._ext.max_currency_risk_pct
                    ),
                )
                if not ccy_check.passed and ccy_check.reason_code is not None:
                    return self._build_decision(
                        intent=intent,
                        verdict=RiskVerdict.REJECTED,
                        decided_at=decided_at,
                        reason_codes=(ccy_check.reason_code,),
                        approved_lots=0.0,
                        detail=ccy_check.detail,
                        start_perf=start_perf,
                    )

                corr_check = check_correlation_concentration(
                    candidate_symbol=intent.symbol,
                    candidate_spec=spec,
                    candidate_risk_usd=sizing.risk_usd,
                    open_positions=open_positions,
                    equity_usd=equity_usd,
                    profile=self._profile,
                    fx_to_usd=fx_rates,
                    max_correlated_risk_pct=(
                        max(
                            self._ext.max_correlated_risk_pct,
                            self._limits.min_lot_exception_max_risk_pct,
                        )
                        if sizing.used_min_lot_exception
                        else self._ext.max_correlated_risk_pct
                    ),
                    correlation_groups=self._ext.correlation_groups,
                )
                if not corr_check.passed and corr_check.reason_code is not None:
                    return self._build_decision(
                        intent=intent,
                        verdict=RiskVerdict.REJECTED,
                        decided_at=decided_at,
                        reason_codes=(corr_check.reason_code,),
                        approved_lots=0.0,
                        detail=corr_check.detail,
                        start_perf=start_perf,
                    )

                margin_check = check_margin_and_leverage(
                    candidate_symbol=intent.symbol,
                    candidate_spec=spec,
                    candidate_lots=sizing.lots,
                    candidate_entry_price=intent.entry_price,
                    open_positions=open_positions,
                    equity_usd=equity_usd,
                    profile=self._profile,
                    fx_to_usd=fx_rates,
                    max_margin_utilization_pct=self._ext.max_margin_utilization_pct,
                    max_effective_leverage=self._ext.max_effective_leverage,
                )
                if not margin_check.passed and margin_check.reason_code is not None:
                    return self._build_decision(
                        intent=intent,
                        verdict=RiskVerdict.REJECTED,
                        decided_at=decided_at,
                        reason_codes=(margin_check.reason_code,),
                        approved_lots=0.0,
                        detail=margin_check.detail,
                        start_perf=start_perf,
                    )
            except RiskVetoError as exc:
                reason = (
                    RiskReasonCode.MISSING_FX_RATE
                    if "FX" in str(exc)
                    else RiskReasonCode.MISSING_SIZING_SPEC
                )
                return self._build_decision(
                    intent=intent,
                    verdict=RiskVerdict.REJECTED,
                    decided_at=decided_at,
                    reason_codes=(reason,),
                    approved_lots=0.0,
                    detail=str(exc),
                    start_perf=start_perf,
                )

            self._metrics.set_gauge(
                "risk.open_risk_usd", open_risk_usd + sizing.risk_usd
            )
            approval_reasons: tuple[RiskReasonCode, ...] = (sizing.reason_code,)
            approval_detail = sizing.detail
            if throttle_codes:
                approval_reasons = (sizing.reason_code, *throttle_codes)
                approval_detail = (
                    f"{sizing.detail}; rolling drawdown soft-scale "
                    f"{rolling_multiplier:.2f}x"
                )
            return self._build_decision(
                intent=intent,
                verdict=RiskVerdict.APPROVED,
                decided_at=decided_at,
                reason_codes=approval_reasons,
                approved_lots=sizing.lots,
                detail=approval_detail,
                start_perf=start_perf,
            )

    def evaluate_modification(
        self,
        proposal: ManagementProposal,
        position: ManagedPosition,
        quote: QuoteView,
        spec: BrokerSpecView,
        now: datetime,
        *,
        daily_loss_limit_reached: bool = False,
        halted: bool = False,
    ) -> ModificationDecision:
        """Evaluate a trade-management modification proposal (ADR-0007).

        Same checks as the former separate ``ModificationRiskGate``: stale
        proposals, monotonic stops, broker distance, partial lots, and the
        halt / daily-loss rules. Decisions are signed with this authority's
        signing key. ``halted`` is supplied by the caller; this method does not
        read the kill switch itself.
        """
        with self._lock:
            return self._modification_gate.evaluate_modification(
                proposal,
                position,
                quote,
                spec,
                now,
                daily_loss_limit_reached=daily_loss_limit_reached,
                halted=halted,
            )

    def verify_modification_signature(self, decision: ModificationDecision) -> bool:
        """Verify the HMAC-SHA256 signature on a modification decision."""
        return self._modification_gate.verify_signature(decision)

    def verify_signature(self, decision: ModificationDecision) -> bool:
        """Alias of :meth:`verify_modification_signature`.

        Lets the authority satisfy the ``ModificationRiskEvaluator`` interface
        used by trade-management coordinators.
        """
        return self.verify_modification_signature(decision)

    def _validate_clocks(
        self,
        *,
        intent_ts: datetime,
        portfolio_ts: datetime,
        eval_now: datetime,
    ) -> str | None:
        if intent_ts.tzinfo is None:
            return "Intent created_at timestamp is timezone-naive"
        if portfolio_ts.tzinfo is None:
            return "PortfolioState timestamp is timezone-naive"
        if eval_now.tzinfo is None:
            return "Authority clock timestamp is timezone-naive"

        p_utc = portfolio_ts.astimezone(UTC)
        i_utc = intent_ts.astimezone(UTC)
        now_utc = eval_now.astimezone(UTC)

        if self._last_seen_at is not None:
            backward_sec = (self._last_seen_at - p_utc).total_seconds()
            if backward_sec > self._ext.max_clock_skew_seconds:
                return (
                    f"Portfolio timestamp regressed by {backward_sec:.1f}s "
                    f"(max allowed {self._ext.max_clock_skew_seconds:.1f}s)"
                )

        if abs((i_utc - p_utc).total_seconds()) > self._ext.max_clock_skew_seconds:
            return (
                f"Intent timestamp {i_utc.isoformat()} skews from portfolio "
                f"timestamp {p_utc.isoformat()} beyond "
                f"{self._ext.max_clock_skew_seconds:.1f}s"
            )

        if self._enforce_wall_clock:
            wall_skew = abs((now_utc - p_utc).total_seconds())
            if wall_skew > self._ext.max_clock_skew_seconds:
                return (
                    f"Wall-clock skew {wall_skew:.1f}s exceeds "
                    f"max {self._ext.max_clock_skew_seconds:.1f}s"
                )
        return None

    def _evaluate_reduce_only(
        self,
        intent: OrderIntent,
        portfolio_state: PortfolioState,
        decided_at: datetime,
        start_perf: float,
    ) -> RiskDecision:
        """Approve or reject an explicit reduce-only close."""
        pos, code, detail = self._reducing_position(
            intent, portfolio_state.open_positions
        )
        if pos is not None:
            return self._approve_reducing_intent(
                intent=intent,
                position=pos,
                decided_at=decided_at,
                start_perf=start_perf,
            )
        return self._build_decision(
            intent=intent,
            verdict=RiskVerdict.REJECTED,
            decided_at=decided_at,
            reason_codes=(code or RiskReasonCode.REDUCE_ONLY_NO_MATCHING_POSITION,),
            approved_lots=0.0,
            detail=detail,
            start_perf=start_perf,
        )

    def _reducing_position(
        self,
        intent: OrderIntent,
        open_positions: tuple[Position, ...] | list[Position],
    ) -> tuple[Position | None, RiskReasonCode | None, str]:
        """Find the open position a reduce-only intent would reduce or flatten.

        Positions are matched by broker ticket (when the intent names one via
        ``reduce_position_id``) and symbol, never by strategy label: broker
        snapshots carry the MT5 comment (``apex:<id>``) as ``strategy_id``.
        Returns ``(position, None, "")`` on a match, otherwise
        ``(None, reason_code, detail)`` describing why the close is refused.
        """
        if not intent.reduce_only:
            return None, None, ""
        ticket = intent.reduce_position_id.strip()
        candidates: list[Position] = []
        for pos in open_positions:
            if pos.symbol != intent.symbol:
                continue
            if ticket and pos.position_id != ticket:
                continue
            if pos.side is intent.side:
                continue
            candidates.append(pos)
        if not candidates:
            target = f" ticket {ticket}" if ticket else ""
            return (
                None,
                RiskReasonCode.REDUCE_ONLY_NO_MATCHING_POSITION,
                (
                    "REDUCE_ONLY_NO_MATCHING_POSITION: reduce-only intent "
                    f"{intent.intent_id} does not reduce an open opposite "
                    f"{intent.symbol}{target} position; refusing to open exposure"
                ),
            )
        if len(candidates) > 1:
            return (
                None,
                RiskReasonCode.REDUCE_ONLY_AMBIGUOUS_POSITION,
                (
                    "REDUCE_ONLY_AMBIGUOUS_POSITION: reduce-only intent "
                    f"{intent.intent_id} matches {len(candidates)} open "
                    f"{intent.symbol} positions; name the broker ticket via "
                    "reduce_position_id"
                ),
            )
        pos = candidates[0]
        if intent.lots > pos.lots + 1e-9:
            return (
                None,
                RiskReasonCode.REDUCE_ONLY_EXCEEDS_POSITION,
                (
                    "REDUCE_ONLY_EXCEEDS_POSITION: reduce-only intent "
                    f"{intent.intent_id} lots {intent.lots} exceed open position "
                    f"{pos.position_id} lots {pos.lots}"
                ),
            )
        return pos, None, ""

    def _approve_reducing_intent(
        self,
        *,
        intent: OrderIntent,
        position: Position,
        decided_at: datetime,
        start_perf: float,
    ) -> RiskDecision:
        """Approve a risk-reducing close without applying entry-stop geometry."""
        entry = float(intent.entry_price)
        if not math.isfinite(entry) or entry <= 0.0:
            return self._build_decision(
                intent=intent,
                verdict=RiskVerdict.REJECTED,
                decided_at=decided_at,
                reason_codes=(RiskReasonCode.REDUCE_ONLY_INVALID_PRICE,),
                approved_lots=0.0,
                detail=f"Close intent entry ({entry}) must be finite and positive",
                start_perf=start_perf,
            )
        approved_lots = min(float(intent.lots), float(position.lots))
        if approved_lots <= 0.0:
            return self._build_decision(
                intent=intent,
                verdict=RiskVerdict.REJECTED,
                decided_at=decided_at,
                reason_codes=(RiskReasonCode.REDUCE_ONLY_EXCEEDS_POSITION,),
                approved_lots=0.0,
                detail="Close intent lots must be positive",
                start_perf=start_perf,
            )
        return self._build_decision(
            intent=intent,
            verdict=RiskVerdict.APPROVED,
            decided_at=decided_at,
            reason_codes=(RiskReasonCode.APPROVED,),
            approved_lots=approved_lots,
            detail=(
                f"Approved reducing close of {position.side.value} "
                f"{position.lots} {position.symbol}"
            ),
            start_perf=start_perf,
        )

    def _validate_stop_and_target(
        self,
        intent: OrderIntent,
        spec: SymbolSpec,
    ) -> tuple[float, float | None] | tuple[RiskReasonCode, str]:
        entry = float(intent.entry_price)
        stop = float(intent.stop_price)
        if (
            not (math.isfinite(entry) and math.isfinite(stop))
            or entry <= 0.0
            or stop <= 0.0
        ):
            return (
                RiskReasonCode.INVALID_STOP,
                f"Entry ({entry}) and stop ({stop}) must be finite and positive",
            )

        stop_distance = entry - stop if intent.side is Side.LONG else stop - entry
        if stop_distance <= 0.0:
            return (
                RiskReasonCode.INVALID_STOP,
                f"Stop {stop} is on wrong side of {intent.side.value} entry {entry}",
            )

        if self._ext.enforce_stops_level:
            min_stop = min_stop_distance_price(
                spec, point_size_ratio=self._ext.point_size_ratio
            )
            if min_stop > 0.0 and stop_distance < min_stop - 1e-12:
                return (
                    RiskReasonCode.STOPS_LEVEL_VIOLATION,
                    f"Stop {stop_distance:.6f} < broker stops_level {min_stop:.6f}",
                )

        target_distance: float | None = None
        if intent.target_price is not None:
            target = float(intent.target_price)
            if not math.isfinite(target) or target <= 0.0:
                return (
                    RiskReasonCode.MIN_RR_VIOLATION,
                    f"Invalid target price: {target}",
                )
            target_distance = (
                target - entry if intent.side is Side.LONG else entry - target
            )
            if target_distance <= 0.0:
                return (
                    RiskReasonCode.MIN_RR_VIOLATION,
                    (
                        f"Target {target} on wrong side of "
                        f"{intent.side.value} entry {entry}"
                    ),
                )
            rr = target_distance / stop_distance
            if rr + 1e-9 < self._limits.min_reward_to_risk:
                return (
                    RiskReasonCode.MIN_RR_VIOLATION,
                    f"R:R {rr:.2f} < minimum {self._limits.min_reward_to_risk:.2f}",
                )
        elif self._ext.require_target_for_rr:
            return (
                RiskReasonCode.MIN_RR_VIOLATION,
                "Target price required under strict R:R enforcement",
            )

        return stop_distance, target_distance

    def _count_open_min_lot_exceptions(
        self,
        portfolio_state: PortfolioState,
        fx_rates: Mapping[str, float],
        equity_usd: float,
    ) -> int:
        if equity_usd <= 0.0:
            return 0
        std_cap_usd = equity_usd * (self._limits.max_risk_per_trade_pct / 100.0)
        count = 0
        for pos in portfolio_state.open_positions:
            spec = self._profile.symbols.get(pos.symbol)
            if spec is None:
                continue
            try:
                pos_risk = compute_position_risk_usd(pos, spec, fx_rates)
            except RiskVetoError:
                continue
            if pos_risk > std_cap_usd + 1e-9:
                count += 1
        return count

    def _compute_open_risk(
        self,
        portfolio_state: PortfolioState,
        fx_rates: Mapping[str, float],
    ) -> tuple[float, str | None]:
        total = 0.0
        for pos in portfolio_state.open_positions:
            spec = self._profile.symbols.get(pos.symbol)
            if spec is None:
                return 0.0, f"Missing broker symbol spec for open position {pos.symbol}"
            try:
                total += compute_position_risk_usd(pos, spec, fx_rates)
            except RiskVetoError as exc:
                return 0.0, str(exc)
        return total, None

    def _persist_state(
        self,
        *,
        ts_utc: datetime,
        equity_usd: float,
        open_risk_usd: float,
        ks_state: KillSwitchState,
    ) -> None:
        rstate = RiskState(
            as_of=ts_utc,
            equity_usd=equity_usd,
            daily_start_equity_usd=self._daily_tracker.day_start_equity,
            rolling_5d_peak_equity_usd=self._rolling_breaker.peak_for_days(
                5, fallback=equity_usd
            ),
            rolling_20d_peak_equity_usd=self._rolling_breaker.peak_for_days(
                20, fallback=equity_usd
            ),
            open_risk_usd=open_risk_usd,
            kill_switch=ks_state,
        )
        self._last_risk_state = rstate
        if self._state_store is not None:
            self._state_store.save_snapshot(
                risk_state=rstate,
                daily_tracker=self._daily_tracker.to_dict(),
                rolling_history=self._rolling_breaker.history_snapshot(),
                last_seen_at=self._last_seen_at,
            )
