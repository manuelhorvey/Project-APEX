"""Modification risk evaluation for trade-management proposals (ADR-0007).

Moved unchanged from ``apex.trade_management.protection`` so that
``apex.risk.IndependentRiskAuthority`` can own modification decisions.
``apex.trade_management.protection`` re-exports ``ModificationRiskGate`` for
existing imports.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime
from typing import Protocol

from apex.domain.trade_management import (
    BrokerSpecView,
    ManagedPosition,
    ManagementAction,
    ManagementProposal,
    ModificationDecision,
    QuoteView,
)
from apex.domain.trade_management_invariants import (
    check_broker_distance,
    is_stop_monotonic,
    normalise_partial_lots,
)
from apex.domain.types import RiskVerdict

_EPS = 1e-12

__all__ = ["ModificationRiskGate"]


class ModificationRiskGate:
    """Independent modification risk evaluator (design §5.2).

    Validates every `ManagementProposal` before execution:
    - Enforces monotonic stop (never loosens vs confirmed_stop or initial_stop).
    - Permits profit-side stops (does NOT apply entry 1:2.5 R:R rule).
    - Checks broker stops/freeze distance.
    - Rejects stale proposals and returns cached signed decisions for duplicates.
    - Always allows protective CLOSE and emergency stop replacement even when
      halted or daily loss limit is reached; blocks non-protective modifications.
    """

    def __init__(
        self,
        *,
        signing_key: bytes | None = None,
        max_proposal_age_seconds: float = 3600.0,
    ) -> None:
        if signing_key is not None and not signing_key:
            msg = "ModificationRiskGate signing_key must be non-empty"
            raise ValueError(msg)
        self._signing_key = (
            signing_key if signing_key is not None else secrets.token_bytes(32)
        )
        self._max_age = max_proposal_age_seconds
        self._cache: dict[str, ModificationDecision] = {}

    def _sign(
        self,
        decision_id: str,
        proposal_id: str,
        verdict: RiskVerdict,
        decided_at: datetime,
    ) -> str:
        msg = (
            f"{decision_id}|{proposal_id}|{verdict.value}|{decided_at.isoformat()}"
        ).encode()
        return hmac.new(self._signing_key, msg, hashlib.sha256).hexdigest()

    def verify_signature(self, decision: ModificationDecision) -> bool:
        """Verify HMAC-SHA256 authority signature on `decision`."""
        expected = self._sign(
            decision.decision_id,
            decision.proposal_id,
            decision.verdict,
            decision.decided_at,
        )
        return hmac.compare_digest(decision.authority_signature, expected)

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
        """Evaluate `proposal` and return a cryptographically signed decision."""
        if proposal.proposal_id in self._cache:
            return self._cache[proposal.proposal_id]

        decision_id = (
            "mod-"
            + hashlib.sha256(
                f"{proposal.proposal_id}|{now.isoformat()}".encode()
            ).hexdigest()[:20]
        )

        def _make(
            verdict: RiskVerdict,
            *,
            stop: float | None = None,
            target: float | None = None,
            lots: float | None = None,
            reasons: tuple[str, ...] = (),
        ) -> ModificationDecision:
            sig = self._sign(decision_id, proposal.proposal_id, verdict, now)
            dec = ModificationDecision(
                decision_id=decision_id,
                proposal_id=proposal.proposal_id,
                verdict=verdict,
                decided_at=now,
                approved_stop=stop,
                approved_target=target,
                approved_close_lots=lots,
                reasons=reasons,
                authority_signature=sig,
            )
            self._cache[proposal.proposal_id] = dec
            return dec

        age = (now - proposal.decided_at).total_seconds()
        if age > self._max_age or age < -60.0:
            return _make(RiskVerdict.REJECTED, reasons=("STALE_PROPOSAL",))

        if proposal.action is ManagementAction.CLOSE:
            return _make(
                RiskVerdict.APPROVED,
                lots=position.confirmed_lots,
                reasons=("CLOSE_APPROVED",),
            )

        if proposal.action is ManagementAction.MOVE_STOP:
            if proposal.requested_stop is None:
                return _make(RiskVerdict.REJECTED, reasons=("MISSING_STOP_PRICE",))
            if not is_stop_monotonic(position, proposal.requested_stop):
                return _make(
                    RiskVerdict.REJECTED, reasons=("STOP_LOOSENING_FORBIDDEN",)
                )
            ok, reason = check_broker_distance(
                proposal.requested_stop, position.side, quote, spec, is_stop=True
            )
            if not ok:
                return _make(RiskVerdict.REJECTED, reasons=(reason,))
            return _make(
                RiskVerdict.APPROVED,
                stop=proposal.requested_stop,
                reasons=("STOP_MODIFICATION_APPROVED",),
            )

        if halted or daily_loss_limit_reached:
            return _make(
                RiskVerdict.HALTED,
                reasons=("HALTED_OR_DAILY_LOSS_LIMIT",),
            )

        if proposal.action is ManagementAction.MOVE_TARGET:
            if proposal.requested_target is None:
                return _make(RiskVerdict.REJECTED, reasons=("MISSING_TARGET_PRICE",))
            ok, reason = check_broker_distance(
                proposal.requested_target, position.side, quote, spec, is_stop=False
            )
            if not ok:
                return _make(RiskVerdict.REJECTED, reasons=(reason,))
            return _make(
                RiskVerdict.APPROVED,
                target=proposal.requested_target,
                reasons=("TARGET_MODIFICATION_APPROVED",),
            )

        if proposal.action is ManagementAction.PARTIAL_CLOSE:
            req_lots = proposal.close_lots or 0.0
            if req_lots <= 0 or req_lots > position.confirmed_lots + _EPS:
                return _make(RiskVerdict.REJECTED, reasons=("INVALID_PARTIAL_LOTS",))
            norm_lots = normalise_partial_lots(req_lots, position.confirmed_lots, spec)
            if norm_lots <= 0:
                return _make(RiskVerdict.REJECTED, reasons=("LOT_STEP_OR_MIN_LOT",))
            return _make(
                RiskVerdict.APPROVED,
                lots=norm_lots,
                reasons=("PARTIAL_CLOSE_APPROVED",),
            )

        return _make(RiskVerdict.REJECTED, reasons=("UNSUPPORTED_ACTION",))


class ModificationRiskEvaluator(Protocol):
    """Interface used by trade-management coordinators to approve modifications.

    Implemented by ``ModificationRiskGate`` and by
    ``apex.risk.IndependentRiskAuthority`` (``verify_signature``).
    """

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
        """Return a signed decision for `proposal`."""
        ...

    def verify_signature(self, decision: ModificationDecision) -> bool:
        """Return True when `decision` carries a valid authority signature."""
        ...
