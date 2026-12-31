"""Autonomous scalping decision pipeline integrated with APEX OMS & protection.

Safety invariants:
- Never builds a parallel execution system: routes approved intents strictly
  through DefaultOrderManagementSystem + IndependentRiskAuthority.
- Never submits live/demo orders while ExecutionInterlock is disabled.
- Requires a valid ApprovalRecord before forwarding any OrderIntent.
- Sizes every OrderIntent strictly through capital-aware sizing
  (size_position_from_equity) and skips any trade whose minimum lot exceeds
  the per-trade risk budget (MIN_LOT_EXCEEDS_RISK); never rounds up to 0.01.
- Integrates DefaultReconciler, ProtectionVerifierAdapter, and
  EmergencyProtectionController (owner default: re-place stop, else flatten & halt).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

from apex.config import ExecutionSafetyConfig
from apex.domain import Order, OrderIntent, OrderType, Position, RiskVetoError
from apex.execution import DefaultOrderManagementSystem, ExecutionInterlock
from apex.observability import get_logger
from apex.portfolio import PortfolioState
from apex.reconciliation import DefaultReconciler, ReconciliationOutcome
from apex.scalping.agents import FinalApprovalCoordinator
from apex.scalping.capital import (
    AccountType,
    PositionSizingResult,
    SymbolSizingSpec,
    size_position_from_equity,
)
from apex.scalping.horizons import (
    AdaptiveHorizonChallenger,
    EqualWeightHorizonAllocator,
    HorizonAllocator,
    HorizonBudgetConfig,
    TradingHorizon,
)
from apex.scalping.kill_switch import CircuitBreakerMonitor, StrategyKillSwitch
from apex.scalping.scanner import PulseScanner
from apex.scalping.types import (
    ApprovalRecord,
    CircuitBreakerStatus,
    MarketSnapshot,
    ScalpingDashboardSnapshot,
    ScalpingMode,
    ScalpingOpportunity,
)
from apex.trade_management import (
    BrokerSpecView,
    EmergencyProtectionController,
    EmergencyResponse,
    ManagedPosition,
    ProtectionVerifierAdapter,
    broker_view_from_domain_position,
)

__all__ = [
    "PulseCycleOutcome",
    "ScalpingExecutionPipeline",
]

_LOGGER = get_logger("apex.scalping.pipeline")


@dataclass(frozen=True, slots=True)
class PulseCycleOutcome:
    """Result of running one full scan -> multi-agent approval -> execution cycle."""

    timestamp: datetime
    mode: ScalpingMode
    circuit_breaker: CircuitBreakerStatus
    opportunities_scanned: int
    approval_records: tuple[ApprovalRecord, ...]
    submitted_orders: tuple[Order, ...]
    dashboard: ScalpingDashboardSnapshot


class ScalpingExecutionPipeline:
    """End-to-end scalping decision layer integrated on top of src/apex."""

    def __init__(
        self,
        *,
        mode: ScalpingMode = ScalpingMode.OBSERVATION,
        scanner: PulseScanner,
        coordinator: FinalApprovalCoordinator,
        strategy_kill_switch: StrategyKillSwitch,
        circuit_breaker: CircuitBreakerMonitor | None = None,
        oms: DefaultOrderManagementSystem | None = None,
        reconciler: DefaultReconciler | None = None,
        protection_verifier: ProtectionVerifierAdapter | None = None,
        emergency_controller: EmergencyProtectionController | None = None,
        execution_interlock: ExecutionInterlock | None = None,
        horizon_allocator: HorizonAllocator | None = None,
        shadow_horizon_challenger: AdaptiveHorizonChallenger | None = None,
        horizon_budget: HorizonBudgetConfig | None = None,
        sizing_specs: Mapping[str, SymbolSizingSpec] | None = None,
        account_type: AccountType = AccountType.PRO,
        max_risk_per_trade_pct: float = 1.0,
        audit_log_path: Path | None = None,
    ) -> None:
        if not (0.0 < max_risk_per_trade_pct <= 1.0):
            msg = "max_risk_per_trade_pct must be in (0.0, 1.0] (charter ceiling)"
            raise ValueError(msg)
        self._mode = mode
        self._scanner = scanner
        self._coordinator = coordinator
        self._strategy_ks = strategy_kill_switch
        self._cb = (
            circuit_breaker if circuit_breaker is not None else CircuitBreakerMonitor()
        )
        self._oms = oms
        self._reconciler = reconciler
        self._verifier = (
            protection_verifier
            if protection_verifier is not None
            else ProtectionVerifierAdapter()
        )
        self._emergency = (
            emergency_controller
            if emergency_controller is not None
            else EmergencyProtectionController()
        )
        self._interlock = (
            execution_interlock
            if execution_interlock is not None
            else ExecutionInterlock(ExecutionSafetyConfig())
        )
        self._horizon_allocator: HorizonAllocator = (
            horizon_allocator
            if horizon_allocator is not None
            else EqualWeightHorizonAllocator()
        )
        self._shadow_challenger = (
            shadow_horizon_challenger
            if shadow_horizon_challenger is not None
            else AdaptiveHorizonChallenger()
        )
        self._horizon_budget = (
            horizon_budget if horizon_budget is not None else HorizonBudgetConfig()
        )
        self._sizing_specs: Mapping[str, SymbolSizingSpec] = (
            dict(sizing_specs) if sizing_specs is not None else {}
        )
        self._account_type = account_type
        self._max_risk_per_trade_pct = max_risk_per_trade_pct
        self._audit_path = audit_log_path

    @property
    def mode(self) -> ScalpingMode:
        """Return the configured pipeline mode."""
        return self._mode

    @property
    def execution_interlock(self) -> ExecutionInterlock:
        """Return the live execution interlock (must remain disabled in observation)."""
        return self._interlock

    def _resolve_sizing_spec(
        self,
        snap: MarketSnapshot,
        override_specs: Mapping[str, SymbolSizingSpec] | None = None,
    ) -> SymbolSizingSpec:
        """Return broker SymbolSizingSpec, deriving from snapshot if omitted."""
        if override_specs is not None and snap.symbol in override_specs:
            return override_specs[snap.symbol]
        if snap.symbol in self._sizing_specs:
            return self._sizing_specs[snap.symbol]
        tick_value_usd = snap.point_size * snap.contract_size * snap.quote_to_usd
        return SymbolSizingSpec(
            symbol=snap.symbol,
            contract_size=snap.contract_size,
            min_lot=0.01,
            lot_step=0.01,
            tick_size=snap.point_size,
            tick_value_usd=tick_value_usd,
            account_type=self._account_type,
        )

    def _build_intent(
        self,
        opp: ScalpingOpportunity,
        snap: MarketSnapshot,
        equity_usd: float,
        now: datetime,
        *,
        sizing_spec: SymbolSizingSpec | None = None,
    ) -> tuple[OrderIntent | None, PositionSizingResult]:
        spec = (
            sizing_spec if sizing_spec is not None else self._resolve_sizing_spec(snap)
        )
        sizing = size_position_from_equity(
            equity_usd=equity_usd,
            stop_distance=opp.stop_distance,
            spec=spec,
            max_risk_pct=self._max_risk_per_trade_pct,
        )
        if not sizing.feasible or sizing.lots <= 0.0:
            return None, sizing

        raw = f"intent|{opp.opportunity_id}|{now.isoformat()}"
        intent_id = f"sint-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:14]}"
        intent = OrderIntent(
            intent_id=intent_id,
            strategy_id=opp.strategy_id,
            symbol=opp.symbol,
            side=opp.side,
            order_type=OrderType.MARKET,
            lots=sizing.lots,
            entry_price=opp.entry_price,
            stop_price=opp.stop_loss,
            target_price=opp.take_profit,
            risk_usd=sizing.risk_usd,
            created_at=now.astimezone(UTC),
            correlation_id=f"horizon:{TradingHorizon.SCALPING.value}|{opp.opportunity_id}",
            signal_id=opp.opportunity_id,
            portfolio_weight=self._horizon_allocator.allocate(
                active_horizons=(
                    TradingHorizon.SWING,
                    TradingHorizon.INTRADAY,
                    TradingHorizon.SCALPING,
                )
            ).weights.get(TradingHorizon.SCALPING, 0.333333),
        )
        return intent, sizing

    def _append_audit(self, record: dict[str, object]) -> None:
        if self._audit_path is None:
            return
        self._audit_path.parent.mkdir(parents=True, exist_ok=True)
        with self._audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")

    def verify_order_and_protection(
        self,
        *,
        managed: ManagedPosition,
        broker_position: Position | None,
        now: datetime,
        tick_size: float = 1e-5,
        broker_connected: bool = True,
        feed_stale: bool = False,
    ) -> EmergencyResponse:
        """Verify broker-side stop protection and invoke owner emergency policy.

        Catches sl=0 / None / mismatched stop via ProtectionVerifierAdapter and
        executes owner default: re-place stop, else flatten and halt new entries.
        """
        ts = now.astimezone(UTC)
        broker_view = (
            broker_view_from_domain_position(broker_position, ts)
            if broker_position is not None
            else None
        )
        spec = BrokerSpecView(
            tick_size=tick_size,
            digits=5,
            stops_level_price=tick_size * 2.0,
            min_lot=0.01,
            lot_step=0.01,
        )
        status = self._verifier.verify_position(
            managed,
            broker_view,
            spec=spec,
            broker_connected=broker_connected,
            feed_stale=feed_stale,
        )
        return self._emergency.handle_position_protection(
            managed,
            broker_view,
            status,
            now=ts,
            tick_size=tick_size,
            broker_connected=broker_connected,
            feed_stale=feed_stale,
        )

    def reconcile_with_broker(
        self,
        *,
        local_positions: Sequence[Position],
        broker_positions: Sequence[Position],
        local_orders: Sequence[Order],
        broker_orders: Sequence[Order],
        local_equity_usd: float,
        broker_equity_usd: float,
        now: datetime,
    ) -> ReconciliationOutcome:
        """Run APEX DefaultReconciler to detect phantom trades or mismatches."""
        if self._reconciler is None:
            msg = "Reconciler is not configured on ScalpingExecutionPipeline"
            raise RuntimeError(msg)
        _ = now
        report = self._reconciler.reconcile(
            local_positions=local_positions,
            broker_positions=broker_positions,
            local_orders=local_orders,
            broker_orders=broker_orders,
            local_equity_usd=local_equity_usd,
            broker_equity_usd=broker_equity_usd,
        )
        return self._reconciler.evaluate_report(report)

    def run_pulse(
        self,
        *,
        snapshots: Sequence[MarketSnapshot],
        portfolio_state: PortfolioState,
        account_balance_usd: float,
        free_margin_usd: float,
        floating_pnl_usd: float = 0.0,
        mt5_connected: bool = True,
        reconciliation_discrepancy: bool = False,
        protective_stops_unconfirmed: bool = False,
        fx_to_usd: Mapping[str, float] | None = None,
        sizing_specs: Mapping[str, SymbolSizingSpec] | None = None,
        now: datetime | None = None,
    ) -> PulseCycleOutcome:
        """Execute one pulse cycle across all snapshots."""
        ts = now.astimezone(UTC) if now is not None else datetime.now(UTC)
        snap_by_symbol = {s.symbol: s for s in snapshots}
        effective_specs = {
            s.symbol: self._resolve_sizing_spec(s, sizing_specs) for s in snapshots
        }
        scan = self._scanner.scan(
            snapshots,
            equity_usd=portfolio_state.equity_usd,
            sizing_specs=effective_specs,
        )

        any_stale = any(
            s.feed_age_seconds > self._scanner.config.max_feed_age_seconds
            for s in snapshots
        )
        any_latency = any(
            s.latency_ms > self._scanner.config.max_latency_ms for s in snapshots
        )
        all_spread_bad = bool(snapshots) and len(scan.eligible_symbols) == 0

        cb_status = self._cb.evaluate(
            mt5_connected=mt5_connected,
            feed_stale=any_stale,
            spread_abnormal=all_spread_bad,
            latency_excessive=any_latency,
            reconciliation_discrepancy=reconciliation_discrepancy,
            position_sizing_unverified=portfolio_state.equity_usd <= 0.0,
            protective_stops_unconfirmed=protective_stops_unconfirmed,
            daily_risk_limit_reached=(
                portfolio_state.daily_pnl_usd <= -0.025 * portfolio_state.equity_usd
                if portfolio_state.equity_usd > 0.0
                else True
            ),
            abnormal_drawdown=(
                portfolio_state.rolling_5d_dd_pct >= 4.0
                or portfolio_state.rolling_20d_dd_pct >= 6.0
            ),
            agent_infrastructure_healthy=True,
            now=ts,
        )

        approvals: list[ApprovalRecord] = []
        submitted: list[Order] = []
        rejection_counts: Counter[str] = Counter()

        for opp in scan.opportunities:
            snap = snap_by_symbol[opp.symbol]
            intent, sizing = self._build_intent(
                opp,
                snap,
                portfolio_state.equity_usd,
                ts,
                sizing_spec=effective_specs[opp.symbol],
            )
            if intent is None:
                rejection_counts[sizing.reason] += 1
                self._append_audit(
                    {
                        "event": "SCALPING_SIZING_SKIPPED",
                        "timestamp": ts.isoformat(),
                        "mode": self._mode.value,
                        "symbol": opp.symbol,
                        "strategy_id": opp.strategy_id,
                        "side": opp.side.value,
                        "reason": sizing.reason,
                        "equity_usd": round(portfolio_state.equity_usd, 4),
                        "min_lot_risk_usd": sizing.min_lot_risk_usd,
                        "risk_budget_usd": sizing.risk_budget_usd,
                        "stop_distance": opp.stop_distance,
                    }
                )
                continue

            record = self._coordinator.evaluate(
                opp,
                snap,
                intent,
                portfolio_state,
                ts,
                fx_to_usd=fx_to_usd,
            )
            approvals.append(record)

            if not record.approved:
                for veto in record.mandatory_vetoes:
                    rejection_counts[veto] += 1
                if not record.mandatory_vetoes:
                    rejection_counts["CONFIDENCE_BELOW_THRESHOLD"] += 1

            self._append_audit(
                {
                    "event": "SCALPING_DECISION",
                    "timestamp": ts.isoformat(),
                    "mode": self._mode.value,
                    "symbol": opp.symbol,
                    "strategy_id": opp.strategy_id,
                    "side": opp.side.value,
                    "lots": intent.lots,
                    "risk_usd": intent.risk_usd,
                    "rank_score": opp.rank_score,
                    "net_ev_usd": opp.expectancy.expected_value_usd,
                    "net_rr": opp.expectancy.net_rr,
                    "spread_cost_usd": opp.expectancy.spread_cost_usd,
                    "approved": record.approved,
                    "confidence_score": record.confidence_score,
                    "mandatory_vetoes": list(record.mandatory_vetoes),
                    "circuit_breaker_active": cb_status.active,
                }
            )

            # Submit ONLY in SIMULATED mode, with valid ApprovalRecord & inactive CB
            if (
                self._mode is ScalpingMode.SIMULATED
                and not cb_status.active
                and record.approved
                and record.risk_decision is not None
                and self._oms is not None
            ):
                try:
                    order = self._oms.submit_intent(intent, record.risk_decision)
                    submitted.append(order)
                except RiskVetoError as exc:
                    rejection_counts[f"OMS_VETO:{exc}"] += 1
                    _LOGGER.warning(
                        "OMS vetoed scalping intent",
                        extra={"intent_id": intent.intent_id, "reason": str(exc)},
                    )

        dashboard = ScalpingDashboardSnapshot(
            timestamp=ts,
            mode=self._mode,
            account_balance_usd=round(account_balance_usd, 2),
            account_equity_usd=round(portfolio_state.equity_usd, 2),
            free_margin_usd=round(free_margin_usd, 2),
            floating_pnl_usd=round(floating_pnl_usd, 2),
            realized_daily_pnl_usd=round(portfolio_state.daily_pnl_usd, 2),
            open_positions_count=len(portfolio_state.open_positions),
            symbols_scanned=len(snapshots),
            eligible_symbols=scan.eligible_symbols,
            ineligible_symbols=scan.ineligible_symbols,
            regimes_by_symbol=scan.regimes_by_symbol,
            opportunities_found=len(scan.opportunities),
            approvals_count=sum(1 for a in approvals if a.approved),
            rejections_by_reason=MappingProxyType(dict(rejection_counts)),
            strategy_health=MappingProxyType(dict(self._strategy_ks.all_health())),
            circuit_breaker=cb_status,
            agent_correlation=self._coordinator.correlation_tracker.report(),
        )
        return PulseCycleOutcome(
            timestamp=ts,
            mode=self._mode,
            circuit_breaker=cb_status,
            opportunities_scanned=len(scan.opportunities),
            approval_records=tuple(approvals),
            submitted_orders=tuple(submitted),
            dashboard=dashboard,
        )
