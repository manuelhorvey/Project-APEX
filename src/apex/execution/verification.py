"""Cryptographic (HMAC-SHA256) verification for RiskDecision authority proofs.

Ensures the Order Management System accepts ONLY `OrderIntent` instances paired
with an approved, untampered `RiskDecision` bound to that exact intent.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

from apex.domain import OrderIntent, RiskDecision, RiskVerdict, RiskVetoError
from apex.risk import verify_decision_signature

__all__ = [
    "RiskDecisionVerifier",
    "compute_risk_decision_signature",
    "sign_risk_decision",
]


def _canonical_payload(intent: OrderIntent, decision: RiskDecision) -> bytes:
    """Build deterministic canonical bytes binding `decision` to `intent`."""
    parts = (
        f"decision_id={decision.decision_id}",
        f"intent_id={intent.intent_id}",
        f"strategy_id={intent.strategy_id}",
        f"symbol={intent.symbol}",
        f"side={intent.side.value}",
        f"order_type={intent.order_type.value}",
        f"intent_lots={intent.lots:.8f}",
        f"reduce_only={int(bool(intent.reduce_only))}",
        *(
            (f"reduce_position_id={intent.reduce_position_id}",)
            if intent.reduce_position_id
            else ()
        ),
        f"approved_lots={decision.approved_lots:.8f}",
        f"verdict={decision.verdict.value}",
        f"decided_at={decision.decided_at.astimezone(UTC).isoformat()}",
    )
    return "|".join(parts).encode("utf-8")


def compute_risk_decision_signature(
    intent: OrderIntent,
    decision: RiskDecision,
    signing_key: bytes,
) -> str:
    """Compute an HMAC-SHA256 hex digest binding `decision` to `intent`."""
    if not signing_key:
        msg = "Risk decision signing_key must be non-empty"
        raise ValueError(msg)
    mac = hmac.new(signing_key, _canonical_payload(intent, decision), hashlib.sha256)
    return mac.hexdigest()


def sign_risk_decision(
    intent: OrderIntent,
    decision: RiskDecision,
    signing_key: bytes,
) -> RiskDecision:
    """Return a copy of `decision` stamped with its HMAC-SHA256 authority signature."""
    sig = compute_risk_decision_signature(intent, decision, signing_key)
    return RiskDecision(
        decision_id=decision.decision_id,
        intent_id=decision.intent_id,
        verdict=decision.verdict,
        decided_at=decision.decided_at,
        reasons=decision.reasons,
        approved_lots=decision.approved_lots,
        authority_signature=sig,
    )


class RiskDecisionVerifier:
    """Fail-closed verifier enforcing verified risk approval on OMS submissions."""

    def __init__(
        self,
        signing_key: bytes,
        *,
        max_decision_age_seconds: float | None = 300.0,
        authority_id: str = "apex-risk-authority-v1",
    ) -> None:
        if not signing_key:
            msg = "RiskDecisionVerifier requires a non-empty signing_key"
            raise ValueError(msg)
        if max_decision_age_seconds is not None and max_decision_age_seconds <= 0:
            msg = "max_decision_age_seconds must be positive when provided"
            raise ValueError(msg)
        self._signing_key = signing_key
        self._authority_id = authority_id
        self._max_age = (
            timedelta(seconds=max_decision_age_seconds)
            if max_decision_age_seconds is not None
            else None
        )

    def sign(self, intent: OrderIntent, decision: RiskDecision) -> RiskDecision:
        """Sign `decision` for `intent` using this verifier's key."""
        return sign_risk_decision(intent, decision, self._signing_key)

    def verify(
        self,
        intent: OrderIntent,
        decision: RiskDecision,
        *,
        now: datetime | None = None,
    ) -> None:
        """Verify `decision` authorizes `intent`; raises `RiskVetoError` on failure."""
        if decision.intent_id != intent.intent_id:
            msg = (
                f"RiskDecision intent_id mismatch: decision={decision.intent_id!r} "
                f"!= intent={intent.intent_id!r}"
            )
            raise RiskVetoError(msg)

        if decision.verdict is not RiskVerdict.APPROVED or not decision.is_approved:
            reasons = (
                "; ".join(decision.reasons)
                if decision.reasons
                else decision.verdict.value
            )
            msg = f"Risk authority rejected intent {intent.intent_id!r}: {reasons}"
            raise RiskVetoError(msg)

        if (
            decision.approved_lots <= 0.0
            or decision.approved_lots > intent.lots + 1e-12
        ):
            msg = (
                f"RiskDecision approved_lots={decision.approved_lots} out of bounds "
                f"for intent lots={intent.lots}"
            )
            raise RiskVetoError(msg)

        if not decision.authority_signature:
            msg = (
                f"RiskDecision {decision.decision_id!r} missing authority_signature; "
                "OMS refuses unverified decisions"
            )
            raise RiskVetoError(msg)

        expected = compute_risk_decision_signature(intent, decision, self._signing_key)
        authority_ok = verify_decision_signature(
            decision,
            intent=intent,
            authority_id=self._authority_id,
            signing_key=self._signing_key,
        )
        intent_binding_ok = hmac.compare_digest(decision.authority_signature, expected)
        if not (authority_ok or intent_binding_ok):
            msg = (
                f"RiskDecision {decision.decision_id!r} failed HMAC-SHA256 authority "
                f"verification for intent {intent.intent_id!r} "
                f"(symbol={intent.symbol!r}, side={intent.side.value}, "
                f"lots={intent.lots:.8f}); refusing unbound or tampered approval"
            )
            raise RiskVetoError(msg)

        if self._max_age is not None:
            ref_now = now if now is not None else datetime.now(UTC)
            age = ref_now.astimezone(UTC) - decision.decided_at.astimezone(UTC)
            if age > self._max_age:
                msg = (
                    f"RiskDecision {decision.decision_id!r} is stale "
                    f"(age={age.total_seconds():.1f}s > "
                    f"{self._max_age.total_seconds():.1f}s)"
                )
                raise RiskVetoError(msg)
