"""End-to-end APEX composition root (Layer 8).

Wires the full production pipeline in strict ADR-0005 order:
  Data feed -> DataQualityGate -> Strategies (registry) + RegimeClassifier
  -> Selection (EqualWeight + zero-authority challenger loggers)
  -> PortfolioConstructor -> IndependentRiskAuthority (in-process or IPC)
  -> ExecutionInterlock + OMS -> SimulatedBrokerAdapter (shadow/paper-sim)
  -> DefaultReconciler (mismatch -> kill-switch halt)
  -> HashChainedLedgerStore + Anchor + Heartbeat + Alerts

  DriftMonitor (`apex.monitoring.ForecastBandDriftMonitor`) is not invoked by
  this pipeline. Drift assessment against pre-registered forecast bands runs
  separately; the pipeline only writes the ledgers and heartbeat it needs.

Optional (default OFF): `apex.trade_management` policy, state machine, and
protection/emergency controller. Enabling it never unlocks live execution.
RuntimeConfig selects the shared default economic-calendar snapshot unless
another snapshot is configured or the calendar is explicitly disabled. The
entry gate consumes it through EconomicCalendarAdapter even when trade
management is disabled, and fails closed when the snapshot is unusable.

Safety invariant: `ExecutionInterlock` stays hard-disabled for live execution.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import math
import os
import secrets
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

from apex.brokers import (
    BrokerProfile,
    JsonBrokerProfileLoader,
    SymbolSpec,
    default_profiles_dir,
)
from apex.config import Environment
from apex.data import (
    CRYPTO_24_7_SYMBOLS,
    FailClosedDataQualityGate,
    resolve_broker_session_schedule,
)
from apex.data.sessions import is_market_closed_for_staleness
from apex.domain import (
    ApexError,
    Bar,
    BrokerError,
    ExecutionInterlockError,
    Fill,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    RiskDecision,
    RiskVerdict,
    RiskVetoError,
    Side,
    Signal,
    Timeframe,
)
from apex.execution import (
    ACCOUNT_TRADE_MODE_DEMO,
    DefaultOrderManagementSystem,
    ExecutionInterlock,
    ExecutionMode,
    JsonOmsStateStore,
    Mt5DemoAdapterConfig,
    Mt5DemoBrokerAdapter,
    Mt5DemoWriteBridgeClient,
    Mt5WriteBridgeClient,
    Mt5WriteBridgeGuardError,
    RiskDecisionVerifier,
)
from apex.execution.order_audit import OrderAuditLog
from apex.monitoring.anchor import LocalFileAnchorBackend, anchor_ledgers
from apex.monitoring.controls import FileRiskControl
from apex.monitoring.ledger import HashChainedLedgerStore
from apex.observability import (
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    MetricsRegistry,
    correlation_context,
    get_logger,
)
from apex.portfolio import (
    EqualWeightPortfolioConstructor,
    PortfolioState,
    SlotSpec,
)
from apex.reconciliation import (
    AdapterBrokerSnapshotProvider,
    BrokerSnapshotProvider,
    DefaultReconciler,
    DiscrepancySeverity,
    ReconciliationDiscrepancy,
    ReconciliationReport,
    ReconciliationThresholds,
)
from apex.regimes import CausalTrendVolRegimeClassifier, RegimeState
from apex.risk import (
    AllocationMode,
    FileKillSwitch,
    FileRiskStateStore,
    IndependentRiskAuthority,
    KillSwitch,
    LookbackMode,
    PortfolioSizingParams,
    RiskAuthority,
    RiskAuthorityClient,
    RiskReasonCode,
    RiskStateCorruptionError,
    allocate_portfolio,
    causal_daily_returns,
    resolve_currency_to_usd,
    value_per_price_unit_per_lot_usd,
)
from apex.runtime.calendar import build_calendar_provider, calendar_source_configured
from apex.runtime.config import BookRuntimeConfig, RuntimeConfig
from apex.runtime.demo_alerts import DemoAlertSink
from apex.runtime.demo_execution import DemoExecutionCoordinator
from apex.runtime.demo_profiles import evaluate_scalping_horizon_gate
from apex.runtime.hygiene import (
    NFP_ENTRY_BLACKOUT,
    ROLLOVER_BLACKOUT,
    SPREAD_CAP,
    SPREAD_UNAVAILABLE,
    is_nfp_event,
    is_rollover_blackout,
    spread_points,
    spread_price_from_bar,
)
from apex.runtime.trade_management import (
    ApprovedManagementAction,
    PipelineTradeManager,
    broker_spec_from_symbol,
)
from apex.selection import (
    BmaSkepticalSelector,
    EqualWeightSelector,
    JsonlChallengerLogger,
    ThompsonBanditSelector,
)
from apex.simulation import (
    InstrumentSimSpec,
    LocalSimulatedBrokerAdapter,
    PriceBasis,
    RealisticExecutionSimulator,
    SimulationConfig,
)
from apex.strategies import (
    Strategy,
    StrategyContext,
    StrategyRegistry,
    build_shadow_strategy_registry,
)
from apex.trade_management import (
    BrokerSpecView,
    CalendarError,
    EconomicCalendarProvider,
    EmergencyAction,
    EmergencyConfig,
    EmergencyProtectionController,
    ManagedPosition,
    ManagementAction,
    PositionMgmtState,
    ProtectionStatus,
    ProtectionVerifierAdapter,
    TradeManagementAuditEvent,
)

__all__ = [
    "ApexPipeline",
    "CycleReport",
    "build_fx_rates_from_bars",
    "latest_causal_close",
]

_LOGGER = get_logger("apex.runtime.pipeline")


@dataclass(frozen=True, slots=True)
class CycleReport:
    """Structured telemetry emitted by one `ApexPipeline.step` execution."""

    timestamp: datetime
    bars_ingested: int
    dq_passed_by_symbol: Mapping[str, bool]
    dq_reasons_by_symbol: Mapping[str, tuple[str, ...]]
    signals_emitted: tuple[Signal, ...]
    intents_proposed: tuple[OrderIntent, ...]
    risk_decisions: tuple[RiskDecision, ...]
    orders_submitted: tuple[Order, ...]
    fills: tuple[Fill, ...]
    reconciliation_ok: bool
    reconciliation_discrepancies: tuple[ReconciliationDiscrepancy, ...]
    equity_usd: float
    halted: bool
    ledger_events_written: int
    allocation_mode: str = "equal_weight"
    allocation_weights: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )
    effective_risk_pct_by_book: Mapping[str, float] = field(
        default_factory=lambda: MappingProxyType({})
    )
    shadow_suspended_books: tuple[str, ...] = ()
    calendar_status: str = "CALENDAR_NOT_CONFIGURED"
    dq_passed_by_book: Mapping[str, bool] = field(
        default_factory=lambda: MappingProxyType({})
    )
    dq_reasons_by_book: Mapping[str, tuple[str, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    market_snapshot: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({})
    )


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    Path(tmp).replace(path)


def latest_causal_close(
    bars: Sequence[Bar],
    *,
    as_of: datetime,
) -> float | None:
    """Return the latest finite positive close at or before ``as_of``."""
    as_of_u = as_of.astimezone(UTC)
    latest: Bar | None = None
    for bar in bars:
        ts = bar.timestamp.astimezone(UTC)
        if ts > as_of_u:
            continue
        if latest is None or ts >= latest.timestamp.astimezone(UTC):
            latest = bar
    if latest is None:
        return None
    close = float(latest.close)
    if not math.isfinite(close) or close <= 0.0:
        return None
    return close


def build_fx_rates_from_bars(
    bars_by_symbol: Mapping[str, Sequence[Bar]],
    *,
    as_of: datetime,
    books: Sequence[BookRuntimeConfig] = (),
    provided: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Build a quote-to-USD FX map from causal bars and optional overrides.

    Pair closes are stored under the pair symbol (``USDJPY`` -> 150.0). When a
    conversion can be resolved, the quote currency is also stored as a
    multiplier (``JPY`` -> ``1 / USDJPY``). Caller-supplied ``provided`` rates
    override bar-derived values.
    """
    rates: dict[str, float] = {"USD": 1.0}
    for symbol, bars in bars_by_symbol.items():
        close = latest_causal_close(bars, as_of=as_of)
        if close is not None:
            rates[symbol.upper()] = close

    for book in books:
        fx_symbol = book.fx_symbol.upper() if book.fx_symbol else None
        if fx_symbol and fx_symbol not in rates:
            close = latest_causal_close(bars_by_symbol.get(fx_symbol, ()), as_of=as_of)
            if close is not None:
                rates[fx_symbol] = close

    if provided:
        for key, value in provided.items():
            rate = float(value)
            if math.isfinite(rate) and rate > 0.0:
                rates[str(key).upper()] = rate

    quotes: set[str] = set()
    for symbol in list(rates):
        if len(symbol) == 6 and symbol.isalpha():
            quotes.add(symbol[3:])
            quotes.add(symbol[:3])
    for book in books:
        symbol = book.symbol.upper()
        if len(symbol) == 6 and symbol.isalpha():
            quotes.add(symbol[3:])
        if book.fx_symbol:
            fx_symbol = book.fx_symbol.upper()
            if len(fx_symbol) == 6 and fx_symbol.isalpha():
                quotes.add(fx_symbol[3:])
                quotes.add(fx_symbol[:3])

    for quote in sorted(quotes):
        if quote in {"USD", "USC"}:
            continue
        try:
            rates[quote] = resolve_currency_to_usd(quote, rates)
        except RiskVetoError:
            continue
    return rates


def _stamp_signal_id(signal: Signal) -> Signal:
    """Assign a deterministic signal_id when the strategy omitted one."""
    if signal.signal_id:
        return signal
    raw = (
        f"{signal.strategy_id}|{signal.symbol}|{signal.timeframe.value}|"
        f"{signal.timestamp.isoformat()}|{signal.direction}|{signal.tag}"
    )
    signal_id = f"sig-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"
    return replace(signal, signal_id=signal_id)


def _is_reducing_intent(
    intent: OrderIntent, open_positions: Sequence[Position]
) -> bool:
    if not intent.reduce_only:
        return False
    for pos in open_positions:
        if pos.symbol != intent.symbol:
            continue
        # Match by broker ticket and symbol, never by strategy label: broker
        # snapshots may carry the MT5 comment as strategy_id.
        if intent.reduce_position_id and pos.position_id != intent.reduce_position_id:
            continue
        if pos.side is intent.side:
            continue
        if intent.lots <= pos.lots + 1e-9:
            return True
    return False


def _resolve_signing_key(
    signing_key: bytes | None,
    *,
    require_shared_key: bool = False,
) -> bytes:
    """Return an explicit key, the shared env key, or a process-local CSPRNG key.

    Demo execution signs decisions that the write bridge verifies with
    APEX_RISK_SIGNING_KEY. A process-local random key would make every demo
    order fail signature verification, so demo mode requires the shared key.
    """
    if signing_key is not None:
        if not signing_key:
            msg = "ApexPipeline signing_key must be non-empty"
            raise ExecutionInterlockError(msg)
        return signing_key
    env_key = os.environ.get("APEX_RISK_SIGNING_KEY", "").strip()
    if env_key:
        return env_key.encode("utf-8")
    if require_shared_key:
        msg = (
            "broker_mode='demo' requires APEX_RISK_SIGNING_KEY so signed risk "
            "decisions match the demo write bridge"
        )
        raise ExecutionInterlockError(msg)
    return secrets.token_bytes(32)


def _book_feed_status(
    passed: Mapping[str, bool], reasons: Mapping[str, tuple[str, ...]]
) -> dict[str, Any]:
    return {
        book: {"ok": ok, "reasons": list(reasons.get(book, ()))}
        for book, ok in passed.items()
    }


def _snapshot_tick(
    snapshot: Mapping[str, Any] | None, symbol: str
) -> Mapping[str, Any] | None:
    if snapshot is None:
        return None
    ticks = snapshot.get("ticks", {})
    tick = ticks.get(symbol) if isinstance(ticks, Mapping) else None
    if not isinstance(tick, Mapping):
        return None
    try:
        bid = float(tick["bid"])
        ask = float(tick["ask"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (math.isfinite(bid) and math.isfinite(ask) and bid > 0 and ask >= bid):
        return None
    return tick


def _snapshot_equity_usd(snapshot: Mapping[str, Any]) -> float | None:
    account = snapshot.get("account")
    if not isinstance(account, Mapping):
        return None
    try:
        equity = float(account["equity_usd"])
    except (KeyError, TypeError, ValueError):
        return None
    return equity if math.isfinite(equity) and equity > 0 else None


def _snapshot_entry_errors(
    config: RuntimeConfig,
    snapshot: Mapping[str, Any],
    symbol: str,
    now: datetime,
) -> tuple[str, ...]:
    """Fail closed for a symbol when its live RPyC tick or account read is bad."""
    errors: list[str] = []
    account = snapshot.get("account")
    if not isinstance(account, Mapping) or _snapshot_equity_usd(snapshot) is None:
        errors.append("DQ_ACCOUNT_UNAVAILABLE")
    elif config.broker_mode == "demo" and (
        account.get("trade_mode") != ACCOUNT_TRADE_MODE_DEMO
        or account.get("login") not in config.demo_execution.allowed_logins
    ):
        errors.append("DQ_ACCOUNT_MISMATCH")
    if snapshot.get("terminal_connected") is not True:
        errors.append("DQ_TERMINAL_DISCONNECTED")
    tick = _snapshot_tick(snapshot, symbol)
    if tick is None:
        errors.append("DQ_TICK_UNAVAILABLE")
    else:
        try:
            tick_time = datetime.fromtimestamp(float(tick["time"]), tz=UTC)
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            return (*errors, "DQ_TICK_UNAVAILABLE")
        age = (now - tick_time).total_seconds()
        if age < -60:
            errors.append("DQ_CLOCK_SKEW")
        elif age > 1800 and not is_market_closed_for_staleness(symbol, now, tick_time):
            errors.append("DQ_STALE_TICK")
    return tuple(errors)


def clone_fresh_strategy(strategy: Strategy) -> Strategy:
    """Return an independent copy of ``strategy`` with its initial (fresh) state.

    Strategy metadata holds ``mappingproxy`` objects, which ``copy.deepcopy``
    cannot pickle, so that type is copied explicitly for this call only.
    """
    dispatch = copy._deepcopy_dispatch  # type: ignore[attr-defined]
    sentinel = object()
    previous = dispatch.get(MappingProxyType, sentinel)
    dispatch[MappingProxyType] = lambda mp, memo: MappingProxyType(
        copy.deepcopy(dict(mp), memo)
    )
    try:
        return copy.deepcopy(strategy)
    finally:
        if previous is sentinel:
            del dispatch[MappingProxyType]
        else:
            dispatch[MappingProxyType] = previous


def replay_strategy_state(
    prototype: Strategy,
    *,
    symbol: str,
    timeframe: Timeframe,
    bars: Sequence[Bar],
    regime_label: str | None,
) -> Signal | None:
    """Rebuild a stateful strategy's state from the bars it is given.

    Shadow strategies keep causal state (channel states, shadow positions,
    holding counters) across ``generate_signal`` calls and assume they are
    evaluated once per newly closed bar. A process that evaluates only the
    latest window once, such as the ``--once`` demo loop, starts from fresh
    state and sees only the last bar's transition. Replaying every bar of the
    window on expanding prefixes from a fresh instance reproduces the state a
    continuously running engine would hold, and makes the result independent
    of process lifetime. Prefixes grow, so strategies that index bars by
    ``len(bars) - 1`` see advancing indices.
    """
    strategy = clone_fresh_strategy(prototype)
    signal: Signal | None = None
    for end in range(1, len(bars) + 1):
        signal = strategy.generate_signal(
            StrategyContext(
                symbol=symbol,
                timeframe=timeframe,
                bars=bars[:end],
                regime_label=regime_label,
            )
        )
    return signal


class ApexPipeline:
    """Production composition root wiring all APEX subpackages end-to-end."""

    def __init__(
        self,
        config: RuntimeConfig,
        *,
        broker_profile: BrokerProfile | None = None,
        strategy_registry: StrategyRegistry | None = None,
        dq_gate: FailClosedDataQualityGate | None = None,
        broker_snapshot_provider: BrokerSnapshotProvider | None = None,
        alert_dispatcher: AlertDispatcher | None = None,
        metrics: MetricsRegistry | None = None,
        signing_key: bytes | None = None,
        demo_bridge: Mt5WriteBridgeClient | None = None,
        demo_env_getter: Callable[[str], str | None] | None = None,
        rebuild_strategy_state: bool = False,
    ) -> None:
        self._config = config
        # Live loops that start a fresh process per cycle (``apex run-demo
        # --once``) cannot carry strategy state between bars; rebuild it from
        # the fetched window instead. See ``replay_strategy_state``.
        self._rebuild_strategy_state = bool(rebuild_strategy_state)
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._alerts = alert_dispatcher

        # 0. Hard safety interlock: simulated is default; demo requires all 4 guards.
        self._interlock = ExecutionInterlock(
            config.execution_safety,
            has_non_readonly_credentials=(
                config.broker_mode == "demo"
                and config.execution_safety.live_broker_enabled
            ),
        )
        self._broker_mode = config.broker_mode
        self._env_get: Callable[[str], str | None] = (
            demo_env_getter if demo_env_getter is not None else os.environ.get
        )
        if self._broker_mode == "demo":
            if config.environment is not Environment.DEMO:
                msg = (
                    "broker_mode='demo' requires environment='demo'; "
                    f"got {config.environment.value!r}."
                )
                raise ExecutionInterlockError(msg)
            self._interlock.assert_live_allowed()
            if self._env_get("APEX_DEMO_ORDERS_ENABLED") != "1":
                msg = (
                    "broker_mode='demo' requires APEX_DEMO_ORDERS_ENABLED=1 "
                    "in the process environment."
                )
                raise ExecutionInterlockError(msg)
            if not config.demo_execution.allowed_logins:
                msg = (
                    "broker_mode='demo' requires a non-empty "
                    "demo_execution.allowed_logins allow-list."
                )
                raise ExecutionInterlockError(msg)
            if config.demo_execution.bridge_port == 18812:
                msg = "broker_mode='demo' refuses read-only bridge port 18812."
                raise ExecutionInterlockError(msg)
        else:
            if (
                self._interlock.mode is ExecutionMode.LIVE_BROKER
                or config.execution_safety.live_broker_enabled
            ):
                msg = (
                    "ApexPipeline refuses LIVE_BROKER mode in simulated broker_mode; "
                    "ExecutionInterlock must remain disabled (SIMULATED only)."
                )
                raise ExecutionInterlockError(msg)

        # 1. Persistent state directories
        self._state_dir = Path(config.monitoring.state_dir)
        self._state_dir.mkdir(parents=True, exist_ok=True)
        self._ledgers_dir = self._state_dir / "ledgers"
        self._ledgers_dir.mkdir(parents=True, exist_ok=True)
        self._controls_dir = self._state_dir / "controls"
        self._controls_dir.mkdir(parents=True, exist_ok=True)

        # 2. Broker profile
        if broker_profile is not None:
            self._profile = broker_profile
        else:
            profiles_dir = (
                Path(config.broker_profiles_dir)
                if config.broker_profiles_dir is not None
                else default_profiles_dir()
            )
            loader = JsonBrokerProfileLoader(profiles_dir=profiles_dir)
            self._profile = loader.load(config.broker_profile)

        # 3. Data quality gate (fail-closed)
        self._dq_gate = dq_gate if dq_gate is not None else FailClosedDataQualityGate()

        # 4. Strategy registry + regime classifier
        self._registry: StrategyRegistry = (
            strategy_registry
            if strategy_registry is not None
            else build_shadow_strategy_registry(
                metrics=self._metrics,
                include_mr_diversifiers=True,
            )
        )
        self._regime_classifier = CausalTrendVolRegimeClassifier(
            hysteresis_band=config.regime.hysteresis_band
        )

        # 5. Selection (equal-weight baseline + zero-authority challengers)
        self._selector = EqualWeightSelector(metrics=self._metrics)
        self._challenger_bma = BmaSkepticalSelector(metrics=self._metrics)
        self._challenger_bandit = ThompsonBanditSelector(
            seed=config.simulation.seed, metrics=self._metrics
        )
        self._challenger_logger = JsonlChallengerLogger(
            self._state_dir / "challengers" / "CHALLENGERS_M3_M4.jsonl",
            metrics=self._metrics,
        )

        # 6. Portfolio construction slots
        slots: list[SlotSpec] = []
        self._books_by_strategy: dict[str, BookRuntimeConfig] = {}
        for book in config.books:
            spec = self._require_symbol_spec(book.symbol)
            self._books_by_strategy[book.strategy_id] = book
            slots.append(
                SlotSpec(
                    slot_id=book.book_id,
                    strategy_id=book.strategy_id,
                    symbol=book.symbol,
                    instrument=spec.instrument,
                    priority=book.priority,
                    slot_risk_pct=book.slot_risk_pct,
                    fx_to_usd=book.fx_to_usd,
                    horizon=book.resolved_horizon,
                )
            )
        allow_min_lot_exc = (
            config.environment is Environment.DEMO
            and config.risk.limits.min_lot_exception_max_concurrent >= 1
            and config.risk.limits.min_lot_exception_max_risk_pct
            > config.risk.limits.max_risk_per_trade_pct
        )
        self._portfolio = EqualWeightPortfolioConstructor(
            slots,
            max_concurrent_positions=config.max_concurrent_positions,
            metrics=self._metrics,
            allow_opposite_symbol_positions=config.allow_opposite_symbol_positions,
            max_positions_per_symbol=config.max_positions_per_symbol,
            allow_min_lot_exception=allow_min_lot_exc,
            min_lot_exception_max_risk_pct=(
                config.risk.limits.min_lot_exception_max_risk_pct / 100.0
            ),
            min_lot_exception_max_concurrent=(
                config.risk.limits.min_lot_exception_max_concurrent
            ),
        )

        # 7. Independent Risk Authority (in-process or IPC) + KillSwitch
        self._kill_switch: FileKillSwitch = FileKillSwitch(
            self._controls_dir / "risk_kill_switch.json"
        )
        self._risk_state_store = FileRiskStateStore(self._state_dir / "risk_state.json")
        self._signing_key = _resolve_signing_key(
            signing_key,
            require_shared_key=self._broker_mode == "demo",
        )
        self._in_process_authority: IndependentRiskAuthority | None = None
        self._risk_authority: RiskAuthority
        if config.risk.mode == "ipc":
            if not config.risk.ipc_socket_path:
                msg = "risk.ipc_socket_path is required when risk.mode == 'ipc'"
                raise ExecutionInterlockError(msg)
            self._risk_authority = RiskAuthorityClient(
                Path(config.risk.ipc_socket_path)
            )
        else:
            self._in_process_authority = IndependentRiskAuthority(
                limits=config.risk.limits,
                broker_profile=self._profile,
                kill_switch=self._kill_switch,
                state_store=self._risk_state_store,
                metrics=self._metrics,
                alerts=self._alerts,
                enforce_wall_clock=config.risk.enforce_wall_clock,
                authority_id=config.risk.authority_id,
                signing_key=self._signing_key,
            )
            self._risk_authority = self._in_process_authority

        # 8. Simulated broker + OMS (persisted to JSON for restart recovery)
        sim_specs: dict[str, InstrumentSimSpec] = {}
        price_basis = PriceBasis(config.simulation.price_basis.lower())
        for book in config.books:
            sym = book.symbol.upper()
            if sym in sim_specs:
                continue
            spec = self._require_symbol_spec(sym)
            trades_7 = sym in CRYPTO_24_7_SYMBOLS
            sim_specs[sym] = InstrumentSimSpec.from_symbol_spec(
                spec,
                trades_7_days=trades_7,
                price_basis=price_basis,
                session_schedule=resolve_broker_session_schedule(
                    sym, self._profile.broker_name
                ),
                broker_name=self._profile.broker_name,
            )
        self._simulator = RealisticExecutionSimulator(
            SimulationConfig(
                seed=config.simulation.seed,
                base_latency_ms=config.simulation.base_latency_ms,
                reject_rate=config.simulation.reject_rate,
            ),
            specs=sim_specs,
            spread_stress_mult=config.simulation.spread_stress_mult,
            enforce_market_hours=config.simulation.enforce_market_hours,
            metrics=self._metrics,
        )
        self._broker = LocalSimulatedBrokerAdapter(
            self._simulator,
            initial_equity_usd=config.initial_equity_usd,
            metrics=self._metrics,
            defer_fills=True,
        )
        for book in config.books:
            spec = self._require_symbol_spec(book.symbol)
            self._broker.set_symbol_economics(
                book.symbol,
                contract_size=spec.instrument.contract_size,
                quote_currency=spec.instrument.quote_currency,
            )
        self._oms_store = JsonOmsStateStore(self._state_dir / "oms_state.json")
        self._verifier = RiskDecisionVerifier(
            self._signing_key,
            max_decision_age_seconds=config.risk.max_decision_age_seconds,
            authority_id=config.risk.authority_id,
        )
        self._order_audit_log: OrderAuditLog | None = None
        self._demo_adapter: Mt5DemoBrokerAdapter | None = None
        self._demo_coordinator: DemoExecutionCoordinator | None = None
        self._demo_alerts = DemoAlertSink(
            self._state_dir / config.demo_execution.alerts_filename,
            dispatcher=self._alerts,
        )
        self._demo_managed_positions: dict[str, ManagedPosition] = {}
        self._demo_unmodeled_positions: dict[str, str] = {}
        self._demo_account_login: int | None = None

        if self._broker_mode == "demo":
            self._order_audit_log = OrderAuditLog(
                self._state_dir / config.demo_execution.audit_log_filename
            )
            bridge_client: Mt5WriteBridgeClient = (
                demo_bridge
                if demo_bridge is not None
                else Mt5DemoWriteBridgeClient(
                    host=config.demo_execution.bridge_host,
                    port=config.demo_execution.bridge_port,
                )
            )
            self._demo_adapter = Mt5DemoBrokerAdapter(
                self._interlock,
                bridge=bridge_client,
                config=Mt5DemoAdapterConfig(
                    allowed_logins=frozenset(config.demo_execution.allowed_logins),
                    magic_number=config.demo_execution.magic_number,
                    deviation_points=config.demo_execution.deviation_points,
                ),
                audit_log=self._order_audit_log,
            )
            # Pre-flight: confirm DEMO trade_mode and allow-listed login
            acct_info = bridge_client.account_info()
            if not isinstance(acct_info, Mapping):
                msg = "Demo broker pre-flight failed: account_info unavailable."
                raise Mt5WriteBridgeGuardError(msg)
            raw_trade_mode = acct_info.get("trade_mode")
            if raw_trade_mode != ACCOUNT_TRADE_MODE_DEMO:
                msg = (
                    "Demo broker pre-flight refused non-DEMO account: "
                    f"trade_mode={raw_trade_mode!r} (expected DEMO=0)."
                )
                raise Mt5WriteBridgeGuardError(msg)
            raw_login = acct_info.get("login")
            if (
                not isinstance(raw_login, int)
                or isinstance(raw_login, bool)
                or raw_login not in config.demo_execution.allowed_logins
            ):
                msg = (
                    "Demo broker pre-flight refused non-allow-listed login: "
                    f"login={raw_login!r} not in "
                    f"{config.demo_execution.allowed_logins}."
                )
                raise Mt5WriteBridgeGuardError(msg)
            self._demo_account_login = raw_login
            preflight_equity = self._demo_adapter.fetch_account_equity()
            self._oms = DefaultOrderManagementSystem(
                self._demo_adapter,
                self._verifier,
                store=self._oms_store,
                metrics=self._metrics,
                audit_log=self._order_audit_log,
            )
            self._snapshot_provider = (
                broker_snapshot_provider
                if broker_snapshot_provider is not None
                else AdapterBrokerSnapshotProvider(
                    self._demo_adapter,
                    open_orders_fn=lambda: tuple(
                        self._demo_adapter.fetch_open_orders()  # type: ignore[union-attr]
                    ),
                    equity_fn=lambda: self._demo_adapter.fetch_account_equity(),  # type: ignore[union-attr]
                )
            )
            self._reconciler = DefaultReconciler(
                thresholds=ReconciliationThresholds(),
                alert_dispatcher=self._alerts,
                kill_switch=self._kill_switch,
                metrics=self._metrics,
            )
            self._demo_coordinator = DemoExecutionCoordinator(
                oms=self._oms,
                adapter=self._demo_adapter,
                reconciler=self._reconciler,
                kill_switch=self._kill_switch,
                protection_verifier=ProtectionVerifierAdapter(),
                emergency_controller=EmergencyProtectionController(
                    config=EmergencyConfig(
                        max_replace_attempts=config.demo_execution.max_replace_attempts,
                        replace_timeout_seconds=(
                            config.demo_execution.verification_timeout_seconds
                        ),
                    )
                ),
                exclude_foreign_positions=(
                    config.demo_execution.foreign_positions == "exclude_from_limits"
                ),
                apex_strategy_ids=frozenset(self._books_by_strategy),
                foreign_unprotected_warn=(
                    config.demo_execution.foreign_unprotected_action == "warn"
                ),
            )
            self._broker._equity_usd = preflight_equity
        else:
            self._oms = DefaultOrderManagementSystem(
                self._broker,
                self._verifier,
                store=self._oms_store,
                metrics=self._metrics,
            )
            # Rehydrate simulated broker positions/orders from persisted OMS on restart
            self._rehydrate_broker_from_oms()
            self._snapshot_provider = (
                broker_snapshot_provider
                if broker_snapshot_provider is not None
                else AdapterBrokerSnapshotProvider(
                    self._broker,
                    open_orders_fn=lambda: tuple(self._broker.fetch_open_orders()),
                    equity_fn=lambda: self._broker.equity_usd,
                )
            )
            self._reconciler = DefaultReconciler(
                thresholds=ReconciliationThresholds(),
                alert_dispatcher=self._alerts,
                kill_switch=self._kill_switch,
                metrics=self._metrics,
            )

        # 10. Ledgers and equity tracking (recovered on restart if persisted)
        self._portfolio_ledger = HashChainedLedgerStore(
            self._ledgers_dir / "PORTFOLIO.jsonl"
        )
        if not self._portfolio_ledger.path.exists():
            self._portfolio_ledger.write_header(
                {
                    "book_id": "PORTFOLIO",
                    "environment": config.environment.value,
                    "broker_profile": self._profile.profile_id,
                    "initial_equity_usd": config.initial_equity_usd,
                }
            )
        self._book_ledgers: dict[str, HashChainedLedgerStore] = {}
        for book in config.books:
            ledger = HashChainedLedgerStore(self._ledgers_dir / f"{book.book_id}.jsonl")
            if not ledger.path.exists():
                ledger.write_header(
                    {
                        "book_id": book.book_id,
                        "strategy_id": book.strategy_id,
                        "symbol": book.symbol,
                        "timeframe": book.timeframe.value,
                        "broker_profile": book.broker_profile,
                    }
                )
            self._book_ledgers[book.book_id] = ledger
        self._check_persisted_risk_state()
        self._restored_live_state = self._risk_state_store.path.exists()
        self._live_snapshot_equity_applied = False
        self._equity_usd = self._recover_equity_usd(config.initial_equity_usd)
        self._peak_equity_usd = self._recover_peak_equity_usd(self._equity_usd)
        self._broker._equity_usd = self._equity_usd
        self._last_mark_prices: dict[str, float] = {}
        self._last_step_ts: datetime | None = None
        self._last_fx_rates: dict[str, float] = {"USD": 1.0}
        self._calendar_provider: EconomicCalendarProvider = build_calendar_provider(
            config.calendar
        )
        self._trade_manager: PipelineTradeManager | None = None
        if config.trade_management_enabled:
            modification_authority: IndependentRiskAuthority
            if self._in_process_authority is not None:
                modification_authority = self._in_process_authority
            else:
                # risk.mode == "ipc": the remote authority has no modification
                # RPC yet, so use a local authority with the pipeline key.
                modification_authority = IndependentRiskAuthority(
                    limits=config.risk.limits,
                    broker_profile=self._profile,
                    kill_switch=self._kill_switch,
                    signing_key=self._signing_key,
                )
            self._trade_manager = PipelineTradeManager(
                state_dir=self._state_dir,
                signing_key=self._signing_key,
                calendar=self._calendar_provider,
                modification_authority=modification_authority,
            )

    @property
    def kill_switch(self) -> KillSwitch:
        """Return the pipeline's independent kill switch."""
        return self._kill_switch

    @property
    def oms(self) -> DefaultOrderManagementSystem:
        """Return the pipeline's Order Management System."""
        return self._oms

    @property
    def broker(self) -> LocalSimulatedBrokerAdapter:
        """Return the pipeline's simulated broker adapter."""
        return self._broker

    @property
    def equity_usd(self) -> float:
        """Current tracked portfolio equity in USD."""
        return self._equity_usd

    @property
    def metrics(self) -> MetricsRegistry:
        """In-process metrics registry."""
        return self._metrics

    @property
    def demo_coordinator(self) -> DemoExecutionCoordinator | None:
        """Return the DemoExecutionCoordinator when broker_mode == 'demo'."""
        return self._demo_coordinator

    @property
    def order_audit_log(self) -> OrderAuditLog | None:
        """Return the persistent hash-chained OrderAuditLog in demo mode."""
        return self._order_audit_log

    @property
    def calendar_provider(self) -> EconomicCalendarProvider:
        """Return the configured economic-calendar provider."""
        return self._calendar_provider

    def _require_symbol_spec(self, symbol: str) -> SymbolSpec:
        sym = symbol.upper()
        spec = self._profile.symbols.get(sym)
        if spec is None:
            msg = (
                f"Symbol {sym!r} not found in broker profile "
                f"{self._profile.profile_id!r}"
            )
            raise ExecutionInterlockError(msg)
        return spec

    def _check_persisted_risk_state(self) -> None:
        """Fail closed at startup when the persisted risk state is corrupt.

        A missing file is a fresh start. An existing file that fails integrity
        verification engages the global kill switch so the runtime reports a
        halt instead of silently treating the account as freshly funded.
        """
        self._risk_state_corrupt_reason: str | None = None
        if not self._risk_state_store.path.exists():
            return
        try:
            self._risk_state_store.load_snapshot()
        except (RiskStateCorruptionError, ValueError, OSError) as exc:
            self._risk_state_corrupt_reason = str(exc)
            self._kill_switch.halt_all(
                f"RISK_STATE_CORRUPT_HALT: {exc}", actor="apex.runtime.pipeline"
            )
            self._portfolio_ledger.append_record(
                "risk_state_corrupt_halt",
                {
                    "timestamp_utc": datetime.now(UTC).isoformat(),
                    "path": str(self._risk_state_store.path),
                    "reason": str(exc),
                    "status": "RISK_STATE_CORRUPT_HALT",
                },
            )

    def _recover_equity_usd(self, default_equity: float) -> float:
        if self._risk_state_corrupt_reason is not None:
            return default_equity
        if self._risk_state_store.path.exists():
            return self._risk_state_store.load().equity_usd
        return default_equity

    def _recover_peak_equity_usd(self, fallback_equity: float) -> float:
        if self._risk_state_corrupt_reason is not None:
            return fallback_equity
        if self._risk_state_store.path.exists():
            st = self._risk_state_store.load()
            return max(
                st.equity_usd,
                st.rolling_5d_peak_equity_usd,
                st.rolling_20d_peak_equity_usd,
            )
        return fallback_equity

    def _rehydrate_broker_from_oms(self) -> None:
        for pos in self._oms.list_positions():
            # SimulatedBroker keys open positions by symbol, matching fills.
            self._broker._positions[pos.symbol] = pos
        for order in self._oms.list_open_orders():
            self._broker.rehydrate_pending_order(order)

    def step(
        self,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        *,
        as_of: datetime | None = None,
        fx_rates: Mapping[str, float] | None = None,
        skip_staleness_check: bool = False,
        bars_by_book: Mapping[str, Sequence[Bar]] | None = None,
        market_snapshot: Mapping[str, Any] | None = None,
        dq_tail_bars: int | None = None,
    ) -> CycleReport:
        """Execute one deterministic end-to-end pipeline cycle.

        ``dq_tail_bars`` limits the data-quality gap scan to the most recent
        bars of each series, so fetching a longer window for strategy state
        does not change which gaps the DQ gate sees.
        """
        with correlation_context() as corr_id:
            return self._step_with_corr(
                bars_by_symbol,
                as_of=as_of,
                fx_rates=fx_rates,
                skip_staleness_check=skip_staleness_check,
                corr_id=corr_id,
                bars_by_book=bars_by_book,
                market_snapshot=market_snapshot,
                dq_tail_bars=dq_tail_bars,
            )

    def _step_with_corr(
        self,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        *,
        as_of: datetime | None,
        fx_rates: Mapping[str, float] | None,
        skip_staleness_check: bool,
        corr_id: str,
        bars_by_book: Mapping[str, Sequence[Bar]] | None = None,
        market_snapshot: Mapping[str, Any] | None = None,
        dq_tail_bars: int | None = None,
    ) -> CycleReport:
        latest_ts = as_of
        total_bars = 0
        counted: set[int] = set()
        series_all = list(bars_by_symbol.values())
        if bars_by_book is not None:
            series_all.extend(bars_by_book.values())
        for bars in series_all:
            if id(bars) in counted:
                continue
            counted.add(id(bars))
            total_bars += len(bars)
            if bars:
                bar_ts = bars[-1].timestamp.astimezone(UTC)
                if latest_ts is None or bar_ts > latest_ts:
                    latest_ts = bar_ts
        now = (latest_ts if latest_ts is not None else datetime.now(UTC)).astimezone(
            UTC
        )
        self._last_step_ts = now
        resolved_fx = build_fx_rates_from_bars(
            bars_by_symbol,
            as_of=now,
            books=self._config.books,
            provided=fx_rates,
        )
        self._last_fx_rates = dict(resolved_fx)
        self._broker.set_fx_rates(resolved_fx)
        self._refresh_sim_quote_fx(resolved_fx)

        # 1. Fail-closed Data Quality Gate per symbol
        dq_passed: dict[str, bool] = {}
        dq_reasons: dict[str, tuple[str, ...]] = {}
        mark_prices: dict[str, float] = dict(self._last_mark_prices)
        ledger_events = 0

        live_marked: set[str] = set()
        dq_book_passed: dict[str, bool] = {}
        dq_book_reasons: dict[str, tuple[str, ...]] = {}
        for book in self._config.books:
            sym = book.symbol.upper()
            per_book = bars_by_book is not None and book.book_id in bars_by_book
            if sym in dq_passed and not per_book:
                dq_book_passed[book.book_id] = dq_passed[sym]
                dq_book_reasons[book.book_id] = dq_reasons[sym]
                continue
            bars = (
                bars_by_book[book.book_id]
                if per_book and bars_by_book is not None
                else bars_by_symbol.get(sym, ())
            )
            dq_now = (
                bars[-1].timestamp.astimezone(UTC)
                if (skip_staleness_check and bars)
                else now
            )
            dq_bars = (
                bars[-dq_tail_bars:]
                if dq_tail_bars is not None and dq_tail_bars > 0
                else bars
            )
            report = self._dq_gate.evaluate(
                dq_bars, symbol=sym, timeframe=book.timeframe, now=dq_now
            )
            book_reasons = tuple(report.reasons)
            if per_book:
                if any(
                    b.timeframe != book.timeframe or b.symbol.upper() != sym
                    for b in bars
                ):
                    book_reasons += ("DQ_TIMEFRAME_OR_SYMBOL_MISMATCH",)
                if market_snapshot is not None:
                    errors = _snapshot_entry_errors(
                        self._config, market_snapshot, sym, now
                    )
                    book_reasons += errors
            book_healthy = report.is_healthy and not book_reasons
            dq_book_passed[book.book_id] = book_healthy
            dq_book_reasons[book.book_id] = book_reasons
            # Symbol-level status is healthy when at least one of its books is.
            previous = dq_passed.get(sym, False)
            dq_passed[sym] = previous or book_healthy
            if dq_passed[sym]:
                dq_reasons[sym] = ()
            else:
                dq_reasons[sym] = tuple(
                    dict.fromkeys((*dq_reasons.get(sym, ()), *book_reasons))
                )
            if book_healthy and bars:
                primary = bars_by_symbol.get(sym, ())
                if not per_book:
                    mark_prices[sym] = bars[-1].close
                    self._broker.set_market_bars(sym, [bars[-1]])
                else:
                    if sym not in live_marked:
                        mark_prices[sym] = bars[-1].close
                        self._broker.set_market_bars(sym, [bars[-1]])
                        live_marked.add(sym)
                    if primary and primary[-1] == bars[-1]:
                        mark_prices[sym] = bars[-1].close
                        self._broker.set_market_bars(sym, [bars[-1]])
                    tick = _snapshot_tick(market_snapshot, sym)
                    if tick is not None:
                        mark_prices[sym] = float(tick["bid"])
            elif not book_healthy:
                self._metrics.inc("runtime.dq_blocks")
                self._portfolio_ledger.append_record(
                    "dq_block",
                    {
                        "symbol": sym,
                        "timestamp_utc": now.isoformat(),
                        "reasons": list(book_reasons),
                        "correlation_id": corr_id,
                    },
                )
                ledger_events += 1
                if self._alerts is not None:
                    self._alerts.emit(
                        AlertEvent(
                            code="DQ_GATE_BLOCKED",
                            severity=AlertSeverity.WARNING,
                            message=(
                                f"DQ gate blocked {sym}: {'; '.join(book_reasons)}"
                            ),
                            source="apex.runtime.pipeline",
                            timestamp=now,
                            correlation_id=corr_id,
                        )
                    )

        self._last_mark_prices = dict(mark_prices)

        fills_recorded: list[Fill] = []

        # 1b. Fill pending simulated orders from prior bar at current bar open
        if self._broker_mode != "demo":
            fills_recorded.extend(
                self._fill_pending_simulated_orders(
                    bars_by_symbol, resolved_fx, bars_by_book=bars_by_book
                )
            )

        # 2. Mark-to-market open positions & check intrabar stop/target exits
        # In demo mode, broker-side stops/targets own exits; position state
        # comes exclusively from the demo broker adapter.
        if self._broker_mode != "demo":
            self._update_open_positions(bars_by_symbol, resolved_fx)

        halted = self._kill_switch.status().global_halted
        if self._flatten_requested():
            flattened = self.flatten_open_positions(reason="kill_switch_flatten")
            if flattened:
                self._portfolio_ledger.append_record(
                    "kill_switch_flatten",
                    {
                        "timestamp_utc": now.isoformat(),
                        "positions_flattened": flattened,
                        "correlation_id": corr_id,
                    },
                )
                ledger_events += 1
            halted = True

        # 2b. Optional trade management (default OFF): protect and manage opens
        if self._trade_manager is not None:
            tm_events, tm_halted = self._run_trade_management(
                bars_by_symbol=bars_by_symbol,
                fx_rates=resolved_fx,
                now=now,
                corr_id=corr_id,
                halted=halted,
            )
            ledger_events += tm_events
            if tm_halted:
                halted = True

        # 3. Regime classification & strategy signals (DQ-clean symbols only)
        signals: list[Signal] = []
        regimes_by_symbol: dict[str, RegimeState] = {}
        for book in self._config.books:
            sym = book.symbol.upper()
            if not dq_book_passed.get(book.book_id, False):
                continue
            per_book = bars_by_book is not None and book.book_id in bars_by_book
            bars = (
                bars_by_book[book.book_id]
                if per_book and bars_by_book is not None
                else bars_by_symbol.get(sym, ())
            )
            if not bars:
                continue
            if sym not in regimes_by_symbol:
                regimes_by_symbol[sym] = self._regime_classifier.classify(bars)
            regime = regimes_by_symbol[sym]
            if per_book and bars is not bars_by_symbol.get(sym):
                regime = self._regime_classifier.classify(bars)
            strategy = self._registry.get(book.strategy_id)
            ctx = StrategyContext(
                symbol=sym,
                timeframe=book.timeframe,
                bars=bars,
                regime_label=regime.label.value,
            )
            if self._rebuild_strategy_state:
                sig = replay_strategy_state(
                    strategy,
                    symbol=sym,
                    timeframe=book.timeframe,
                    bars=bars,
                    regime_label=regime.label.value,
                )
            else:
                sig = strategy.generate_signal(ctx)
            if sig is not None:
                signals.append(_stamp_signal_id(sig))

        # 4. Selection (equal-weight baseline + zero-authority challenger loggers)
        strategy_ids = [b.strategy_id for b in self._config.books]
        primary_regime = next(iter(regimes_by_symbol.values()), None)
        weights = self._selector.compute_weights(strategy_ids, regime=primary_regime)
        if self._config.challengers_enabled:
            bma_w = self._challenger_bma.compute_weights(
                strategy_ids, regime=primary_regime
            )
            bandit_w = self._challenger_bandit.compute_weights(
                strategy_ids, regime=primary_regime
            )
            self._challenger_logger.record(bma_w)
            self._challenger_logger.record(bandit_w)

        sizing_cfg = self._config.portfolio_sizing
        opted_in = (
            sizing_cfg.mode != AllocationMode.EQUAL_WEIGHT.value
            or len(sizing_cfg.suspended_books) > 0
        )
        allocation_mode = sizing_cfg.mode
        allocation_weights_by_book: dict[str, float] = {
            book.book_id: float(weights.weights.get(book.strategy_id, 0.0))
            for book in self._config.books
        }
        effective_risk_by_book: dict[str, float] = {
            book.book_id: float(book.slot_risk_pct) for book in self._config.books
        }
        shadow_suspended = tuple(sizing_cfg.suspended_books)
        allocation_weights_for_ctor: dict[str, float] | None = None
        base_risk_for_ctor: float | None = None
        if opted_in:
            returns_by_book = {
                book.book_id: causal_daily_returns(
                    bars_by_symbol.get(book.symbol.upper(), ()),
                    current_bar_timestamp=now,
                )
                for book in self._config.books
            }
            suspended_ids = set(sizing_cfg.suspended_books)
            resolved_suspended = tuple(
                book.book_id
                for book in self._config.books
                if book.book_id in suspended_ids or book.strategy_id in suspended_ids
            )
            params = PortfolioSizingParams(
                mode=AllocationMode(sizing_cfg.mode),
                base_risk_frac=sizing_cfg.base_risk_pct,
                min_weight=sizing_cfg.min_weight,
                max_weight=sizing_cfg.max_weight,
                suspended_books=resolved_suspended,
                lookback_mode=LookbackMode(sizing_cfg.lookback_mode),
                vol_window=sizing_cfg.vol_window,
                cov_window=sizing_cfg.cov_window,
                cov_ridge=sizing_cfg.cov_ridge,
                erc_l2_tolerance=sizing_cfg.erc_l2_tolerance,
                erc_max_iterations=sizing_cfg.erc_max_iterations,
                min_observations=sizing_cfg.min_observations,
            )
            budget = allocate_portfolio(
                book_ids=[book.book_id for book in self._config.books],
                returns_by_book=returns_by_book,
                params=params,
            )
            allocation_mode = budget.mode.value
            allocation_weights_by_book = dict(budget.weights)
            shadow_suspended = budget.suspended_books
            if sizing_cfg.mode == AllocationMode.EQUAL_WEIGHT.value:
                n_active = max(len(budget.active_books), 1)
                effective_risk_by_book = {}
                for book in self._config.books:
                    weight = float(budget.weights.get(book.book_id, 0.0))
                    effective_risk_by_book[book.book_id] = min(
                        0.01, float(book.slot_risk_pct) * weight * float(n_active)
                    )
            else:
                effective_risk_by_book = dict(budget.effective_risk_frac)
            allocation_weights_for_ctor = {}
            for book in self._config.books:
                weight = float(budget.weights.get(book.book_id, 0.0))
                allocation_weights_for_ctor[book.book_id] = weight
                allocation_weights_for_ctor[book.strategy_id] = weight
            # Equal-weight opt-in with suspensions keeps each book's configured
            # slot risk; inverse-vol / ERC use the configured base risk.
            if sizing_cfg.mode != AllocationMode.EQUAL_WEIGHT.value:
                base_risk_for_ctor = sizing_cfg.base_risk_pct
            weights = replace(
                weights,
                selector_id=f"portfolio_sizing:{allocation_mode}",
                weights=MappingProxyType(
                    {
                        book.strategy_id: float(budget.weights.get(book.book_id, 0.0))
                        for book in self._config.books
                    }
                ),
            )
            _LOGGER.info(
                "Portfolio risk-budget allocation",
                extra={
                    "extra_fields": {
                        "allocation_mode": allocation_mode,
                        "weights": allocation_weights_by_book,
                        "effective_risk_pct": effective_risk_by_book,
                        "shadow_suspended_books": list(shadow_suspended),
                        "fallback_equal_weight": budget.used_fallback_equal_weight,
                        "observations_used": budget.observations_used,
                    }
                },
            )
        else:
            _LOGGER.info(
                "Portfolio risk-budget allocation",
                extra={
                    "extra_fields": {
                        "allocation_mode": allocation_mode,
                        "weights": allocation_weights_by_book,
                        "effective_risk_pct": effective_risk_by_book,
                        "shadow_suspended_books": list(shadow_suspended),
                    }
                },
            )

        # 5. Portfolio construction (uses PortfolioState.mark_prices)
        active_positions: tuple[Position, ...] = tuple(self._oms.list_positions())
        if self._demo_adapter is not None:
            try:
                live_equity = self._demo_adapter.fetch_account_equity()
                if math.isfinite(live_equity) and live_equity > 0.0:
                    self._equity_usd = live_equity
                active_positions = tuple(self._demo_adapter.fetch_open_positions())
            except BrokerError as exc:
                self._demo_alerts.emit(
                    category="broker_connectivity",
                    severity=AlertSeverity.CRITICAL,
                    title="Demo broker snapshot failed",
                    message=str(exc),
                    timestamp=now,
                )
                self._kill_switch.halt_all(f"Demo broker snapshot failed: {exc}")
                halted = True
        if (
            self._demo_adapter is None
            and market_snapshot is not None
            and not self._live_snapshot_equity_applied
        ):
            snapshot_equity = _snapshot_equity_usd(market_snapshot)
            if snapshot_equity is not None:
                if not self._oms.list_positions() and not self._restored_live_state:
                    self._equity_usd = snapshot_equity
                    self._peak_equity_usd = snapshot_equity
                    self._broker._equity_usd = snapshot_equity
                self._live_snapshot_equity_applied = True
        self._peak_equity_usd = max(self._peak_equity_usd, self._equity_usd)
        limit_positions = active_positions
        if self._foreign_positions_excluded():
            limit_positions = tuple(
                p for p in active_positions if not self._is_foreign_position(p)
            )
            foreign_now = [p for p in active_positions if self._is_foreign_position(p)]
            if foreign_now:
                _LOGGER.info(
                    "Foreign broker positions excluded from APEX position/risk limits",
                    extra={
                        "foreign_positions": [
                            {
                                "position_id": p.position_id,
                                "symbol": p.symbol,
                                "side": p.side.value,
                                "lots": p.lots,
                                "stop_price": p.stop_price,
                            }
                            for p in foreign_now
                        ],
                        "apex_positions_counted": len(limit_positions),
                    },
                )
        portfolio_state = PortfolioState(
            timestamp=now,
            equity_usd=self._equity_usd,
            peak_equity_usd=self._peak_equity_usd,
            open_positions=limit_positions,
            mark_prices=MappingProxyType(mark_prices),
        )
        slot_risk_multipliers = self._vol_contraction_multipliers(regimes_by_symbol)
        if slot_risk_multipliers:
            for book in self._config.books:
                multiplier = float(slot_risk_multipliers.get(book.book_id, 1.0))
                effective_risk_by_book[book.book_id] = (
                    float(effective_risk_by_book.get(book.book_id, 0.0)) * multiplier
                )
        allocation = self._portfolio.build_intents(
            signals,
            weights,
            portfolio_state,
            fx_rates=resolved_fx,
            allocation_weights=allocation_weights_for_ctor,
            base_risk_pct=base_risk_for_ctor,
            slot_risk_multipliers=slot_risk_multipliers or None,
        )
        ledger_events += self._persist_skipped_signals(
            self._portfolio.last_skipped, now=now, corr_id=corr_id
        )

        # Live bars carry their opening timestamp. Assess entry risk at the
        # actual wall-clock time instead, so a fresh snapshot is not rejected
        # and a blackout between bar opens is not missed.
        calendar_now = now
        if calendar_source_configured(self._config.calendar) and (
            not skip_staleness_check or self._config.risk.enforce_wall_clock
        ):
            calendar_now = max(now, datetime.now(UTC))
        calendar_halt, blocked_symbols, cal_events = self._calendar_pre_entry_gate(
            now=calendar_now, corr_id=corr_id
        )
        calendar_status = self._calendar_status(calendar_now)
        ledger_events += cal_events
        if calendar_halt:
            halted = True

        gated_intents = self._filter_calendar_blocked_entries(
            allocation.intents,
            blocked_symbols=blocked_symbols,
            open_positions=portfolio_state.open_positions,
            halt_new_entries=calendar_halt,
        )
        gated_intents, hygiene_events = self._filter_pretrade_hygiene_entries(
            gated_intents,
            bars_by_symbol=bars_by_symbol,
            open_positions=portfolio_state.open_positions,
            now=now,
            corr_id=corr_id,
        )
        ledger_events += hygiene_events

        feed_unavailable = False
        if self._demo_coordinator is not None and self._demo_adapter is not None:
            snapshot_connected = (
                market_snapshot is not None
                and market_snapshot.get("terminal_connected") is True
            )
            snapshot_equity = (
                _snapshot_equity_usd(market_snapshot)
                if market_snapshot is not None
                else None
            )
            try:
                broker_equity_now = self._demo_adapter.fetch_account_equity()
            except BrokerError:
                broker_equity_now = 0.0
            snapshot_bad = market_snapshot is not None and (
                not snapshot_connected or snapshot_equity is None
            )
            if (
                snapshot_bad
                or not math.isfinite(broker_equity_now)
                or broker_equity_now <= 0.0
            ):
                feed_unavailable = True
                halted = True
                gated_intents = tuple(
                    intent for intent in gated_intents if intent.reduce_only
                )
                self._demo_alerts.emit(
                    category="feed_unavailable",
                    severity=AlertSeverity.WARNING,
                    title="Demo terminal disconnected or equity unavailable",
                    message=(
                        "Skipping reconciliation and new entries because the "
                        "terminal is disconnected or broker equity is not positive"
                    ),
                    timestamp=now,
                    details={
                        "terminal_connected": snapshot_connected,
                        "broker_equity_usd": broker_equity_now,
                    },
                )

        # 6. Independent Risk Authority + OMS + SimulatedBroker execution
        decisions: list[RiskDecision] = []
        orders_submitted: list[Order] = []
        if self._foreign_positions_excluded() and self._demo_adapter is not None:
            # Reconciliation runs after entries, so check foreign protection
            # here too: an unprotected manual position must block entries in
            # the same cycle, even if an operator cleared the halt meanwhile.
            try:
                unprotected_foreign = [
                    p
                    for p in self._demo_adapter.fetch_open_positions()
                    if self._is_foreign_position(p)
                    and not (math.isfinite(p.stop_price) and p.stop_price > 0.0)
                ]
            except BrokerError:
                unprotected_foreign = []
            if unprotected_foreign and self._foreign_unprotected_warn_only():
                # Warn-only: reconciliation later in this cycle records the
                # WARNING FOREIGN_POSITION_UNPROTECTED finding and alert.
                _LOGGER.warning(
                    "Foreign broker positions without SL (warn-only, entries "
                    "not blocked)",
                    extra={
                        "position_ids": [p.position_id for p in unprotected_foreign]
                    },
                )
            elif unprotected_foreign:
                ids = ", ".join(p.position_id for p in unprotected_foreign)
                self._kill_switch.halt_all(
                    "Reconciliation CRITICAL mismatch (foreign unprotected: "
                    f"UNPROTECTED_POSITION {ids})"
                )
                halted = True
        halted = halted or self._kill_switch.status().global_halted

        for intent in gated_intents:
            try:
                if self._in_process_authority is not None:
                    decision = self._in_process_authority.evaluate_with_context(
                        intent, portfolio_state, fx_to_usd=resolved_fx
                    )
                else:
                    decision = self._risk_authority.evaluate(intent, portfolio_state)
            except RiskVetoError as exc:
                ledger_events += self._handle_risk_authority_failure(
                    exc, now=now, corr_id=corr_id
                )
                halted = True
                break
            decisions.append(decision)
            if decision.verdict is RiskVerdict.HALTED:
                halted = True

            book_cfg = self._books_by_strategy.get(intent.strategy_id)
            if book_cfg is not None:
                self._book_ledgers[book_cfg.book_id].append_record(
                    "decision",
                    {
                        "book_id": book_cfg.book_id,
                        "strategy_id": intent.strategy_id,
                        "symbol": intent.symbol,
                        "side": intent.side.value,
                        "requested_lots": intent.lots,
                        "verdict": decision.verdict.value,
                        "approved_lots": decision.approved_lots,
                        "reasons": list(decision.reasons),
                        "rolling_risk_multiplier": (
                            self._rolling_risk_multiplier_for_decision(decision)
                        ),
                        "timestamp_utc": now.isoformat(),
                        "correlation_id": corr_id,
                        "signal_id": intent.signal_id,
                        "intent_id": intent.intent_id,
                        "portfolio_weight": intent.portfolio_weight,
                    },
                )
                ledger_events += 1

            if decision.is_approved:
                positions_before = (
                    tuple(self._demo_adapter.fetch_open_positions())
                    if self._demo_adapter is not None
                    else self._oms.list_positions()
                )
                try:
                    if self._demo_coordinator is not None:
                        if intent.reduce_only and intent.reduce_position_id:
                            order = self._demo_coordinator.close_position(
                                intent.reduce_position_id,
                                intent=intent,
                                decision=decision,
                                lots=decision.approved_lots,
                            )
                        else:
                            order = self._demo_coordinator.submit_entry(
                                intent, decision
                            )
                    else:
                        order = self._oms.submit_intent(intent, decision)
                except BrokerError as exc:
                    ledger_events += self._handle_broker_order_error(
                        intent, exc, now=now, corr_id=corr_id
                    )
                    continue
                except RiskVetoError as exc:
                    ledger_events += self._handle_risk_authority_failure(
                        exc, now=now, corr_id=corr_id
                    )
                    halted = True
                    break
                orders_submitted.append(order)
                active_adapter = (
                    self._demo_adapter
                    if self._demo_adapter is not None
                    else self._broker
                )
                order_fills = active_adapter.fetch_fills(order.order_id)
                for fill in order_fills:
                    if self._demo_adapter is None or not intent.reduce_only:
                        self._oms.record_fill(order.order_id, fill)
                    elif intent.reduce_only:
                        self._sync_oms_after_demo_close(intent, fill)
                    self._book_fill_driven_accounting(
                        fill, positions_before, resolved_fx
                    )
                    positions_before = self._oms.list_positions()
                    fills_recorded.append(fill)

        # 6b. Register newly filled positions with trade management when enabled
        if self._trade_manager is not None:
            tm_events, tm_halted = self._run_trade_management(
                bars_by_symbol=bars_by_symbol,
                fx_rates=resolved_fx,
                now=now,
                corr_id=corr_id,
                halted=halted,
            )
            ledger_events += tm_events
            if tm_halted:
                halted = True

        # 7. Reconciliation (+ protection verification & emergency loop in demo mode)
        demo_protection_statuses: dict[str, str] = {}
        demo_emergency_records: list[dict[str, Any]] = []
        foreign_unprotected_warnings: list[dict[str, Any]] = []
        if feed_unavailable:
            recon_outcome = self._reconciler.evaluate_report(
                ReconciliationReport(
                    checked_at=now,
                    discrepancies=(),
                    is_clean=False,
                )
            )
        elif self._demo_coordinator is not None and self._demo_adapter is not None:
            broker_positions_now = tuple(self._demo_adapter.fetch_open_positions())
            self._sync_demo_managed_positions(broker_positions_now, now)
            specs_map = self._demo_broker_specs_map()
            default_spec = next(iter(specs_map.values()))
            open_syms = {p.symbol.upper() for p in broker_positions_now}
            feed_stale = any(not dq_passed.get(sym, True) for sym in open_syms)
            if bars_by_book is not None:
                for position in broker_positions_now:
                    owner = self._books_by_strategy.get(position.strategy_id or "")
                    if owner is not None and not dq_book_passed.get(
                        owner.book_id, True
                    ):
                        feed_stale = True
            demo_verif = self._demo_coordinator.reconcile_and_verify_protection(
                managed_positions=self._demo_managed_positions,
                specs_by_symbol=specs_map,
                default_spec=default_spec,
                local_equity_usd=self._equity_usd,
                emergency_auth_factory=self._make_demo_emergency_auth_factory(now),
                broker_connected=True,
                feed_stale=feed_stale,
                now=now,
            )
            self._demo_managed_positions = dict(demo_verif.updated_positions)
            recon_outcome = demo_verif.reconciliation
            if self._demo_unmodeled_positions:
                unmodeled = [
                    ReconciliationDiscrepancy(
                        code="POSITION_MODELING_FAILED",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=detail.split(" ", 1)[0],
                        description=(
                            f"Broker position {pid} could not be modeled: {detail}"
                        ),
                    )
                    for pid, detail in sorted(self._demo_unmodeled_positions.items())
                ]
                base_report = recon_outcome.report
                merged = ReconciliationReport(
                    checked_at=base_report.checked_at,
                    is_clean=False,
                    discrepancies=(*base_report.discrepancies, *unmodeled),
                    local_equity_usd=base_report.local_equity_usd,
                    broker_equity_usd=base_report.broker_equity_usd,
                )
                recon_outcome = self._reconciler.evaluate_report(merged)
                halted = True
            demo_protection_statuses = {
                pid: st.value for pid, st in demo_verif.protection_statuses.items()
            }
            demo_emergency_records = [
                {
                    "position_id": rec.position_id,
                    "symbol": rec.symbol,
                    "protection_status": rec.protection_status.value,
                    "action": rec.action.value,
                    "succeeded": rec.succeeded,
                    "detail": rec.detail,
                }
                for rec in demo_verif.emergency_actions
            ]
            if demo_verif.halted_new_entries:
                halted = True
            warn_foreign_ids: set[str] = set()
            if (
                self._foreign_positions_excluded()
                and self._foreign_unprotected_warn_only()
            ):
                warn_foreign_ids = {
                    p.position_id
                    for p in broker_positions_now
                    if self._is_foreign_position(p)
                }
            foreign_unprotected_warnings = []
            for pid, st in demo_verif.protection_statuses.items():
                if st is not ProtectionStatus.PROTECTED:
                    if pid in warn_foreign_ids:
                        foreign_unprotected_warnings.append(
                            {
                                "position_id": pid,
                                "status": st.value,
                                "code": "FOREIGN_POSITION_UNPROTECTED",
                                "severity": "WARNING",
                            }
                        )
                        self._demo_alerts.emit(
                            category="foreign_position_unprotected",
                            severity=AlertSeverity.WARNING,
                            title=f"FOREIGN_POSITION_UNPROTECTED {pid}",
                            message=(
                                f"Manual (foreign) position {pid} has "
                                f"protection status={st.value}; warn-only, "
                                "APEX keeps trading and does not modify it"
                            ),
                            timestamp=now,
                            details={
                                "position_id": pid,
                                "status": st.value,
                                "code": "FOREIGN_POSITION_UNPROTECTED",
                            },
                        )
                        continue
                    self._demo_alerts.emit(
                        category="unprotected_position",
                        severity=AlertSeverity.CRITICAL,
                        title=f"Unprotected position {pid}",
                        message=f"Protection status={st.value}",
                        timestamp=now,
                        details={"position_id": pid, "status": st.value},
                    )
            for rec in demo_verif.emergency_actions:
                if rec.action is EmergencyAction.FLATTEN_AND_HALT and rec.succeeded:
                    for key, pos in list(self._oms._positions.items()):
                        if (
                            pos.position_id == rec.position_id
                            or pos.symbol.upper() == rec.symbol.upper()
                        ):
                            del self._oms._positions[key]
                            self._oms._persist()
                            break
                self._demo_alerts.emit(
                    category="emergency_protection",
                    severity=AlertSeverity.CRITICAL,
                    title=f"Emergency {rec.action.value} on {rec.symbol}",
                    message=rec.detail,
                    timestamp=now,
                    details={
                        "position_id": rec.position_id,
                        "succeeded": rec.succeeded,
                    },
                )
        else:
            broker_snap = self._snapshot_provider.fetch_snapshot()
            recon_report = self._reconciler.reconcile(
                local_positions=self._oms.list_positions(),
                broker_positions=broker_snap.positions,
                local_orders=self._oms.list_open_orders(),
                broker_orders=broker_snap.open_orders,
                local_equity_usd=self._equity_usd,
                broker_equity_usd=broker_snap.equity_usd,
            )
            recon_outcome = self._reconciler.evaluate_report(recon_report)

        if recon_outcome.should_halt:
            halted = True
            self._portfolio_ledger.append_record(
                "reconciliation_halt",
                {
                    "timestamp_utc": now.isoformat(),
                    "reason": recon_outcome.halt_reason or "reconciliation_mismatch",
                    "discrepancies": len(recon_outcome.report.discrepancies),
                    "correlation_id": corr_id,
                },
            )
            ledger_events += 1
            if self._broker_mode == "demo":
                self._demo_alerts.emit(
                    category="reconciliation_desync",
                    severity=AlertSeverity.CRITICAL,
                    title="Reconciliation mismatch halt",
                    message=recon_outcome.halt_reason or "reconciliation_mismatch",
                    timestamp=now,
                    details={"discrepancies": len(recon_outcome.report.discrepancies)},
                )

        # 8. Portfolio cycle ledger event & heartbeat for ServiceSupervisor
        self._portfolio_ledger.append_record(
            "cycle",
            {
                "timestamp_utc": now.isoformat(),
                "equity_usd": round(self._equity_usd, 4),
                "open_positions": len(self._oms.list_positions()),
                "signals": len(signals),
                "intents": len(allocation.intents),
                "orders": len(orders_submitted),
                "fills": len(fills_recorded),
                "reconciliation_ok": recon_outcome.report.is_clean,
                "halted": halted,
                "allocation_mode": allocation_mode,
                "allocation_weights": allocation_weights_by_book,
                "effective_risk_pct_by_book": effective_risk_by_book,
                "shadow_suspended_books": list(shadow_suspended),
                "calendar_status": calendar_status,
                "correlation_id": corr_id,
            },
        )
        ledger_events += 1

        _atomic_write_json(
            self._state_dir / self._config.monitoring.heartbeat_filename,
            {
                "timestamp_utc": now.isoformat(),
                "equity_usd": round(self._equity_usd, 4),
                "halted": halted,
                "reconciliation_ok": recon_outcome.report.is_clean,
                "feeds": {
                    sym: {"ok": ok, "reasons": list(dq_reasons.get(sym, ()))}
                    for sym, ok in dq_passed.items()
                },
                "feeds_by_book": _book_feed_status(dq_book_passed, dq_book_reasons),
                "readonly_market_snapshot": dict(market_snapshot or {}),
            },
        )

        if self._broker_mode == "demo":
            stale_syms = [s for s, ok in dq_passed.items() if not ok]
            if stale_syms:
                self._demo_alerts.emit(
                    category="stale_feed",
                    severity=AlertSeverity.WARNING,
                    title="Stale or failed market data feed",
                    message=f"DQ blocked symbols: {', '.join(stale_syms)}",
                    timestamp=now,
                    details={"symbols": stale_syms},
                )
            if calendar_halt:
                self._demo_alerts.emit(
                    category="stale_calendar",
                    severity=AlertSeverity.WARNING,
                    title="Economic calendar halted new entries",
                    message=str(calendar_status),
                    timestamp=now,
                    details={"calendar_status": str(calendar_status)},
                )
            if halted:
                ks = self._kill_switch.status()
                self._demo_alerts.emit(
                    category="breaker_trip",
                    severity=AlertSeverity.CRITICAL,
                    title="Demo runner halted new entries",
                    message=ks.reason or "risk_or_protection_halt",
                    timestamp=now,
                    details={"global_halted": ks.global_halted},
                )
            reg_path = (
                Path(self._config.demo_execution.scalping_evidence_registry_path)
                if self._config.demo_execution.scalping_evidence_registry_path
                else None
            )
            scalp_gate = evaluate_scalping_horizon_gate(reg_path)
            live_pos_summary = [
                {
                    "position_id": p.position_id,
                    "symbol": p.symbol,
                    "side": p.side.value,
                    "lots": p.lots,
                    "entry_price": p.entry_price,
                    "stop_price": p.stop_price,
                    "strategy_id": p.strategy_id,
                    "foreign": self._is_foreign_position(p),
                }
                for p in (
                    self._demo_adapter.fetch_open_positions()
                    if self._demo_adapter is not None
                    else self._oms.list_positions()
                )
            ]
            _atomic_write_json(
                self._state_dir / self._config.demo_execution.status_filename,
                {
                    "timestamp_utc": now.isoformat(),
                    "broker_mode": self._broker_mode,
                    "environment": self._config.environment.value,
                    "account_login": self._demo_account_login,
                    "equity_usd": round(self._equity_usd, 4),
                    "peak_equity_usd": round(self._peak_equity_usd, 4),
                    "halted": halted,
                    "kill_switch": {
                        "global_halted": self._kill_switch.status().global_halted,
                        "reason": self._kill_switch.status().reason,
                    },
                    "reconciliation_ok": recon_outcome.report.is_clean,
                    "open_positions_count": len(live_pos_summary),
                    "open_positions": live_pos_summary,
                    "protection_statuses": demo_protection_statuses,
                    "foreign_unprotected_action": (
                        self._config.demo_execution.foreign_unprotected_action
                    ),
                    "foreign_unprotected_warnings": foreign_unprotected_warnings,
                    "emergency_actions": demo_emergency_records,
                    "calendar_status": calendar_status,
                    "feeds_by_book": _book_feed_status(dq_book_passed, dq_book_reasons),
                    "readonly_market_snapshot": dict(market_snapshot or {}),
                    "scalping_horizon_gate": {
                        "horizon": scalp_gate.horizon,
                        "allowed": scalp_gate.allowed,
                        "reason": scalp_gate.reason,
                        "approved_pairs": [list(p) for p in scalp_gate.approved_pairs],
                    },
                    "feeds": {
                        sym: {"ok": ok, "reasons": list(dq_reasons.get(sym, ()))}
                        for sym, ok in dq_passed.items()
                    },
                    "order_audit_log_path": (
                        str(self._order_audit_log.path)
                        if self._order_audit_log is not None
                        else None
                    ),
                },
            )

        if self._config.monitoring.anchor_dir is not None:
            anchor_ledgers(
                self._state_dir,
                LocalFileAnchorBackend(Path(self._config.monitoring.anchor_dir)),
            )

        return CycleReport(
            timestamp=now,
            bars_ingested=total_bars,
            dq_passed_by_symbol=MappingProxyType(dq_passed),
            dq_reasons_by_symbol=MappingProxyType(dq_reasons),
            signals_emitted=tuple(signals),
            intents_proposed=allocation.intents,
            risk_decisions=tuple(decisions),
            orders_submitted=tuple(orders_submitted),
            fills=tuple(fills_recorded),
            reconciliation_ok=recon_outcome.report.is_clean,
            reconciliation_discrepancies=recon_outcome.report.discrepancies,
            equity_usd=self._equity_usd,
            halted=halted,
            ledger_events_written=ledger_events,
            allocation_mode=allocation_mode,
            allocation_weights=MappingProxyType(dict(allocation_weights_by_book)),
            effective_risk_pct_by_book=MappingProxyType(dict(effective_risk_by_book)),
            shadow_suspended_books=tuple(shadow_suspended),
            calendar_status=calendar_status,
            dq_passed_by_book=MappingProxyType(dq_book_passed),
            dq_reasons_by_book=MappingProxyType(dq_book_reasons),
            market_snapshot=MappingProxyType(dict(market_snapshot or {})),
        )

    def _flatten_requested(self) -> bool:
        """Return True when the operator kill-switch requested a flatten."""
        snapshot = FileRiskControl(self._state_dir).kill_switch()
        return bool(snapshot.active and snapshot.flatten_paper_positions)

    def flatten_open_positions(
        self,
        *,
        reason: str = "kill_switch_flatten",
        as_of: datetime | None = None,
    ) -> int:
        """Flatten open positions (reduce-only closes in demo; simulated otherwise)."""
        if self._broker_mode == "demo":
            if self._demo_coordinator is None or self._demo_adapter is None:
                raise ExecutionInterlockError("Demo coordinator is not initialized.")
            wall = datetime.now(UTC)
            if as_of is not None:
                now = as_of.astimezone(UTC)
            elif self._last_step_ts is not None:
                now = max(wall, self._last_step_ts)
            else:
                now = wall
            broker_positions = list(self._demo_adapter.fetch_open_positions())
            closed = 0
            for pos in broker_positions:
                close_side = Side.SHORT if pos.side is Side.LONG else Side.LONG
                mark_px = self._last_mark_prices.get(
                    pos.symbol.upper(), pos.entry_price
                )
                offset = max(
                    abs(pos.entry_price - pos.stop_price), abs(mark_px) * 0.001, 1e-4
                )
                stop_px = (
                    mark_px + offset
                    if close_side is Side.SHORT
                    else max(mark_px - offset, 1e-6)
                )
                close_intent = OrderIntent(
                    intent_id=f"ks-flat-{pos.position_id}-{int(now.timestamp())}",
                    strategy_id=pos.strategy_id,
                    symbol=pos.symbol,
                    side=close_side,
                    order_type=OrderType.MARKET,
                    lots=pos.lots,
                    entry_price=mark_px,
                    stop_price=stop_px,
                    target_price=None,
                    risk_usd=0.0,
                    created_at=now,
                    reduce_position_id=pos.position_id,
                    reduce_only=True,
                )
                ps = PortfolioState(
                    timestamp=now,
                    equity_usd=self._equity_usd,
                    peak_equity_usd=max(self._peak_equity_usd, self._equity_usd),
                    open_positions=tuple(broker_positions),
                    mark_prices=MappingProxyType(dict(self._last_mark_prices)),
                )
                decision = self._risk_authority.evaluate(close_intent, ps)
                if not decision.is_approved:
                    self._demo_alerts.emit(
                        category="kill_switch_flatten_rejected",
                        severity=AlertSeverity.CRITICAL,
                        title=f"Flatten rejected for {pos.position_id}",
                        message=f"reasons={decision.reasons}",
                        timestamp=now,
                    )
                    continue
                self._demo_coordinator.close_position(
                    pos.position_id,
                    intent=close_intent,
                    decision=decision,
                    lots=decision.approved_lots,
                )
                closed += 1
            self._demo_alerts.emit(
                category="kill_switch_flatten",
                severity=AlertSeverity.CRITICAL,
                title="Kill switch reduce-only flatten executed",
                message=(
                    f"Closed {closed}/{len(broker_positions)} demo positions ({reason})"
                ),
                timestamp=now,
            )
            return closed

        if (
            self._interlock.mode is ExecutionMode.LIVE_BROKER
            or self._config.execution_safety.live_broker_enabled
        ):
            msg = (
                "ApexPipeline refuses flatten through a live broker; "
                "ExecutionInterlock must remain disabled (SIMULATED only)."
            )
            raise ExecutionInterlockError(msg)
        for open_order in list(self._oms.list_open_orders()):
            with contextlib.suppress(ApexError, BrokerError):
                self._oms.cancel_order(open_order.order_id, reason=reason)
        open_positions = list(self._oms.list_positions())
        flattened = 0
        for pos in open_positions:
            if self._flatten_simulated_position(
                pos, fx_rates=self._last_fx_rates, bars_by_symbol={}
            ):
                flattened += 1
        leftover_oms = self._oms.flatten_all_positions(reason=reason)
        flattened += len(leftover_oms)
        self._broker._positions.clear()
        return flattened

    def _sync_oms_after_demo_close(self, intent: OrderIntent, fill: Fill) -> None:
        """Remove or reduce the closed position in local OMS after broker close fill."""
        target_sym = intent.symbol.upper()
        for key, pos in list(self._oms._positions.items()):
            if pos.symbol.upper() != target_sym:
                continue
            if (
                pos.position_id == intent.reduce_position_id
                or pos.strategy_id == intent.strategy_id
            ):
                remaining = round(pos.lots - fill.lots, 8)
                if remaining <= 1e-9:
                    del self._oms._positions[key]
                else:
                    self._oms._positions[key] = replace(pos, lots=remaining)
                self._oms._persist()
                break

    def _demo_broker_specs_map(self) -> dict[str, BrokerSpecView]:
        specs: dict[str, BrokerSpecView] = {}
        for book in self._config.books:
            sym = book.symbol.upper()
            if sym not in specs:
                specs[sym] = broker_spec_from_symbol(self._require_symbol_spec(sym))
        return specs

    def _foreign_positions_excluded(self) -> bool:
        """True when demo config excludes non-APEX positions from APEX limits."""
        return (
            self._demo_adapter is not None
            and self._config.demo_execution.foreign_positions == "exclude_from_limits"
        )

    def _foreign_unprotected_warn_only(self) -> bool:
        """True when unprotected foreign positions are warn-only."""
        return self._config.demo_execution.foreign_unprotected_action == "warn"

    def _is_foreign_position(self, pos: Position) -> bool:
        """Return True when a broker position was not opened by APEX.

        Each demo cycle runs in a fresh process, so the adapter's in-memory
        origin registry is empty. The adapter recovers the strategy from the
        order audit log; an unrecorded APEX position carries its MT5
        idempotency comment (prefix apex:) as strategy_id. A position
        whose strategy_id is a configured APEX strategy id is also APEX's.
        Anything else (manual/mobile trades carry an empty comment) is foreign.
        """
        sid = (pos.strategy_id or "").strip()
        if sid.startswith("apex:"):
            return False
        return sid not in self._books_by_strategy

    def _sync_demo_managed_positions(
        self, broker_positions: Sequence[Position], now: datetime
    ) -> None:
        live_ids = {p.position_id for p in broker_positions}
        for stale_id in list(self._demo_managed_positions):
            if stale_id not in live_ids:
                del self._demo_managed_positions[stale_id]
        self._demo_unmodeled_positions = {}
        for pos in broker_positions:
            if pos.position_id in self._demo_managed_positions:
                continue
            has_stop = math.isfinite(pos.stop_price) and pos.stop_price > 0.0
            synthetic_stop = (
                pos.entry_price * 0.99
                if pos.side is Side.LONG
                else pos.entry_price * 1.01
            )
            # ManagedPosition requires the initial stop strictly on the loss
            # side of entry. A broker SL at breakeven or locking profit is a
            # valid protection, so keep the real SL as confirmed_stop and use a
            # synthetic loss-side initial stop only to satisfy that invariant.
            stop_on_loss_side = has_stop and (
                pos.stop_price < pos.entry_price
                if pos.side is Side.LONG
                else pos.stop_price > pos.entry_price
            )
            stop_px = pos.stop_price if stop_on_loss_side else synthetic_stop
            try:
                self._demo_managed_positions[pos.position_id] = ManagedPosition(
                    position_id=pos.position_id,
                    strategy_id=pos.strategy_id,
                    symbol=pos.symbol,
                    side=pos.side,
                    initial_lots=pos.lots,
                    confirmed_lots=pos.lots,
                    entry_price=pos.entry_price,
                    initial_stop=stop_px,
                    initial_target=pos.target_price,
                    confirmed_stop=pos.stop_price if has_stop else None,
                    confirmed_target=pos.target_price,
                    best_extreme=pos.entry_price,
                    best_close=pos.entry_price,
                    mfe_r=0.0,
                    mae_r=0.0,
                    bars_held=0,
                    partials_done=0,
                    accrued_cost_price=0.0,
                    state=PositionMgmtState.OPEN_INITIAL,
                    protection=(
                        ProtectionStatus.PROTECTED
                        if has_stop
                        else ProtectionStatus.UNPROTECTED
                    ),
                    opened_at=pos.opened_at or now,
                )
            except (ValueError, TypeError) as exc:
                # Never let one unmodelable broker position kill the cycle.
                self._demo_unmodeled_positions[pos.position_id] = (
                    f"{pos.symbol} {pos.side.value} {pos.lots} lots: {exc}"
                )
                _LOGGER.error(
                    "Broker position could not be modeled for protection sync",
                    extra={
                        "position_id": pos.position_id,
                        "symbol": pos.symbol,
                        "error": str(exc),
                    },
                )

    def _make_demo_emergency_auth_factory(
        self, now: datetime
    ) -> Callable[
        [ManagedPosition, EmergencyAction, float], tuple[OrderIntent, RiskDecision]
    ]:
        def _factory(
            mpos: ManagedPosition,
            action: EmergencyAction,
            target_sl: float,
        ) -> tuple[OrderIntent, RiskDecision]:
            broker_positions = (
                list(self._demo_adapter.fetch_open_positions())
                if self._demo_adapter is not None
                else list(self._oms.list_positions())
            )
            if action is EmergencyAction.FLATTEN_AND_HALT:
                close_side = Side.SHORT if mpos.side is Side.LONG else Side.LONG
                mark_px = self._last_mark_prices.get(
                    mpos.symbol.upper(), mpos.entry_price
                )
                ps = PortfolioState(
                    timestamp=now,
                    equity_usd=self._equity_usd,
                    peak_equity_usd=max(self._peak_equity_usd, self._equity_usd),
                    open_positions=tuple(broker_positions),
                    mark_prices=MappingProxyType(dict(self._last_mark_prices)),
                )
                offset = max(mpos.initial_risk_per_unit, abs(mark_px) * 0.001, 1e-4)
                stop_px = (
                    mark_px + offset
                    if close_side is Side.SHORT
                    else max(mark_px - offset, 1e-6)
                )
                intent = OrderIntent(
                    intent_id=f"emg-flat-{mpos.position_id}-{int(now.timestamp())}",
                    strategy_id=mpos.strategy_id,
                    symbol=mpos.symbol,
                    side=close_side,
                    order_type=OrderType.MARKET,
                    lots=mpos.confirmed_lots,
                    entry_price=mark_px,
                    stop_price=stop_px,
                    target_price=None,
                    risk_usd=0.0,
                    created_at=now,
                    reduce_position_id=mpos.position_id,
                    reduce_only=True,
                )
                decision = self._risk_authority.evaluate(intent, ps)
                return intent, decision
            # REPLACE_STOP: create signed approval for re-placing protective SL
            ps = PortfolioState(
                timestamp=now,
                equity_usd=self._equity_usd,
                peak_equity_usd=max(self._peak_equity_usd, self._equity_usd),
                open_positions=tuple(broker_positions),
                mark_prices=MappingProxyType(dict(self._last_mark_prices)),
            )
            sl_val = target_sl if target_sl > 0.0 else mpos.initial_stop
            intent = OrderIntent(
                intent_id=f"emg-sl-{mpos.position_id}-{int(now.timestamp())}",
                strategy_id=mpos.strategy_id,
                symbol=mpos.symbol,
                side=mpos.side,
                order_type=OrderType.MARKET,
                lots=mpos.confirmed_lots,
                entry_price=mpos.entry_price,
                stop_price=sl_val,
                target_price=mpos.confirmed_target,
                risk_usd=0.0,
                created_at=now,
            )
            decision = self._risk_authority.evaluate(intent, ps)
            return intent, decision

        return _factory

    def _fill_pending_simulated_orders(
        self,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        fx_rates: Mapping[str, float],
        *,
        bars_by_book: Mapping[str, Sequence[Bar]] | None = None,
    ) -> list[Fill]:
        """Fill pending simulated orders from prior cycles on current bar open."""
        if self._broker_mode == "demo":
            return []
        latest_by_symbol: dict[str, Bar] = {}
        for sym, seq in bars_by_symbol.items():
            if seq:
                latest_by_symbol[sym.upper()] = seq[-1]
        if bars_by_book is not None:
            for book in self._config.books:
                sym = book.symbol.upper()
                book_seq = bars_by_book.get(book.book_id)
                if book_seq and sym not in latest_by_symbol:
                    latest_by_symbol[sym] = book_seq[-1]

        recorded: list[Fill] = []
        for sym, bar in latest_by_symbol.items():
            positions_before = self._oms.list_positions()
            processed = self._broker.process_pending_orders(sym, [bar])
            for order, order_fills in processed:
                if order_fills:
                    for fill in order_fills:
                        self._oms.record_fill(order.order_id, fill)
                        self._book_fill_driven_accounting(
                            fill, positions_before, fx_rates
                        )
                        positions_before = self._oms.list_positions()
                        recorded.append(fill)
                elif order.status in (OrderStatus.REJECTED, OrderStatus.CANCELLED):
                    self._oms._orders[order.order_id] = order
                    self._oms._persist()
        return recorded

    def _update_open_positions(
        self,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        fx_rates: Mapping[str, float],
    ) -> None:
        """Close positions hitting stop/target on latest bar and update equity."""
        if self._broker_mode == "demo":
            return
        open_positions = list(self._oms.list_positions())
        for pos in open_positions:
            bars = bars_by_symbol.get(pos.symbol.upper())
            if not bars:
                continue
            bar = bars[-1]
            exit_px: float | None = None
            if pos.side is Side.LONG:
                if pos.stop_price is not None and bar.low <= pos.stop_price:
                    exit_px = pos.stop_price
                elif pos.target_price is not None and bar.high >= pos.target_price:
                    exit_px = pos.target_price
            else:
                if pos.stop_price is not None and bar.high >= pos.stop_price:
                    exit_px = pos.stop_price
                elif pos.target_price is not None and bar.low <= pos.target_price:
                    exit_px = pos.target_price

            if exit_px is None:
                continue

            pnl_usd = self._exit_pnl_usd(pos, exit_px, fx_rates)
            self._equity_usd = max(0.0, self._equity_usd + pnl_usd)
            self._broker._equity_usd = self._equity_usd
            # Remove closed position from both OMS and simulated broker atomically
            self._oms._positions.pop(pos.position_id, None)
            self._oms._persist()
            self._broker._positions.pop(pos.symbol, None)

    def _run_trade_management(
        self,
        *,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        fx_rates: Mapping[str, float],
        now: datetime,
        corr_id: str,
        halted: bool,
    ) -> tuple[int, bool]:
        """Evaluate optional trade management and apply signed simulated mods."""
        manager = self._trade_manager
        if manager is None:
            return 0, False

        events_written = 0
        sync_events = manager.sync_from_oms(self._oms.list_positions(), now=now)
        for event in sync_events:
            self._append_tm_ledger(event, now=now, corr_id=corr_id)
            events_written += 1

        snapshot = self._snapshot_provider.fetch_snapshot()
        try:
            result = manager.evaluate(
                local_positions=self._oms.list_positions(),
                broker_positions=snapshot.positions,
                bars_by_symbol=bars_by_symbol,
                specs_by_symbol=self._profile.symbols,
                now=now,
                halted=halted,
            )
        except CalendarError as exc:
            reason = f"calendar fail-safe CALENDAR_FAILSAFE: {exc}"
            self._kill_switch.halt_all(reason)
            self._portfolio_ledger.append_record(
                "calendar_failsafe_halt",
                {
                    "timestamp_utc": now.isoformat(),
                    "reason": reason,
                    "correlation_id": corr_id,
                },
            )
            return events_written + 1, True
        for event in result.audit_events:
            self._append_tm_ledger(event, now=now, corr_id=corr_id)
            events_written += 1

        for action in result.approved_actions:
            applied = self._apply_approved_management_action(
                action, fx_rates=fx_rates, bars_by_symbol=bars_by_symbol
            )
            if not applied:
                if action.proposal.action is ManagementAction.MOVE_STOP:
                    events_written += self._escalate_broker_mod_failure(
                        action,
                        manager=manager,
                        bars_by_symbol=bars_by_symbol,
                        now=now,
                        corr_id=corr_id,
                        halted=halted,
                    )
                    halted = True
                continue
            spec = self._profile.symbols.get(action.symbol.upper())
            if spec is None:
                continue
            confirm_ev = manager.confirm_applied(
                action,
                self._broker.fetch_open_positions(),
                now=now,
                spec=broker_spec_from_symbol(spec),
            )
            if confirm_ev is not None:
                self._append_tm_ledger(confirm_ev, now=now, corr_id=corr_id)
                events_written += 1

        tm_halted = False
        if result.halt_new_entries:
            reason = result.halt_reason or "trade_management_emergency"
            self._kill_switch.halt_all(reason)
            tm_halted = True
            self._portfolio_ledger.append_record(
                "trade_management_halt",
                {
                    "timestamp_utc": now.isoformat(),
                    "reason": reason,
                    "correlation_id": corr_id,
                },
            )
            events_written += 1
        return events_written, tm_halted

    def _rolling_risk_multiplier_for_decision(self, decision: RiskDecision) -> float:
        """Return the rolling-breaker risk multiplier recorded for `decision`."""
        throttle_reasons = {
            RiskReasonCode.ROLLING_5D_DD_THROTTLE.value,
            RiskReasonCode.ROLLING_20D_DD_THROTTLE.value,
            RiskReasonCode.ROLLING_DD_THROTTLE.value,
        }
        halt_reasons = {
            RiskReasonCode.ROLLING_5D_DD_HALT.value,
            RiskReasonCode.ROLLING_20D_DD_HALT.value,
            RiskReasonCode.ROLLING_DD_HALT.value,
        }
        if any(reason in halt_reasons for reason in decision.reasons):
            return 0.0
        if any(reason in throttle_reasons for reason in decision.reasons):
            return float(self._config.risk.limits.rolling_drawdown_soft_risk_multiplier)
        return 1.0

    def _append_tm_ledger(
        self,
        event: TradeManagementAuditEvent,
        *,
        now: datetime,
        corr_id: str,
    ) -> None:
        payload = {
            "timestamp_utc": now.isoformat(),
            "correlation_id": corr_id,
            "event_type": event.event_type,
            "position_id": event.position_id,
            "symbol": event.symbol,
            "reason_code": event.reason_code,
        }
        self._portfolio_ledger.append_record("trade_management", payload)

    def _apply_approved_management_action(
        self,
        action: ApprovedManagementAction,
        *,
        fx_rates: Mapping[str, float],
        bars_by_symbol: Mapping[str, Sequence[Bar]],
    ) -> bool:
        """Apply a signed simulated modification to OMS and the simulated broker."""
        oms_pos = next(
            (
                pos
                for pos in self._oms.list_positions()
                if pos.position_id == action.position_id
            ),
            None,
        )
        if oms_pos is None:
            return False
        broker_pos = self._broker._positions.get(oms_pos.symbol)
        proposal = action.proposal
        decision = action.decision

        if proposal.action is ManagementAction.MOVE_STOP:
            new_stop = decision.approved_stop
            if new_stop is None:
                return False
            try:
                modified = self._broker.modify_position_stop(oms_pos.symbol, new_stop)
            except BrokerError:
                return False
            if abs(float(modified.stop_price) - float(new_stop)) > 1e-9:
                return False
            self._replace_simulated_position(oms_pos, modified, stop_price=new_stop)
            return True

        if proposal.action is ManagementAction.MOVE_TARGET:
            new_target = decision.approved_target
            if new_target is None:
                return False
            self._replace_simulated_position(
                oms_pos, broker_pos, target_price=new_target
            )
            return True

        if proposal.action is ManagementAction.PARTIAL_CLOSE:
            close_lots = decision.approved_close_lots or 0.0
            remaining = round(oms_pos.lots - close_lots, 8)
            if close_lots <= 0.0:
                return False
            if remaining <= 1e-9:
                return self._flatten_simulated_position(
                    oms_pos, fx_rates=fx_rates, bars_by_symbol=bars_by_symbol
                )
            self._replace_simulated_position(oms_pos, broker_pos, lots=remaining)
            return True

        if proposal.action is ManagementAction.CLOSE:
            return self._flatten_simulated_position(
                oms_pos, fx_rates=fx_rates, bars_by_symbol=bars_by_symbol
            )
        return False

    def _replace_simulated_position(
        self,
        oms_pos: Position,
        broker_pos: Position | None,
        *,
        stop_price: float | None = None,
        target_price: float | None = None,
        lots: float | None = None,
    ) -> None:
        updated_oms = oms_pos
        updated_broker = broker_pos
        if stop_price is not None:
            updated_oms = replace(updated_oms, stop_price=stop_price)
            if updated_broker is not None:
                updated_broker = replace(updated_broker, stop_price=stop_price)
        if target_price is not None:
            updated_oms = replace(updated_oms, target_price=target_price)
            if updated_broker is not None:
                updated_broker = replace(updated_broker, target_price=target_price)
        if lots is not None:
            updated_oms = replace(updated_oms, lots=lots)
            if updated_broker is not None:
                updated_broker = replace(updated_broker, lots=lots)
        self._oms._positions[oms_pos.position_id] = updated_oms
        self._oms._persist()
        if updated_broker is not None:
            self._broker._positions[oms_pos.symbol] = updated_broker

    def _flatten_simulated_position(
        self,
        pos: Position,
        *,
        fx_rates: Mapping[str, float],
        bars_by_symbol: Mapping[str, Sequence[Bar]],
    ) -> bool:
        bars = bars_by_symbol.get(pos.symbol.upper())
        exit_px = (
            bars[-1].close
            if bars
            else self._last_mark_prices.get(pos.symbol.upper(), pos.entry_price)
        )
        pnl_usd = self._exit_pnl_usd(pos, exit_px, fx_rates)
        self._equity_usd = max(0.0, self._equity_usd + pnl_usd)
        self._broker._equity_usd = self._equity_usd
        self._oms._positions.pop(pos.position_id, None)
        self._oms._persist()
        self._broker._positions.pop(pos.symbol, None)
        self._broker._positions.pop(pos.position_id, None)
        return True

    def _exit_pnl_usd(
        self,
        pos: Position,
        exit_px: float,
        fx_rates: Mapping[str, float],
    ) -> float:
        """Convert a stop/target/flatten price move into USD PnL."""
        spec = self._profile.symbols.get(pos.symbol.upper())
        price_diff = (
            (exit_px - pos.entry_price)
            if pos.side is Side.LONG
            else (pos.entry_price - exit_px)
        )
        if spec is None:
            return price_diff * pos.lots
        try:
            value_per_price = value_per_price_unit_per_lot_usd(spec, fx_rates)
        except RiskVetoError:
            quote_ccy = spec.instrument.quote_currency.upper()
            if quote_ccy == "USD":
                value_per_price = float(spec.instrument.contract_size)
            elif quote_ccy == "USC":
                value_per_price = float(spec.instrument.contract_size) * 0.01
            else:
                value_per_price = 0.0
        return price_diff * pos.lots * value_per_price

    def _refresh_sim_quote_fx(self, fx_rates: Mapping[str, float]) -> None:
        """Refresh simulator quote-to-USD multipliers from the current FX map."""
        for book in self._config.books:
            sym = book.symbol.upper()
            spec = self._profile.symbols.get(sym)
            if spec is None:
                continue
            quote = spec.instrument.quote_currency.upper()
            sim_spec = self._simulator.get_spec(sym)
            try:
                quote_to_usd = resolve_currency_to_usd(quote, fx_rates)
            except RiskVetoError:
                quote_to_usd = sim_spec.quote_to_usd
            self._simulator.register_spec(
                replace(
                    sim_spec,
                    quote_currency=quote,
                    quote_to_usd=quote_to_usd,
                )
            )

    def _persist_skipped_signals(
        self,
        skipped: Sequence[object],
        *,
        now: datetime,
        corr_id: str,
    ) -> int:
        written = 0
        for item in skipped:
            slot_id = str(getattr(item, "slot_id", ""))
            strategy_id = str(getattr(item, "strategy_id", ""))
            book_cfg = self._books_by_strategy.get(strategy_id)
            ledger = (
                self._book_ledgers[book_cfg.book_id]
                if book_cfg is not None
                else self._portfolio_ledger
            )
            ledger.append_record(
                "skipped_signal",
                {
                    "slot_id": slot_id,
                    "strategy_id": strategy_id,
                    "symbol": str(getattr(item, "symbol", "")),
                    "direction": int(getattr(item, "direction", 0)),
                    "reason": str(getattr(item, "reason", "")),
                    "timestamp_utc": now.isoformat(),
                    "correlation_id": corr_id,
                },
            )
            written += 1
        return written

    def _vol_contraction_multipliers(
        self,
        regimes_by_symbol: Mapping[str, RegimeState],
    ) -> dict[str, float]:
        """Return opt-in 0.5x multipliers from the volatility axis only.

        Trend-axis labels are ignored. When the overlay is disabled the mapping
        is empty and constructor risk is unchanged.
        """
        cfg = self._config.regime
        if not cfg.vol_contraction_half_size:
            return {}
        multipliers: dict[str, float] = {}
        half = float(cfg.vol_contraction_multiplier)
        for book in self._config.books:
            state = regimes_by_symbol.get(book.symbol.upper())
            contraction = False
            if state is not None:
                flag = state.features.get("vol_contraction")
                if flag is not None:
                    contraction = flag >= 0.5
                else:
                    rv20 = state.features.get("rv20")
                    rv_med = state.features.get("rv_median")
                    if rv20 is not None and rv_med is not None:
                        contraction = rv20 < rv_med
            multipliers[book.book_id] = half if contraction else 1.0
            multipliers[book.strategy_id] = multipliers[book.book_id]
        return multipliers

    def _filter_pretrade_hygiene_entries(
        self,
        intents: Sequence[OrderIntent],
        *,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        open_positions: Sequence[Position],
        now: datetime,
        corr_id: str,
    ) -> tuple[tuple[OrderIntent, ...], int]:
        """Skip new entries that fail spread or rollover hygiene; keep exits."""
        hygiene = self._config.pretrade_hygiene
        if not hygiene.enabled:
            return tuple(intents), 0
        kept: list[OrderIntent] = []
        written = 0
        caps = {
            str(symbol).upper(): float(cap)
            for symbol, cap in hygiene.spread_caps_points.items()
        }
        for intent in intents:
            if _is_reducing_intent(intent, open_positions):
                kept.append(intent)
                continue
            symbol = intent.symbol.upper()
            reason: str | None = None
            detail: dict[str, Any] = {
                "timestamp_utc": now.isoformat(),
                "intent_id": intent.intent_id,
                "strategy_id": intent.strategy_id,
                "symbol": symbol,
                "correlation_id": corr_id,
                "entries_only": True,
            }
            if hygiene.rollover_blackout_enabled and is_rollover_blackout(
                now,
                symbol=symbol,
                start_hour_utc=hygiene.rollover_start_hour_utc,
                end_hour_utc=hygiene.rollover_end_hour_utc,
            ):
                reason = ROLLOVER_BLACKOUT
                detail["window_utc"] = (
                    f"{hygiene.rollover_start_hour_utc:02d}:00-"
                    f"{hygiene.rollover_end_hour_utc:02d}:00"
                )
            elif hygiene.spread_caps_enabled and symbol in caps:
                bars = bars_by_symbol.get(symbol, ())
                last_bar = bars[-1] if bars else None
                spec = self._profile.symbols.get(symbol)
                spread_px = spread_price_from_bar(last_bar, spec)
                cap = caps[symbol]
                if spread_px is None:
                    reason = SPREAD_UNAVAILABLE
                    detail["cap_points"] = cap
                else:
                    points = spread_points(spread_px, symbol=symbol, spec=spec)
                    detail["spread_points"] = points
                    detail["cap_points"] = cap
                    if points > cap + 1e-9:
                        reason = SPREAD_CAP
            if reason is None:
                kept.append(intent)
                continue
            detail["reason"] = reason
            book_cfg = self._books_by_strategy.get(intent.strategy_id)
            ledger = (
                self._book_ledgers[book_cfg.book_id]
                if book_cfg is not None
                else self._portfolio_ledger
            )
            ledger.append_record("pretrade_entry_skip", detail)
            self._portfolio_ledger.append_record("pretrade_entry_skip", detail)
            written += 2
        return tuple(kept), written

    def _calendar_status(self, now: datetime) -> str:
        """Return a clear calendar status for this cycle.

        CALENDAR_NOT_CONFIGURED means no entry gate is configured.
        CALENDAR_HEALTHY means the configured snapshot is fresh.
        Any other CALENDAR_<STATUS> (MISSING, STALE, MALFORMED, CONFLICT,
        UNAVAILABLE) means the configured gate cannot assess event risk, and
        new entries are blocked (fail closed).
        """
        if not calendar_source_configured(self._config.calendar):
            return "CALENDAR_NOT_CONFIGURED"
        provider = self._calendar_provider
        health_fn = getattr(provider, "health", None)
        if not callable(health_fn):
            return "CALENDAR_CONFIGURED"
        refresh = getattr(provider, "refresh", None)
        health = refresh(now) if callable(refresh) else health_fn(now)
        status = getattr(health, "status", None)
        value = getattr(status, "value", status)
        return f"CALENDAR_{value}"

    def _calendar_pre_entry_gate(
        self,
        *,
        now: datetime,
        corr_id: str,
    ) -> tuple[bool, frozenset[str], int]:
        """Evaluate calendar fail-safe independently of trade_management_enabled."""
        blocked: set[str] = set()
        events = 0
        halt = False
        symbols = tuple(
            dict.fromkeys(book.symbol.upper() for book in self._config.books)
        )
        for symbol in symbols:
            try:
                windows = self._calendar_provider.active_windows(symbol, now)
            except CalendarError as exc:
                reason = f"calendar fail-safe CALENDAR_FAILSAFE: {exc}"
                self._kill_switch.halt_all(reason)
                self._portfolio_ledger.append_record(
                    "calendar_failsafe_halt",
                    {
                        "timestamp_utc": now.isoformat(),
                        "reason": reason,
                        "symbol": symbol,
                        "fail_safe_mode": self._config.calendar.fail_safe_mode,
                        "correlation_id": corr_id,
                    },
                )
                return True, frozenset(symbols), events + 1
            high_windows = [
                win
                for win in windows
                if str(win.impact).upper() == "HIGH"
                or win.event_id == "CALENDAR_FAILSAFE"
            ]
            nfp_windows = [
                win
                for win in windows
                if win.event_id != "CALENDAR_FAILSAFE"
                and is_nfp_event(title=win.title, event_id=win.event_id)
                and self._nfp_window_active(win, now)
            ]
            hygiene = self._config.pretrade_hygiene
            nfp_enabled = hygiene.enabled and hygiene.nfp_entry_blackout_enabled
            if not high_windows and not (nfp_enabled and nfp_windows):
                continue
            blocked.add(symbol)
            failsafe = any(win.event_id == "CALENDAR_FAILSAFE" for win in high_windows)
            nfp_only = (
                nfp_enabled
                and nfp_windows
                and not failsafe
                and all(
                    is_nfp_event(title=win.title, event_id=win.event_id)
                    for win in high_windows
                )
            )
            if failsafe:
                record_type = "calendar_failsafe"
                reason = "CALENDAR_FAILSAFE"
            elif nfp_only or (nfp_enabled and nfp_windows and not high_windows):
                record_type = "nfp_entry_blackout"
                reason = NFP_ENTRY_BLACKOUT
            else:
                record_type = "calendar_entry_block"
                reason = "CALENDAR_HIGH_IMPACT"
            active = high_windows or nfp_windows
            self._portfolio_ledger.append_record(
                record_type,
                {
                    "timestamp_utc": now.isoformat(),
                    "symbol": symbol,
                    "event_ids": [win.event_id for win in active],
                    "reason": reason,
                    "fail_safe_mode": self._config.calendar.fail_safe_mode,
                    "correlation_id": corr_id,
                    "entries_only": True,
                },
            )
            events += 1
        return halt, frozenset(blocked), events

    def _nfp_window_active(self, window: object, now: datetime) -> bool:
        """Return True when ``now`` is inside the configured ±NFP entry window."""
        starts_at = getattr(window, "starts_at", None)
        if not isinstance(starts_at, datetime):
            return False
        high_pre = self._config.calendar.high_pre_minutes
        scheduled = starts_at + timedelta(minutes=high_pre)
        nfp_pre = timedelta(minutes=self._config.calendar.nfp_pre_minutes)
        nfp_post = timedelta(minutes=self._config.calendar.nfp_post_minutes)
        return scheduled - nfp_pre <= now <= scheduled + nfp_post

    def _filter_calendar_blocked_entries(
        self,
        intents: Sequence[OrderIntent],
        *,
        blocked_symbols: frozenset[str],
        open_positions: Sequence[Position],
        halt_new_entries: bool,
    ) -> tuple[OrderIntent, ...]:
        kept: list[OrderIntent] = []
        for intent in intents:
            reducing = _is_reducing_intent(intent, open_positions)
            if reducing:
                kept.append(intent)
                continue
            if halt_new_entries or intent.symbol.upper() in blocked_symbols:
                continue
            kept.append(intent)
        return tuple(kept)

    def _handle_broker_order_error(
        self,
        intent: OrderIntent,
        exc: BrokerError,
        *,
        now: datetime,
        corr_id: str,
    ) -> int:
        self._portfolio_ledger.append_record(
            "broker_incident",
            {
                "timestamp_utc": now.isoformat(),
                "intent_id": intent.intent_id,
                "symbol": intent.symbol,
                "error": str(exc),
                "correlation_id": corr_id,
            },
        )
        if self._alerts is not None:
            self._alerts.emit(
                AlertEvent(
                    code="BROKER_ORDER_ERROR",
                    severity=AlertSeverity.WARNING,
                    message=f"Broker error submitting {intent.intent_id}: {exc}",
                    source="apex.runtime.pipeline",
                    timestamp=now,
                    correlation_id=corr_id,
                )
            )
        return 1

    def _handle_risk_authority_failure(
        self,
        exc: RiskVetoError,
        *,
        now: datetime,
        corr_id: str,
    ) -> int:
        reason = f"RiskAuthority IPC/veto failure: {exc}"
        self._kill_switch.halt_all(reason)
        self._portfolio_ledger.append_record(
            "risk_authority_incident",
            {
                "timestamp_utc": now.isoformat(),
                "reason": reason,
                "correlation_id": corr_id,
            },
        )
        if self._alerts is not None:
            self._alerts.emit(
                AlertEvent(
                    code="RISK_AUTHORITY_FAILURE",
                    severity=AlertSeverity.CRITICAL,
                    message=reason,
                    source="apex.runtime.pipeline",
                    timestamp=now,
                    correlation_id=corr_id,
                )
            )
        return 1

    def _book_fill_driven_accounting(
        self,
        fill: Fill,
        positions_before: Sequence[Position],
        fx_rates: Mapping[str, float],
    ) -> None:
        """Book realised PnL and fill costs into runtime equity."""
        cost = float(fill.commission_usd) + float(fill.slippage_usd)
        pnl = 0.0
        for pos in positions_before:
            if pos.symbol != fill.symbol or pos.side is fill.side:
                continue
            closed_lots = min(pos.lots, fill.lots)
            pnl = self._exit_pnl_usd(pos, fill.fill_price, fx_rates) * (
                closed_lots / pos.lots if pos.lots else 0.0
            )
            break
        self._equity_usd = max(0.0, self._equity_usd + pnl - cost)
        self._broker._equity_usd = self._equity_usd

    def _escalate_broker_mod_failure(
        self,
        action: ApprovedManagementAction,
        *,
        manager: PipelineTradeManager,
        bars_by_symbol: Mapping[str, Sequence[Bar]],
        now: datetime,
        corr_id: str,
        halted: bool,
    ) -> int:
        reason = (
            f"TM_BROKER_MOD_FAILED: broker stop modify failed for "
            f"{action.symbol} position {action.position_id}"
        )
        self._portfolio_ledger.append_record(
            "TM_BROKER_MOD_FAILED",
            {
                "timestamp_utc": now.isoformat(),
                "position_id": action.position_id,
                "symbol": action.symbol,
                "reason": reason,
                "correlation_id": corr_id,
            },
        )
        if self._alerts is not None:
            self._alerts.emit(
                AlertEvent(
                    code="TM_BROKER_MOD_FAILED",
                    severity=AlertSeverity.CRITICAL,
                    message=reason,
                    source="apex.runtime.pipeline",
                    timestamp=now,
                    correlation_id=corr_id,
                )
            )
        snapshot = self._snapshot_provider.fetch_snapshot()
        result = manager.evaluate(
            local_positions=self._oms.list_positions(),
            broker_positions=snapshot.positions,
            bars_by_symbol=bars_by_symbol,
            specs_by_symbol=self._profile.symbols,
            now=now,
            halted=halted,
        )
        written = 1
        for event in result.audit_events:
            self._append_tm_ledger(event, now=now, corr_id=corr_id)
            written += 1
        if result.halt_new_entries:
            self._kill_switch.halt_all(
                result.halt_reason or "trade_management_emergency"
            )
        return written
