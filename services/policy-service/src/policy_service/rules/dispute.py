"""Dispute rule (UC-FAC-06): what the agent may open on the caller's behalf, and what a human owes.

A dispute costs the operator nothing to open and costs the customer nothing to file, which is
exactly why it needs a rule. Two failure modes to prevent, in opposite directions:

  * Opening nothing. If the agent can only raise a free-text ticket, the claim carries no amount
    and no reason code, and "suivi de reclamation" degrades into "statut de ticket".
  * Opening everything. An unbounded claim channel is a queue nobody can work, and a caller who
    files five disputes in a week is telling you something a sixth automatic one will not fix.

So: a coded reason and something to dispute are mandatory, the open-claim count is capped, and a
large contested amount is escalated rather than auto-filed - the same shape as the deferral rule,
where history that cannot be read is a reason to ask a human, not to guess.
"""
from __future__ import annotations

from policy_service.rules.base import AUTHORIZED, ESCALATE, REFUSED, VerdictResult

# Mirrors the `reason_code` CheckConstraint on billing.disputes. Duplicated deliberately: policy
# must refuse an unknown code BEFORE execution reaches the database, so the caller hears a reason
# instead of the agent hitting an IntegrityError and apologizing for "a technical problem".
DISPUTE_REASONS = frozenset({
    "amount_incorrect",
    "service_not_rendered",
    "double_billing",
    "unrecognized_charge",
    "payment_not_credited",
    "other",
})


def check_dispute(ctx, thresholds) -> VerdictResult | None:
    """Judge an OPEN_DISPUTE action; None if not a dispute."""
    if ctx.action_type != "OPEN_DISPUTE":
        return None

    reason = (ctx.reason_code or "").strip().lower()
    if not reason:
        return VerdictResult(REFUSED, "DSP_NO_REASON", "a dispute needs a stated reason")
    if reason not in DISPUTE_REASONS:
        return VerdictResult(
            REFUSED, "DSP_UNKNOWN_REASON", f"'{reason}' is not a recognized dispute reason"
        )

    amount = ctx.disputed_amount
    has_target = bool((ctx.invoice_number or "").strip())
    if not has_target and (amount is None or amount <= 0):
        # A claim with neither an invoice nor an amount cannot be worked by anyone.
        return VerdictResult(
            REFUSED,
            "DSP_NO_TARGET",
            "a dispute needs either an invoice reference or a contested amount",
        )
    if amount is not None and amount < 0:
        return VerdictResult(REFUSED, "DSP_INVALID_AMOUNT", "contested amount cannot be negative")

    if ctx.open_disputes is None:
        # Same doctrine as DEF_HISTORY_UNAVAILABLE: an unreadable history is a reason to ask a
        # human, never to assume the cap has not been reached.
        return VerdictResult(
            ESCALATE, "DSP_HISTORY_UNAVAILABLE", "dispute history unavailable; a human must decide"
        )
    if ctx.open_disputes >= thresholds.dispute_max_open:
        return VerdictResult(
            REFUSED,
            "DSP_CAP",
            f"{ctx.open_disputes} disputes are already open; the cap is "
            f"{thresholds.dispute_max_open}",
        )

    if amount is not None and amount > thresholds.dispute_review_threshold:
        return VerdictResult(
            ESCALATE,
            "DSP_AMOUNT_REVIEW",
            f"contested {amount:.3f} above {thresholds.dispute_review_threshold:.3f} TND; "
            "needs review",
        )

    return VerdictResult(AUTHORIZED, "DSP_OK", "dispute within policy")
