"""Multi-slot portfolio constructor producing pre-risk ``OrderIntent`` proposals.

Architectural invariant (ADR-0005):
``apex.portfolio`` proposes ``OrderIntent`` objects only. Independent risk
approval/veto belongs exclusively to ``apex.risk``.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from apex.domain import Instrument, OrderIntent, OrderType, Position, Side, Signal
from apex.observability import MetricsRegistry, get_logger
from apex.portfolio.interfaces import PortfolioAllocation, PortfolioState
from apex.selection import SelectionWeights

__all__ = [
    "EqualWeightPortfolioConstructor",
    "SkippedSignal",
    "SlotSpec",
    "default_shadow_portfolio_slots",
    "floor_to_lot_step",
    "resolve_quote_to_usd",
]

LOGGER = get_logger("apex.portfolio.constructor")


def resolve_quote_to_usd(
    quote_currency: str,
    fx_rates: Mapping[str, float],
    *,
    fallback: float = 1.0,
) -> float:
    """Return USD value of 1 unit of ``quote_currency``.

    Accepts the same key shapes used by runtime FX maps:
    - currency codes (``JPY`` -> quote-to-USD multiplier)
    - inverse USD pairs (``USDJPY`` -> ``1 / USDJPY``)
    - direct USD pairs (``JPYUSD``)
    Falls back to ``fallback`` when no usable rate is present.
    """
    quote = quote_currency.strip().upper()
    if not quote or quote == "USD":
        return 1.0
    if quote == "USC":
        return 0.01

    direct_ccy = fx_rates.get(quote)
    if direct_ccy is not None:
        rate = float(direct_ccy)
        if math.isfinite(rate) and rate > 0.0:
            return rate

    inverse_pair = f"USD{quote}"
    inverse_px = fx_rates.get(inverse_pair)
    if inverse_px is not None:
        px = float(inverse_px)
        if math.isfinite(px) and px > 0.0:
            return 1.0 / px

    direct_pair = f"{quote}USD"
    direct_px = fx_rates.get(direct_pair)
    if direct_px is not None:
        px = float(direct_px)
        if math.isfinite(px) and px > 0.0:
            return px

    return float(fallback)


def floor_to_lot_step(raw_lots: float, lot_step: float) -> float:
    """Floor ``raw_lots`` down to an integer multiple of ``lot_step``."""
    if raw_lots <= 0.0 or lot_step <= 0.0 or not math.isfinite(raw_lots):
        return 0.0
    steps = math.floor((raw_lots + 1e-12) / lot_step)
    if steps <= 0:
        return 0.0
    decimals = max(0, -math.floor(math.log10(lot_step)) + 2)
    return round(steps * lot_step, decimals)


@dataclass(frozen=True, slots=True)
class SlotSpec:
    """Static configuration for one strategy slot in the portfolio."""

    slot_id: str
    strategy_id: str
    symbol: str
    instrument: Instrument
    priority: int
    slot_risk_pct: float = 0.005
    fx_to_usd: float = 1.0
    allow_multiple_positions: bool = False
    close_on_flat_signal: bool = True
    close_on_opposite_signal: bool = True
    horizon: str = ""

    def __post_init__(self) -> None:
        if not self.slot_id or not self.strategy_id:
            msg = "slot_id and strategy_id must be non-empty"
            raise ValueError(msg)
        if not 0.0 < self.slot_risk_pct <= 0.01:
            msg = "slot_risk_pct must be in (0.0, 0.01]"
            raise ValueError(msg)
        if self.fx_to_usd <= 0.0 or not math.isfinite(self.fx_to_usd):
            msg = "fx_to_usd must be finite and positive"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SkippedSignal:
    """Audit record explaining why a signal did not produce a new-entry intent."""

    slot_id: str
    strategy_id: str
    symbol: str
    direction: int
    reason: str


def _close_intent_stop_price(
    close_side: Side, entry_price: float, pos: Position
) -> float:
    """Return a protective stop on the correct side of a closing order.

    Open-position stops sit on the opposite side of a flattening order, so
    copying them verbatim produces RiskAuthority ``INVALID_STOP`` rejections.
    """
    offset = abs(float(pos.entry_price) - float(pos.stop_price))
    if offset <= 0.0 or not math.isfinite(offset):
        offset = max(abs(entry_price) * 0.001, 1e-6)
    stop = entry_price + offset if close_side is Side.SHORT else entry_price - offset
    if stop <= 0.0 or not math.isfinite(stop):
        stop = entry_price + offset
    return stop


def _deterministic_intent_id(
    slot_id: str, symbol: str, side: Side, ts_iso: str, kind: str
) -> str:
    raw = f"{slot_id}|{symbol}|{side.value}|{ts_iso}|{kind}".encode()
    return f"int-{hashlib.sha256(raw).hexdigest()[:16]}"


def default_shadow_portfolio_slots(
    *,
    btc_instrument: Instrument,
    xau_instrument: Instrument,
    nzdjpy_instrument: Instrument,
    usdjpy_rate: float = 155.0,
) -> tuple[SlotSpec, ...]:
    """Return the 4 pre-registered ``PORTFOLIO_EQW_M6`` slots in priority order."""
    if usdjpy_rate <= 0.0:
        msg = "usdjpy_rate must be positive"
        raise ValueError(msg)
    jpy_to_usd = 1.0 / usdjpy_rate
    return (
        SlotSpec(
            slot_id="BTC_T09_H4_STOP3",
            strategy_id="BTC_T09_H4_STOP3",
            symbol="BTCUSD",
            instrument=btc_instrument,
            priority=0,
            slot_risk_pct=0.005,
            fx_to_usd=1.0,
        ),
        SlotSpec(
            slot_id="XAU_T09_H4",
            strategy_id="P1_XAUUSD_T09_H4_CENT",
            symbol="XAUUSD",
            instrument=xau_instrument,
            priority=1,
            slot_risk_pct=0.005,
            fx_to_usd=1.0,
        ),
        SlotSpec(
            slot_id="NZDJPY_SQZ_H4",
            strategy_id="P1_NZDJPY_SQZ_H4_STD",
            symbol="NZDJPY",
            instrument=nzdjpy_instrument,
            priority=2,
            slot_risk_pct=0.005,
            fx_to_usd=jpy_to_usd,
        ),
        SlotSpec(
            slot_id="BTC_ROC_EXITS_H4",
            strategy_id="P2_BTCUSD_ROC_H4_CENT",
            symbol="BTCUSD",
            instrument=btc_instrument,
            priority=3,
            slot_risk_pct=0.005,
            fx_to_usd=1.0,
        ),
    )


class EqualWeightPortfolioConstructor:
    """Constructs pre-risk ``OrderIntent`` proposals at 0.5% slot risk.

    Parity with ``apexlive.portfolio.EqualWeightPortfolioBook``:
    - Processes closes (flat / opposite signals) before new entries.
    - Orders candidate entries deterministically by ``(slot.priority, slot.slot_id)``.
    - Enforces ``max_concurrent_positions`` when slots are full.
    - Floors position size to ``instrument.lot_step`` and skips below ``min_lot``.
    - Proposes ``OrderIntent`` objects only; risk approval belongs to ``apex.risk``.
    """

    def __init__(
        self,
        slots: Sequence[SlotSpec],
        *,
        max_concurrent_positions: int = 4,
        default_entry_prices: Mapping[str, float] | None = None,
        metrics: MetricsRegistry | None = None,
        allow_opposite_symbol_positions: bool = True,
        max_positions_per_symbol: int | None = None,
        allow_min_lot_exception: bool = False,
        min_lot_exception_max_risk_pct: float = 0.035,
        min_lot_exception_max_concurrent: int = 1,
    ) -> None:
        if not slots:
            msg = "EqualWeightPortfolioConstructor requires at least one SlotSpec"
            raise ValueError(msg)
        if max_concurrent_positions <= 0:
            msg = "max_concurrent_positions must be positive"
            raise ValueError(msg)
        slot_ids = [s.slot_id for s in slots]
        if len(set(slot_ids)) != len(slot_ids):
            msg = "SlotSpec.slot_id values must be unique"
            raise ValueError(msg)
        self._slots_by_strategy: dict[str, SlotSpec] = {s.strategy_id: s for s in slots}
        self._slots_by_id: dict[str, SlotSpec] = {s.slot_id: s for s in slots}
        self._ordered_slots: tuple[SlotSpec, ...] = tuple(
            sorted(slots, key=lambda s: (s.priority, s.slot_id))
        )
        self._max_positions = int(max_concurrent_positions)
        self._default_entry_prices: dict[str, float] = dict(default_entry_prices or {})
        self._metrics = metrics
        self._allow_opposite_symbol_positions = bool(allow_opposite_symbol_positions)
        if max_positions_per_symbol is not None and max_positions_per_symbol <= 0:
            msg = "max_positions_per_symbol must be positive when provided"
            raise ValueError(msg)
        self._max_positions_per_symbol = max_positions_per_symbol
        self._allow_min_lot_exception = bool(allow_min_lot_exception)
        self._min_lot_exception_max_risk_pct = float(min_lot_exception_max_risk_pct)
        self._min_lot_exception_max_concurrent = int(min_lot_exception_max_concurrent)
        self._last_skipped: tuple[SkippedSignal, ...] = ()

    @property
    def last_skipped(self) -> tuple[SkippedSignal, ...]:
        """Return audit records for signals skipped in the most recent build call."""
        return self._last_skipped

    def update_reference_prices(self, prices: Mapping[str, float]) -> None:
        """Update cached reference entry prices used by the 3-arg Protocol call."""
        for sym, px in prices.items():
            if px <= 0.0 or not math.isfinite(px):
                msg = f"Reference price for {sym!r} must be finite and positive"
                raise ValueError(msg)
            self._default_entry_prices[sym] = float(px)

    def _resolve_slot(self, strategy_id: str) -> SlotSpec | None:
        slot = self._slots_by_strategy.get(strategy_id)
        if slot is not None:
            return slot
        return self._slots_by_id.get(strategy_id)

    def _resolve_weight(self, slot: SlotSpec, weights: SelectionWeights) -> float:
        if slot.strategy_id in weights.weights:
            return float(weights.weights[slot.strategy_id])
        if slot.slot_id in weights.weights:
            return float(weights.weights[slot.slot_id])
        return 0.0

    def build_intents(
        self,
        signals: Sequence[Signal],
        weights: SelectionWeights,
        state: PortfolioState,
        *,
        entry_prices: Mapping[str, float] | None = None,
        fx_rates: Mapping[str, float] | None = None,
        correlation_id: str = "",
        allocation_weights: Mapping[str, float] | None = None,
        base_risk_pct: float | None = None,
        slot_risk_multipliers: Mapping[str, float] | None = None,
    ) -> PortfolioAllocation:
        """Translate causal signals and selection weights into candidate intents.

        When ``allocation_weights`` is omitted, behaviour is the historical
        equal-weight path: selection weights scale ``slot.slot_risk_pct`` by
        ``n_slots``. When provided, weights are treated as risk-budget
        fractions that sum to 1 over active slots, and ``base_risk_pct`` (if
        given) replaces each slot's configured risk.
        """
        if state.equity_usd <= 0.0 or not math.isfinite(state.equity_usd):
            msg = f"PortfolioState.equity_usd must be positive, got {state.equity_usd}"
            raise ValueError(msg)
        if base_risk_pct is not None and (
            not math.isfinite(base_risk_pct) or not 0.0 < base_risk_pct <= 0.01
        ):
            msg = "base_risk_pct must be in (0.0, 0.01]"
            raise ValueError(msg)

        prices = dict(self._default_entry_prices)
        if state.mark_prices:
            prices.update(state.mark_prices)
        if entry_prices is not None:
            prices.update(entry_prices)
        fx_override = fx_rates or {}

        ts_iso = state.timestamp.isoformat()
        intents: list[OrderIntent] = []
        skipped: list[SkippedSignal] = []
        slot_weights: dict[str, float] = {}
        use_allocation = allocation_weights is not None
        for slot in self._ordered_slots:
            if allocation_weights is not None:
                allocated = allocation_weights.get(slot.slot_id)
                if allocated is None:
                    allocated = allocation_weights.get(slot.strategy_id, 0.0)
                slot_weights[slot.slot_id] = float(allocated)
            else:
                slot_weights[slot.slot_id] = self._resolve_weight(slot, weights)

        # Group signals by resolved slot, keeping the latest signal per slot.
        sig_by_slot: dict[str, Signal] = {}
        for sig in signals:
            resolved_slot = self._resolve_slot(sig.strategy_id)
            if resolved_slot is None:
                skipped.append(
                    SkippedSignal(
                        slot_id="UNKNOWN",
                        strategy_id=sig.strategy_id,
                        symbol=sig.symbol,
                        direction=sig.direction,
                        reason="unregistered_slot",
                    )
                )
                continue
            sig_by_slot[resolved_slot.slot_id] = sig

        remaining_positions: list[Position] = list(state.open_positions)

        # Pass 1: Process exits (flat or opposite direction) before entries.
        for slot in self._ordered_slots:
            exit_sig = sig_by_slot.get(slot.slot_id)
            if exit_sig is None:
                continue
            slot_open = [
                p
                for p in remaining_positions
                if p.strategy_id in (slot.strategy_id, slot.slot_id)
                and p.symbol == exit_sig.symbol
            ]
            for pos in slot_open:
                want_close = (
                    exit_sig.direction == 0 and slot.close_on_flat_signal
                ) or (
                    exit_sig.direction != 0
                    and slot.close_on_opposite_signal
                    and (
                        (pos.side is Side.LONG and exit_sig.direction < 0)
                        or (pos.side is Side.SHORT and exit_sig.direction > 0)
                    )
                )
                if want_close:
                    close_side = Side.SHORT if pos.side is Side.LONG else Side.LONG
                    px = prices.get(pos.symbol, pos.entry_price)
                    intents.append(
                        OrderIntent(
                            intent_id=_deterministic_intent_id(
                                slot.slot_id, pos.symbol, close_side, ts_iso, "close"
                            ),
                            strategy_id=slot.strategy_id,
                            symbol=pos.symbol,
                            side=close_side,
                            order_type=OrderType.MARKET,
                            lots=pos.lots,
                            entry_price=px,
                            stop_price=_close_intent_stop_price(close_side, px, pos),
                            target_price=None,
                            risk_usd=0.0,
                            created_at=state.timestamp,
                            correlation_id=correlation_id,
                            signal_id=exit_sig.signal_id,
                            portfolio_weight=slot_weights.get(slot.slot_id, 0.0),
                            reduce_position_id=pos.position_id,
                            reduce_only=True,
                            horizon=slot.horizon,
                        )
                    )
                    remaining_positions.remove(pos)

        # Pass 2: Process new entries in strict priority order.
        if use_allocation:
            n_slots = sum(
                1
                for slot in self._ordered_slots
                if slot_weights.get(slot.slot_id, 0.0) > 0.0
            )
            if n_slots <= 0:
                n_slots = 1
        else:
            n_slots = len(self._ordered_slots)
        occupied = len(remaining_positions)
        symbol_counts: dict[str, int] = {}
        symbol_sides: dict[str, set[Side]] = {}
        open_min_lot_exceptions = 0
        for pos in remaining_positions:
            sym_u = pos.symbol.upper()
            symbol_counts[sym_u] = symbol_counts.get(sym_u, 0) + 1
            symbol_sides.setdefault(sym_u, set()).add(pos.side)
            pos_slot = self._resolve_slot(pos.strategy_id)
            if pos_slot is not None and pos.lots <= pos_slot.instrument.min_lot + 1e-12:
                pos_fx = resolve_quote_to_usd(
                    pos_slot.instrument.quote_currency,
                    fx_override,
                    fallback=pos_slot.fx_to_usd,
                )
                pos_stop = abs(float(pos.entry_price) - float(pos.stop_price))
                pos_risk = (
                    pos.lots * pos_stop * pos_slot.instrument.contract_size * pos_fx
                )
                if pos_risk > state.equity_usd * 0.01:
                    open_min_lot_exceptions += 1

        for slot in self._ordered_slots:
            entry_sig = sig_by_slot.get(slot.slot_id)
            if entry_sig is None or entry_sig.direction == 0:
                continue

            w = slot_weights.get(slot.slot_id, 0.0)
            if w <= 0.0:
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "zero_selection_weight",
                    )
                )
                continue

            already_open = any(
                p.strategy_id in (slot.strategy_id, slot.slot_id)
                and p.symbol == entry_sig.symbol
                for p in remaining_positions
            )
            if already_open and not slot.allow_multiple_positions:
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "position_already_open",
                    )
                )
                continue

            if occupied >= self._max_positions:
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "max_concurrent_positions_reached",
                    )
                )
                continue

            entry_sym_u = entry_sig.symbol.upper()
            candidate_side = Side.LONG if entry_sig.direction > 0 else Side.SHORT
            opposite_side = Side.SHORT if candidate_side is Side.LONG else Side.LONG
            if (
                not self._allow_opposite_symbol_positions
                and opposite_side in symbol_sides.get(entry_sym_u, set())
            ):
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "opposite_symbol_position_blocked",
                    )
                )
                continue

            if (
                self._max_positions_per_symbol is not None
                and symbol_counts.get(entry_sym_u, 0) >= self._max_positions_per_symbol
            ):
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "max_symbol_positions_reached",
                    )
                )
                continue

            entry_px = prices.get(entry_sig.symbol)
            if entry_px is None or entry_px <= 0.0 or not math.isfinite(entry_px):
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "missing_entry_price",
                    )
                )
                continue

            if entry_sig.stop_distance is None or entry_sig.stop_distance <= 0.0:
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "missing_stop_distance",
                    )
                )
                continue

            fx = resolve_quote_to_usd(
                slot.instrument.quote_currency,
                fx_override,
                fallback=slot.fx_to_usd,
            )
            loss_per_lot_usd = (
                entry_sig.stop_distance * slot.instrument.contract_size * fx
            )
            if loss_per_lot_usd <= 0.0 or not math.isfinite(loss_per_lot_usd):
                skipped.append(
                    SkippedSignal(
                        slot.slot_id,
                        slot.strategy_id,
                        entry_sig.symbol,
                        entry_sig.direction,
                        "invalid_loss_per_lot",
                    )
                )
                continue

            # Scale slot risk by relative weight vs equal-weight (1 / n_slots).
            slot_risk = (
                float(base_risk_pct)
                if use_allocation and base_risk_pct is not None
                else slot.slot_risk_pct
            )
            weight_scale = w * float(n_slots)
            multiplier = 1.0
            if slot_risk_multipliers is not None:
                raw_mult = slot_risk_multipliers.get(slot.slot_id)
                if raw_mult is None:
                    raw_mult = slot_risk_multipliers.get(slot.strategy_id, 1.0)
                multiplier = float(raw_mult)
                if not math.isfinite(multiplier) or multiplier < 0.0:
                    multiplier = 0.0
            effective_risk_pct = min(0.01, slot_risk * weight_scale * multiplier)
            risk_budget_usd = state.equity_usd * effective_risk_pct * entry_sig.strength
            raw_lots = risk_budget_usd / loss_per_lot_usd
            lots = floor_to_lot_step(raw_lots, slot.instrument.lot_step)
            used_min_lot_exc = False
            if lots < slot.instrument.min_lot:
                min_lot_risk_usd = slot.instrument.min_lot * loss_per_lot_usd
                exc_allowed = (
                    self._allow_min_lot_exception
                    and slot.horizon.upper() != "SCALPING"
                    and self._min_lot_exception_max_concurrent >= 1
                    and open_min_lot_exceptions < self._min_lot_exception_max_concurrent
                    and min_lot_risk_usd
                    <= state.equity_usd * self._min_lot_exception_max_risk_pct
                )
                if exc_allowed:
                    lots = slot.instrument.min_lot
                    used_min_lot_exc = True
                else:
                    skipped.append(
                        SkippedSignal(
                            slot.slot_id,
                            slot.strategy_id,
                            entry_sig.symbol,
                            entry_sig.direction,
                            "below_min_lot",
                        )
                    )
                    continue

            side = candidate_side
            stop_px = (
                entry_px - entry_sig.stop_distance
                if side is Side.LONG
                else entry_px + entry_sig.stop_distance
            )
            target_px: float | None = None
            if entry_sig.target_distance is not None:
                target_px = (
                    entry_px + entry_sig.target_distance
                    if side is Side.LONG
                    else entry_px - entry_sig.target_distance
                )
            actual_risk_usd = lots * loss_per_lot_usd
            intents.append(
                OrderIntent(
                    intent_id=_deterministic_intent_id(
                        slot.slot_id, entry_sig.symbol, side, ts_iso, "open"
                    ),
                    strategy_id=slot.strategy_id,
                    symbol=entry_sig.symbol,
                    side=side,
                    order_type=OrderType.MARKET,
                    lots=lots,
                    entry_price=entry_px,
                    stop_price=stop_px,
                    target_price=target_px,
                    risk_usd=actual_risk_usd,
                    created_at=state.timestamp,
                    correlation_id=correlation_id,
                    signal_id=entry_sig.signal_id,
                    portfolio_weight=w,
                    horizon=slot.horizon,
                )
            )
            occupied += 1
            symbol_counts[entry_sym_u] = symbol_counts.get(entry_sym_u, 0) + 1
            symbol_sides.setdefault(entry_sym_u, set()).add(side)
            if used_min_lot_exc:
                open_min_lot_exceptions += 1

        self._last_skipped = tuple(skipped)
        if self._metrics is not None:
            self._metrics.inc("apex.portfolio.intents_built", float(len(intents)))
            self._metrics.inc("apex.portfolio.signals_skipped", float(len(skipped)))
        LOGGER.info(
            "Built portfolio intents",
            extra={
                "intents": len(intents),
                "skipped": len(skipped),
                "equity_usd": round(state.equity_usd, 2),
            },
        )
        return PortfolioAllocation(
            timestamp=state.timestamp,
            intents=tuple(intents),
            slot_weights=MappingProxyType(slot_weights),
        )
