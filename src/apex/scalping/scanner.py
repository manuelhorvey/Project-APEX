"""Pulse-based multi-asset market scanner, dynamic eligibility, and ranking."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

from apex.domain import AssetClass, Bar, Side
from apex.runtime.hygiene import DEFAULT_SPREAD_CAPS_POINTS, is_rollover_blackout
from apex.scalping.capital import (
    MIN_LOT_EXCEEDS_RISK,
    SymbolSizingSpec,
    size_position_from_equity,
)
from apex.scalping.costs import compute_cost_adjusted_expectancy
from apex.scalping.types import (
    MarketSnapshot,
    ScalpingOpportunity,
    ScalpingStrategyKind,
)

__all__ = [
    "DEFAULT_SCALPING_UNIVERSE",
    "EligibilityResult",
    "PulseScanResult",
    "PulseScanner",
    "ScalpingScannerConfig",
]

DEFAULT_SCALPING_UNIVERSE: Mapping[str, AssetClass] = MappingProxyType(
    {
        "EURUSD": AssetClass.FX,
        "GBPUSD": AssetClass.FX,
        "USDJPY": AssetClass.FX,
        "USDCHF": AssetClass.FX,
        "AUDUSD": AssetClass.FX,
        "NZDUSD": AssetClass.FX,
        "USDCAD": AssetClass.FX,
        "EURGBP": AssetClass.FX,
        "EURJPY": AssetClass.FX,
        "EURCHF": AssetClass.FX,
        "EURAUD": AssetClass.FX,
        "EURNZD": AssetClass.FX,
        "EURCAD": AssetClass.FX,
        "GBPJPY": AssetClass.FX,
        "GBPCHF": AssetClass.FX,
        "GBPAUD": AssetClass.FX,
        "GBPCAD": AssetClass.FX,
        "GBPNZD": AssetClass.FX,
        "AUDJPY": AssetClass.FX,
        "AUDCHF": AssetClass.FX,
        "AUDCAD": AssetClass.FX,
        "AUDNZD": AssetClass.FX,
        "NZDJPY": AssetClass.FX,
        "NZDCHF": AssetClass.FX,
        "NZDCAD": AssetClass.FX,
        "CADJPY": AssetClass.FX,
        "CADCHF": AssetClass.FX,
        "CHFJPY": AssetClass.FX,
        "XAUUSD": AssetClass.METAL,
        "XAGUSD": AssetClass.METAL,
        "USOIL": AssetClass.ENERGY,
        "UKOIL": AssetClass.ENERGY,
        "XNGUSD": AssetClass.ENERGY,
        "BTCUSD": AssetClass.CRYPTO,
        "ETHUSD": AssetClass.CRYPTO,
        "US30": AssetClass.INDEX,
        "US500": AssetClass.INDEX,
        "USTEC": AssetClass.INDEX,
        "DE30": AssetClass.INDEX,
        "UK100": AssetClass.INDEX,
        "JP225": AssetClass.INDEX,
    }
)


@dataclass(frozen=True, slots=True)
class ScalpingScannerConfig:
    """Thresholds for dynamic instrument eligibility and setup detection."""

    min_bars: int = 25
    max_feed_age_seconds: float = 30.0
    max_latency_ms: float = 500.0
    max_spread_ratio_vs_avg: float = 2.0
    max_spread_to_atr_ratio: float = 0.25
    min_atr_points: float = 5.0
    min_net_rr: float = 2.5
    stop_atr_multiple: float = 1.2
    target_rr_multiple: float = 2.8
    default_probe_lots: float = 0.01
    default_win_prob: float = 0.36
    max_cost_to_reward_ratio: float = 0.35


@dataclass(frozen=True, slots=True)
class EligibilityResult:
    """Dynamic eligibility verdict for one symbol on the current pulse."""

    symbol: str
    eligible: bool
    reasons: tuple[str, ...]
    atr: float
    regime: str


@dataclass(frozen=True, slots=True)
class PulseScanResult:
    """Output of a single pulse scan across all provided snapshots."""

    eligible_symbols: tuple[str, ...]
    ineligible_symbols: Mapping[str, tuple[str, ...]]
    regimes_by_symbol: Mapping[str, str]
    opportunities: tuple[ScalpingOpportunity, ...]


def _ema(values: Sequence[float], period: int) -> list[float]:
    alpha = 2.0 / (period + 1.0)
    out = [values[0]]
    for val in values[1:]:
        out.append(alpha * val + (1.0 - alpha) * out[-1])
    return out


def _atr(bars: Sequence[Bar], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    trs: list[float] = []
    for idx in range(1, len(bars)):
        prev_c = bars[idx - 1].close
        b = bars[idx]
        tr = max(b.high - b.low, abs(b.high - prev_c), abs(b.low - prev_c))
        trs.append(tr)
    window = trs[-period:] if len(trs) >= period else trs
    return sum(window) / len(window) if window else 0.0


def _classify_regime(bars: Sequence[Bar], atr_val: float) -> str:
    if len(bars) < 21 or atr_val <= 0.0:
        return "UNKNOWN"
    closes = [b.close for b in bars]
    ema_fast = _ema(closes, 8)[-1]
    ema_slow = _ema(closes, 21)[-1]
    trend_sep = abs(ema_fast - ema_slow) / atr_val
    recent_range = max(b.high for b in bars[-10:]) - min(b.low for b in bars[-10:])
    vol_ratio = recent_range / (atr_val * 10.0)
    if trend_sep >= 0.45:
        return "TREND_UP" if ema_fast > ema_slow else "TREND_DOWN"
    if vol_ratio >= 0.65:
        return "VOLATILE_EXPANSION"
    return "RANGE"


def _make_opp_id(symbol: str, strategy_id: str, ts_iso: str, side: Side) -> str:
    raw = f"{symbol}|{strategy_id}|{ts_iso}|{side.value}"
    return f"opp-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:14]}"


class PulseScanner:
    """Continuous pulse scanner with dynamic eligibility and opportunity ranking."""

    def __init__(self, config: ScalpingScannerConfig | None = None) -> None:
        self._cfg = config if config is not None else ScalpingScannerConfig()

    @property
    def config(self) -> ScalpingScannerConfig:
        """Return immutable scanner configuration."""
        return self._cfg

    def evaluate_eligibility(self, snap: MarketSnapshot) -> EligibilityResult:
        """Assess whether a symbol is currently eligible for scalping."""
        reasons: list[str] = []
        if len(snap.bars) < self._cfg.min_bars:
            reasons.append("INSUFFICIENT_BARS")
            return EligibilityResult(
                symbol=snap.symbol,
                eligible=False,
                reasons=tuple(reasons),
                atr=0.0,
                regime="UNKNOWN",
            )

        atr_val = _atr(snap.bars, 14)
        regime = _classify_regime(snap.bars, atr_val)

        if snap.feed_age_seconds > self._cfg.max_feed_age_seconds:
            reasons.append("STALE_FEED")
        if snap.latency_ms > self._cfg.max_latency_ms:
            reasons.append("EXCESSIVE_LATENCY")
        if snap.news_blackout:
            reasons.append("NEWS_BLACKOUT")
        if is_rollover_blackout(snap.timestamp, symbol=snap.symbol):
            reasons.append("ROLLOVER_BLACKOUT")
        spread_cap = DEFAULT_SPREAD_CAPS_POINTS.get(snap.symbol.upper())
        if spread_cap is not None and snap.spread_points > spread_cap:
            reasons.append("SPREAD_CAP_EXCEEDED")
        if (
            snap.recent_avg_spread_points > 0.0
            and snap.spread_points
            > snap.recent_avg_spread_points * self._cfg.max_spread_ratio_vs_avg
        ):
            reasons.append("SPREAD_EXPANSION")
        if atr_val <= 0.0 or (atr_val / snap.point_size) < self._cfg.min_atr_points:
            reasons.append("LOW_VOLATILITY")
        elif (snap.spread_price / atr_val) > self._cfg.max_spread_to_atr_ratio:
            reasons.append("SPREAD_TOO_WIDE_FOR_ATR")

        return EligibilityResult(
            symbol=snap.symbol,
            eligible=len(reasons) == 0,
            reasons=tuple(reasons),
            atr=atr_val,
            regime=regime,
        )

    def _detect_setups(
        self,
        snap: MarketSnapshot,
        atr_val: float,
        regime: str,
    ) -> list[tuple[ScalpingStrategyKind, Side, float, dict[str, float | str]]]:
        """Run causal scalping detectors on closed bars up to bar t."""
        bars = snap.bars
        closes = [b.close for b in bars]
        ema8 = _ema(closes, 8)
        ema21 = _ema(closes, 21)
        last = bars[-1]
        prev = bars[-2]
        body = abs(last.close - last.open)
        bar_range = max(last.high - last.low, snap.point_size)
        body_ratio = body / bar_range

        found: list[
            tuple[ScalpingStrategyKind, Side, float, dict[str, float | str]]
        ] = []

        # 1. Momentum scalp
        roc3 = (closes[-1] - closes[-4]) / atr_val
        if body_ratio >= 0.55 and abs(roc3) >= 1.1:
            side = Side.LONG if last.close > last.open and roc3 > 0 else Side.SHORT
            if (side is Side.LONG and last.close > prev.high) or (
                side is Side.SHORT and last.close < prev.low
            ):
                found.append(
                    (
                        ScalpingStrategyKind.MOMENTUM_SCALP,
                        side,
                        min(abs(roc3) / 2.5, 1.0),
                        {
                            "body_ratio": round(body_ratio, 4),
                            "roc3_atr": round(roc3, 4),
                        },
                    )
                )

        # 2. EMA pullback continuation
        if ema8[-1] > ema21[-1] and ema8[-2] > ema21[-2]:
            touched = last.low <= ema8[-1] * 1.0005
            rejected = last.close > ema8[-1] and last.close > last.open
            if touched and rejected:
                found.append(
                    (
                        ScalpingStrategyKind.EMA_PULLBACK,
                        Side.LONG,
                        min(body_ratio + 0.3, 1.0),
                        {"body_ratio": round(body_ratio, 4), "pullback": "EMA8_LONG"},
                    )
                )
        elif ema8[-1] < ema21[-1] and ema8[-2] < ema21[-2]:
            touched = last.high >= ema8[-1] * 0.9995
            rejected = last.close < ema8[-1] and last.close < last.open
            if touched and rejected:
                found.append(
                    (
                        ScalpingStrategyKind.EMA_PULLBACK,
                        Side.SHORT,
                        min(body_ratio + 0.3, 1.0),
                        {"body_ratio": round(body_ratio, 4), "pullback": "EMA8_SHORT"},
                    )
                )

        # 3. Breakout & retest of 12-bar box
        box_high = max(b.high for b in bars[-14:-2])
        box_low = min(b.low for b in bars[-14:-2])
        if (
            prev.close > box_high
            and last.low <= box_high + 0.25 * atr_val
            and last.close > box_high
        ):
            found.append(
                (
                    ScalpingStrategyKind.BREAKOUT_RETEST,
                    Side.LONG,
                    0.75,
                    {
                        "box_level": round(box_high, 6),
                        "body_ratio": round(body_ratio, 4),
                    },
                )
            )
        elif (
            prev.close < box_low
            and last.high >= box_low - 0.25 * atr_val
            and last.close < box_low
        ):
            found.append(
                (
                    ScalpingStrategyKind.BREAKOUT_RETEST,
                    Side.SHORT,
                    0.75,
                    {
                        "box_level": round(box_low, 6),
                        "body_ratio": round(body_ratio, 4),
                    },
                )
            )

        # 4. Mean-reversion scalp (RANGE regime only)
        if regime == "RANGE":
            win20 = closes[-20:]
            mean20 = sum(win20) / len(win20)
            var20 = sum((x - mean20) ** 2 for x in win20) / len(win20)
            std20 = math.sqrt(var20)
            if std20 > 0.0:
                z = (last.close - mean20) / std20
                if z <= -1.8 and last.close > last.open:
                    found.append(
                        (
                            ScalpingStrategyKind.MEAN_REVERSION_SCALP,
                            Side.LONG,
                            min(abs(z) / 3.0, 1.0),
                            {
                                "z_score": round(z, 4),
                                "body_ratio": round(body_ratio, 4),
                            },
                        )
                    )
                elif z >= 1.8 and last.close < last.open:
                    found.append(
                        (
                            ScalpingStrategyKind.MEAN_REVERSION_SCALP,
                            Side.SHORT,
                            min(abs(z) / 3.0, 1.0),
                            {
                                "z_score": round(z, 4),
                                "body_ratio": round(body_ratio, 4),
                            },
                        )
                    )

        # 5. Liquidity sweep & reclaim of 10-bar swing high/low
        swing_high = max(b.high for b in bars[-11:-1])
        swing_low = min(b.low for b in bars[-11:-1])
        if last.low < swing_low and last.close > swing_low and last.close > last.open:
            found.append(
                (
                    ScalpingStrategyKind.LIQUIDITY_SWEEP,
                    Side.LONG,
                    0.8,
                    {
                        "swept_level": round(swing_low, 6),
                        "body_ratio": round(body_ratio, 4),
                    },
                )
            )
        elif (
            last.high > swing_high
            and last.close < swing_high
            and last.close < last.open
        ):
            found.append(
                (
                    ScalpingStrategyKind.LIQUIDITY_SWEEP,
                    Side.SHORT,
                    0.8,
                    {
                        "swept_level": round(swing_high, 6),
                        "body_ratio": round(body_ratio, 4),
                    },
                )
            )

        return found

    def scan(
        self,
        snapshots: Sequence[MarketSnapshot],
        *,
        equity_usd: float | None = None,
        sizing_specs: Mapping[str, SymbolSizingSpec] | None = None,
    ) -> PulseScanResult:
        """Scan all provided snapshots, filter ineligible symbols, and rank setups."""
        eligible: list[str] = []
        ineligible: dict[str, tuple[str, ...]] = {}
        regimes: dict[str, str] = {}
        opportunities: list[ScalpingOpportunity] = []

        for snap in snapshots:
            elig = self.evaluate_eligibility(snap)
            regimes[snap.symbol] = elig.regime
            if not elig.eligible:
                ineligible[snap.symbol] = elig.reasons
                continue
            if (
                equity_usd is not None
                and sizing_specs is not None
                and snap.symbol in sizing_specs
            ):
                probe_stop = max(
                    elig.atr * self._cfg.stop_atr_multiple,
                    snap.spread_price * 4.0,
                )
                sz = size_position_from_equity(
                    equity_usd=equity_usd,
                    stop_distance=probe_stop,
                    spec=sizing_specs[snap.symbol],
                )
                if not sz.feasible:
                    ineligible[snap.symbol] = (MIN_LOT_EXCEEDS_RISK,)
                    continue
            eligible.append(snap.symbol)

            setups = self._detect_setups(snap, elig.atr, elig.regime)
            for kind, side, raw_strength, meta in setups:
                stop_dist = max(
                    elig.atr * self._cfg.stop_atr_multiple,
                    snap.spread_price * 4.0,
                )
                target_dist = stop_dist * self._cfg.target_rr_multiple
                entry = snap.ask if side is Side.LONG else snap.bid
                stop_loss = (
                    entry - stop_dist if side is Side.LONG else entry + stop_dist
                )
                take_profit = (
                    entry + target_dist if side is Side.LONG else entry - target_dist
                )

                exp = compute_cost_adjusted_expectancy(
                    stop_distance=stop_dist,
                    target_distance=target_dist,
                    spread_price=snap.spread_price,
                    point_size=snap.point_size,
                    contract_size=snap.contract_size,
                    lots=self._cfg.default_probe_lots,
                    quote_to_usd=snap.quote_to_usd,
                    commission_per_lot_usd=snap.commission_per_lot_usd,
                    expected_slippage_points=snap.expected_slippage_points,
                    win_prob_estimate=self._cfg.default_win_prob,
                    min_net_rr=self._cfg.min_net_rr,
                    max_cost_to_reward_ratio=self._cfg.max_cost_to_reward_ratio,
                )

                spread_eff = max(0.0, 1.0 - exp.cost_to_reward_ratio)
                rr_bonus = min(exp.net_rr / 4.0, 1.0)
                rank_score = round(
                    100.0 * (0.45 * spread_eff + 0.35 * raw_strength + 0.20 * rr_bonus),
                    3,
                )
                if not exp.is_positive:
                    rank_score = round(rank_score * 0.25, 3)

                strategy_id = f"SCALP_{kind.value}_{snap.timeframe.value}"
                opp = ScalpingOpportunity(
                    opportunity_id=_make_opp_id(
                        snap.symbol,
                        strategy_id,
                        snap.timestamp.isoformat(),
                        side,
                    ),
                    symbol=snap.symbol,
                    asset_class=snap.asset_class,
                    timeframe=snap.timeframe,
                    strategy_kind=kind,
                    strategy_id=strategy_id,
                    side=side,
                    entry_price=round(entry, 6),
                    stop_loss=round(stop_loss, 6),
                    take_profit=round(take_profit, 6),
                    stop_distance=round(stop_dist, 6),
                    target_distance=round(target_dist, 6),
                    atr=round(elig.atr, 6),
                    regime=elig.regime,
                    expectancy=exp,
                    rank_score=rank_score,
                    created_at=snap.timestamp,
                    metadata=MappingProxyType(meta),
                )
                opportunities.append(opp)

        opportunities.sort(key=lambda o: o.rank_score, reverse=True)
        return PulseScanResult(
            eligible_symbols=tuple(eligible),
            ineligible_symbols=MappingProxyType(ineligible),
            regimes_by_symbol=MappingProxyType(regimes),
            opportunities=tuple(opportunities),
        )
