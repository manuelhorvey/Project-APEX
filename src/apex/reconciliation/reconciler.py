"""Local-vs-broker state reconciler with severity classification and halt signals."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from apex.domain import Order, OrderStatus, Position, ReconciliationError
from apex.execution import DefaultOrderManagementSystem
from apex.observability import (
    AlertDispatcher,
    AlertEvent,
    AlertSeverity,
    MetricsRegistry,
    get_logger,
)
from apex.reconciliation.interfaces import (
    DiscrepancySeverity,
    ReconciliationDiscrepancy,
    ReconciliationReport,
)
from apex.reconciliation.snapshot import BrokerSnapshotProvider
from apex.risk import KillSwitch

__all__ = [
    "DefaultReconciler",
    "ReconciliationAction",
    "ReconciliationOutcome",
    "ReconciliationThresholds",
]

_LOGGER = get_logger("apex.reconciliation.reconciler")


class ReconciliationAction(StrEnum):
    """Operational action recommended or triggered by a reconciliation cycle."""

    NONE = "NONE"
    ALERT = "ALERT"
    HALT = "HALT"


@dataclass(frozen=True, slots=True)
class ReconciliationThresholds:
    """Tolerance and escalation thresholds for state reconciliation."""

    lot_tolerance: float = 1e-6
    price_tolerance_pct: float = 0.25
    equity_info_usd: float = 0.50
    equity_warning_usd: float = 5.0
    equity_critical_usd: float = 25.0
    equity_warning_pct: float = 1.0
    equity_critical_pct: float = 3.0
    halt_on_critical: bool = True


@dataclass(frozen=True, slots=True)
class ReconciliationOutcome:
    """Full reconciliation result pairing the report with operational action."""

    report: ReconciliationReport
    action: ReconciliationAction
    halt_reason: str | None = None
    alerts_emitted: int = 0

    @property
    def should_halt(self) -> bool:
        """Return True when reconciliation requires an immediate trading halt."""
        return self.action is ReconciliationAction.HALT


class DefaultReconciler:
    """Compares local OMS positions/orders/equity against read-only broker truth."""

    def __init__(
        self,
        *,
        thresholds: ReconciliationThresholds | None = None,
        alert_dispatcher: AlertDispatcher | None = None,
        kill_switch: KillSwitch | None = None,
        metrics: MetricsRegistry | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._thresholds = (
            thresholds if thresholds is not None else ReconciliationThresholds()
        )
        self._alerts = alert_dispatcher
        self._kill_switch = kill_switch
        self._metrics = metrics if metrics is not None else MetricsRegistry()
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    def reconcile(
        self,
        local_positions: Sequence[Position],
        broker_positions: Sequence[Position],
        local_orders: Sequence[Order],
        broker_orders: Sequence[Order],
        local_equity_usd: float,
        broker_equity_usd: float,
    ) -> ReconciliationReport:
        """Compute all position, order, and equity discrepancies."""
        now = self._clock().astimezone(UTC)
        discrepancies: list[ReconciliationDiscrepancy] = []

        self._compare_positions(local_positions, broker_positions, discrepancies)
        self._compare_orders(local_orders, broker_orders, discrepancies)
        self._compare_equity(local_equity_usd, broker_equity_usd, discrepancies)

        is_clean = not any(
            d.severity in (DiscrepancySeverity.WARNING, DiscrepancySeverity.CRITICAL)
            for d in discrepancies
        )
        report = ReconciliationReport(
            checked_at=now,
            is_clean=is_clean,
            discrepancies=tuple(discrepancies),
            local_equity_usd=local_equity_usd,
            broker_equity_usd=broker_equity_usd,
        )
        self._record_metrics(report)
        return report

    def evaluate_report(
        self,
        report: ReconciliationReport,
        *,
        raise_on_halt: bool = False,
    ) -> ReconciliationOutcome:
        """Classify operational action, emit alerts, and engage kill switch on HALT."""
        criticals = [
            d
            for d in report.discrepancies
            if d.severity is DiscrepancySeverity.CRITICAL
        ]
        warnings = [
            d for d in report.discrepancies if d.severity is DiscrepancySeverity.WARNING
        ]

        action = ReconciliationAction.NONE
        halt_reason: str | None = None
        if criticals and self._thresholds.halt_on_critical:
            action = ReconciliationAction.HALT
            codes = ", ".join(sorted({d.code for d in criticals}))
            halt_reason = (
                f"Reconciliation CRITICAL mismatch ({len(criticals)} finding(s): "
                f"{codes})"
            )
        elif criticals or warnings:
            action = ReconciliationAction.ALERT

        alerts_emitted = self._dispatch_alerts(report, action, halt_reason)

        if action is ReconciliationAction.HALT and halt_reason is not None:
            self._metrics.inc("reconciliation.halts")
            _LOGGER.critical(
                "Reconciliation triggered HALT",
                extra={
                    "reason": halt_reason,
                    "critical_count": len(criticals),
                },
            )
            if self._kill_switch is not None:
                self._kill_switch.halt_all(halt_reason)
            if raise_on_halt:
                raise ReconciliationError(halt_reason)

        return ReconciliationOutcome(
            report=report,
            action=action,
            halt_reason=halt_reason,
            alerts_emitted=alerts_emitted,
        )

    def reconcile_oms_with_provider(
        self,
        oms: DefaultOrderManagementSystem,
        provider: BrokerSnapshotProvider,
        *,
        local_equity_usd: float,
        raise_on_halt: bool = False,
    ) -> ReconciliationOutcome:
        """Fetch read-only broker snapshot, reconcile against OMS, and evaluate halt."""
        snapshot = provider.fetch_snapshot()
        report = self.reconcile(
            local_positions=oms.list_positions(),
            broker_positions=snapshot.positions,
            local_orders=oms.list_open_orders(),
            broker_orders=snapshot.open_orders,
            local_equity_usd=local_equity_usd,
            broker_equity_usd=snapshot.equity_usd,
        )
        return self.evaluate_report(report, raise_on_halt=raise_on_halt)

    def _compare_positions(
        self,
        local_positions: Sequence[Position],
        broker_positions: Sequence[Position],
        out: list[ReconciliationDiscrepancy],
    ) -> None:
        self._flag_unprotected_positions(local_positions, source="local", out=out)
        self._flag_unprotected_positions(broker_positions, source="broker", out=out)

        local_by_sym = _aggregate_positions_by_symbol(local_positions)
        broker_by_sym = _aggregate_positions_by_symbol(broker_positions)
        all_symbols = sorted(set(local_by_sym) | set(broker_by_sym))

        for sym in all_symbols:
            lpos = local_by_sym.get(sym)
            bpos = broker_by_sym.get(sym)
            if lpos is None and bpos is not None:
                out.append(
                    ReconciliationDiscrepancy(
                        code="GHOST_BROKER_POSITION",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=sym,
                        description=(
                            f"Broker reports open {bpos.side.value} {bpos.lots:.4f} "
                            f"lots on {sym} unknown to local OMS"
                        ),
                    )
                )
                continue
            if bpos is None and lpos is not None:
                out.append(
                    ReconciliationDiscrepancy(
                        code="MISSING_BROKER_POSITION",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=sym,
                        description=(
                            f"Local OMS expects {lpos.side.value} {lpos.lots:.4f} "
                            f"lots on {sym} but broker reports no position"
                        ),
                    )
                )
                continue
            if lpos is None or bpos is None:
                continue

            if lpos.side is not bpos.side:
                out.append(
                    ReconciliationDiscrepancy(
                        code="POSITION_SIDE_MISMATCH",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=sym,
                        description=(
                            f"Local OMS is {lpos.side.value} while broker is "
                            f"{bpos.side.value} on {sym}"
                        ),
                    )
                )
                continue

            if abs(lpos.lots - bpos.lots) > self._thresholds.lot_tolerance:
                out.append(
                    ReconciliationDiscrepancy(
                        code="POSITION_SIZE_MISMATCH",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=sym,
                        description=(
                            f"Lot size mismatch on {sym}: local={lpos.lots:.4f} "
                            f"vs broker={bpos.lots:.4f}"
                        ),
                    )
                )

            if bpos.entry_price > 0.0:
                price_diff_pct = (
                    abs(lpos.entry_price - bpos.entry_price) / bpos.entry_price * 100.0
                )
                if price_diff_pct > self._thresholds.price_tolerance_pct:
                    out.append(
                        ReconciliationDiscrepancy(
                            code="POSITION_PRICE_DRIFT",
                            severity=DiscrepancySeverity.WARNING,
                            symbol=sym,
                            description=(
                                f"Entry price drift on {sym}: "
                                f"local={lpos.entry_price:.5f} vs "
                                f"broker={bpos.entry_price:.5f} ({price_diff_pct:.2f}%)"
                            ),
                        )
                    )

            if (
                _is_valid_protective_stop(lpos.stop_price)
                and _is_valid_protective_stop(bpos.stop_price)
                and abs(lpos.stop_price - bpos.stop_price)
                / max(lpos.stop_price, bpos.stop_price)
                * 100.0
                > self._thresholds.price_tolerance_pct
            ):
                out.append(
                    ReconciliationDiscrepancy(
                        code="POSITION_STOP_MISMATCH",
                        severity=DiscrepancySeverity.WARNING,
                        symbol=sym,
                        description=(
                            f"Stop price mismatch on {sym}: "
                            f"local={lpos.stop_price:.5f} "
                            f"vs broker={bpos.stop_price:.5f}"
                        ),
                    )
                )

    def _flag_unprotected_positions(
        self,
        positions: Sequence[Position],
        *,
        source: str,
        out: list[ReconciliationDiscrepancy],
    ) -> None:
        """Flag any open position whose protective stop is missing or non-positive."""
        for pos in positions:
            if pos.lots <= self._thresholds.lot_tolerance:
                continue
            raw_stop: object = pos.stop_price
            stop_value = float(raw_stop) if isinstance(raw_stop, (int, float)) else None
            if _is_valid_protective_stop(stop_value):
                continue
            stop_repr = "None" if raw_stop is None else str(raw_stop)
            out.append(
                ReconciliationDiscrepancy(
                    code="UNPROTECTED_POSITION",
                    severity=DiscrepancySeverity.CRITICAL,
                    symbol=pos.symbol,
                    description=(
                        f"{source} open {pos.side.value} {pos.lots:.4f} lots on "
                        f"{pos.symbol} has no valid protective stop "
                        f"(stop_price={stop_repr})"
                    ),
                )
            )

    def _compare_orders(
        self,
        local_orders: Sequence[Order],
        broker_orders: Sequence[Order],
        out: list[ReconciliationDiscrepancy],
    ) -> None:
        local_by_id = {o.order_id: o for o in local_orders}
        broker_by_id = {o.order_id: o for o in broker_orders}
        all_ids = sorted(set(local_by_id) | set(broker_by_id))

        for oid in all_ids:
            lo = local_by_id.get(oid)
            bo = broker_by_id.get(oid)
            if lo is None and bo is not None:
                out.append(
                    ReconciliationDiscrepancy(
                        code="UNKNOWN_BROKER_ORDER",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=bo.symbol,
                        description=(
                            f"Broker has open order {oid} ({bo.side.value} "
                            f"{bo.lots:.4f} {bo.symbol}) unknown to local OMS"
                        ),
                    )
                )
                continue
            if bo is None and lo is not None:
                sev = (
                    DiscrepancySeverity.CRITICAL
                    if lo.status
                    in (OrderStatus.SUBMITTED, OrderStatus.PARTIALLY_FILLED)
                    else DiscrepancySeverity.WARNING
                )
                out.append(
                    ReconciliationDiscrepancy(
                        code="MISSING_BROKER_ORDER",
                        severity=sev,
                        symbol=lo.symbol,
                        description=(
                            f"Local OMS tracks open order {oid} ({lo.status.value}) "
                            f"missing at broker"
                        ),
                    )
                )
                continue
            if lo is None or bo is None:
                continue

            if abs(lo.lots - bo.lots) > self._thresholds.lot_tolerance:
                out.append(
                    ReconciliationDiscrepancy(
                        code="ORDER_SIZE_MISMATCH",
                        severity=DiscrepancySeverity.CRITICAL,
                        symbol=lo.symbol,
                        description=(
                            f"Order {oid} lots mismatch: local={lo.lots:.4f} "
                            f"vs broker={bo.lots:.4f}"
                        ),
                    )
                )
            if lo.status is not bo.status:
                out.append(
                    ReconciliationDiscrepancy(
                        code="ORDER_STATUS_MISMATCH",
                        severity=DiscrepancySeverity.WARNING,
                        symbol=lo.symbol,
                        description=(
                            f"Order {oid} status mismatch: local={lo.status.value} "
                            f"vs broker={bo.status.value}"
                        ),
                    )
                )

    def _compare_equity(
        self,
        local_equity_usd: float,
        broker_equity_usd: float,
        out: list[ReconciliationDiscrepancy],
    ) -> None:
        diff_usd = abs(local_equity_usd - broker_equity_usd)
        base = max(abs(broker_equity_usd), abs(local_equity_usd), 1.0)
        diff_pct = (diff_usd / base) * 100.0

        if (
            diff_usd >= self._thresholds.equity_critical_usd
            or diff_pct >= self._thresholds.equity_critical_pct
        ):
            out.append(
                ReconciliationDiscrepancy(
                    code="EQUITY_DRIFT_CRITICAL",
                    severity=DiscrepancySeverity.CRITICAL,
                    symbol="ACCOUNT",
                    description=(
                        f"Critical equity drift: local={local_equity_usd:.2f} USD vs "
                        f"broker={broker_equity_usd:.2f} USD "
                        f"(delta={diff_usd:.2f} USD / {diff_pct:.2f}%)"
                    ),
                )
            )
        elif (
            diff_usd >= self._thresholds.equity_warning_usd
            or diff_pct >= self._thresholds.equity_warning_pct
        ):
            out.append(
                ReconciliationDiscrepancy(
                    code="EQUITY_DRIFT_WARNING",
                    severity=DiscrepancySeverity.WARNING,
                    symbol="ACCOUNT",
                    description=(
                        f"Equity drift warning: local={local_equity_usd:.2f} USD vs "
                        f"broker={broker_equity_usd:.2f} USD "
                        f"(delta={diff_usd:.2f} USD / {diff_pct:.2f}%)"
                    ),
                )
            )
        elif diff_usd >= self._thresholds.equity_info_usd:
            out.append(
                ReconciliationDiscrepancy(
                    code="EQUITY_DRIFT_INFO",
                    severity=DiscrepancySeverity.INFO,
                    symbol="ACCOUNT",
                    description=(
                        f"Minor equity drift: local={local_equity_usd:.2f} USD vs "
                        f"broker={broker_equity_usd:.2f} USD (delta={diff_usd:.2f} USD)"
                    ),
                )
            )

    def _record_metrics(self, report: ReconciliationReport) -> None:
        self._metrics.inc("reconciliation.runs")
        if report.is_clean:
            self._metrics.inc("reconciliation.clean")
        for disc in report.discrepancies:
            self._metrics.inc(
                f"reconciliation.discrepancies.{disc.severity.value.lower()}"
            )

    def _dispatch_alerts(
        self,
        report: ReconciliationReport,
        action: ReconciliationAction,
        halt_reason: str | None,
    ) -> int:
        if self._alerts is None or action is ReconciliationAction.NONE:
            return 0
        severity = (
            AlertSeverity.CRITICAL
            if action is ReconciliationAction.HALT
            else AlertSeverity.WARNING
        )
        msg = (
            halt_reason
            if halt_reason is not None
            else f"Reconciliation reported {len(report.discrepancies)} discrepancy(ies)"
        )
        event = AlertEvent(
            code=f"RECONCILIATION_{action.value}",
            severity=severity,
            message=msg,
            source="apex.reconciliation",
            context={
                "discrepancy_count": len(report.discrepancies),
                "local_equity_usd": report.local_equity_usd,
                "broker_equity_usd": report.broker_equity_usd,
            },
        )
        return self._alerts.emit(event)


def _is_valid_protective_stop(stop_price: float | None) -> bool:
    """Return True only when `stop_price` is a finite, strictly positive stop."""
    if stop_price is None:
        return False
    try:
        value = float(stop_price)
    except (TypeError, ValueError):
        return False
    return math.isfinite(value) and value > 0.0


def _aggregate_positions_by_symbol(
    positions: Sequence[Position],
) -> dict[str, Position]:
    """Aggregate positions by symbol (weighted average entry if multiple strategies)."""
    grouped: dict[str, list[Position]] = {}
    for pos in positions:
        grouped.setdefault(pos.symbol, []).append(pos)

    result: dict[str, Position] = {}
    for sym, items in grouped.items():
        if len(items) == 1:
            result[sym] = items[0]
            continue
        first = items[0]
        total_lots = round(sum(p.lots for p in items), 8)
        avg_entry = (
            sum(p.entry_price * p.lots for p in items) / total_lots
            if total_lots > 0.0
            else first.entry_price
        )
        result[sym] = Position(
            position_id=f"agg-{sym}",
            strategy_id=",".join(sorted({p.strategy_id for p in items})),
            symbol=sym,
            side=first.side,
            lots=total_lots,
            entry_price=avg_entry,
            opened_at=min(p.opened_at for p in items),
            stop_price=first.stop_price,
            target_price=first.target_price,
            unrealized_pnl_usd=sum(p.unrealized_pnl_usd for p in items),
            accumulated_swap_usd=sum(p.accumulated_swap_usd for p in items),
        )
    return result
