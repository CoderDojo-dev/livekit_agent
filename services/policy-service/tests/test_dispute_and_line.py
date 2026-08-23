"""Unit tests for the two rules added for UC-FAC-06 and UC-SUP-05 (offline, no DB).

Same shape as `test_policy`: the pure engine, no FastAPI, no network. What is asserted here is
mostly the refusals - a rule that only ever authorizes is a rule that is not running.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from policy_service.config import PolicyThresholds
from policy_service.engine import evaluate_action
from policy_service.schemas import PolicyContext

THRESHOLDS = PolicyThresholds(_env_file=None)
CUSTOMER = "00000000-0000-0000-0000-000000000001"


def _ctx(**over) -> PolicyContext:
    base = {
        "action_type": "OPEN_DISPUTE",
        "customer_id": CUSTOMER,
        "identity_verified": True,
        "verified_customer_id": CUSTOMER,
        "identity_expires_at": datetime.now(UTC) + timedelta(minutes=10),
        "account_age_days": 400,
    }
    base.update(over)
    return PolicyContext(**base)


def _judge(**over):
    return evaluate_action(_ctx(**over), THRESHOLDS)


# --- UC-FAC-06: opening a dispute ---
def test_clean_dispute_is_authorized() -> None:
    result = _judge(reason_code="double_billing", disputed_amount=61.4,
                    invoice_number="INV-1", open_disputes=0)
    assert result.verdict == "authorized"
    assert result.rule_id == "DSP_OK"


def test_dispute_without_a_reason_is_refused() -> None:
    result = _judge(disputed_amount=20.0, invoice_number="INV-1", open_disputes=0)
    assert (result.verdict, result.rule_id) == ("refused", "DSP_NO_REASON")


def test_dispute_with_an_unknown_reason_is_refused() -> None:
    # Refused HERE, by policy, rather than by an IntegrityError on the CheckConstraint later:
    # the caller hears a reason instead of an apology for "a technical problem".
    result = _judge(reason_code="i_just_disagree", disputed_amount=20.0, open_disputes=0)
    assert (result.verdict, result.rule_id) == ("refused", "DSP_UNKNOWN_REASON")


def test_dispute_reason_is_case_insensitive() -> None:
    result = _judge(reason_code="Double_Billing", invoice_number="INV-1", open_disputes=0)
    assert result.verdict == "authorized"


def test_dispute_with_neither_invoice_nor_amount_is_refused() -> None:
    result = _judge(reason_code="other", open_disputes=0)
    assert (result.verdict, result.rule_id) == ("refused", "DSP_NO_TARGET")


def test_dispute_on_an_invoice_needs_no_amount() -> None:
    # "This whole invoice is wrong" is a complete claim; the amount is on the invoice.
    result = _judge(reason_code="service_not_rendered", invoice_number="INV-1", open_disputes=0)
    assert result.verdict == "authorized"


def test_dispute_on_an_amount_needs_no_invoice() -> None:
    # Prepaid callers have no invoice to name.
    result = _judge(reason_code="unrecognized_charge", disputed_amount=12.0, open_disputes=0)
    assert result.verdict == "authorized"


def test_negative_contested_amount_is_refused() -> None:
    result = _judge(reason_code="other", invoice_number="INV-1",
                    disputed_amount=-5.0, open_disputes=0)
    assert (result.verdict, result.rule_id) == ("refused", "DSP_INVALID_AMOUNT")


def test_unreadable_dispute_history_escalates() -> None:
    # Same doctrine as DEF_HISTORY_UNAVAILABLE: never assume the cap has not been reached.
    result = _judge(reason_code="other", invoice_number="INV-1", open_disputes=None)
    assert (result.verdict, result.rule_id) == ("escalate", "DSP_HISTORY_UNAVAILABLE")


def test_dispute_cap_is_enforced() -> None:
    result = _judge(reason_code="other", invoice_number="INV-1",
                    open_disputes=THRESHOLDS.dispute_max_open)
    assert (result.verdict, result.rule_id) == ("refused", "DSP_CAP")


def test_large_contested_amount_escalates_instead_of_auto_filing() -> None:
    result = _judge(reason_code="amount_incorrect", invoice_number="INV-1",
                    disputed_amount=THRESHOLDS.dispute_review_threshold + 1, open_disputes=0)
    assert (result.verdict, result.rule_id) == ("escalate", "DSP_AMOUNT_REVIEW")


def test_dispute_does_not_require_a_fresh_identity_step_up() -> None:
    # OPEN_DISPUTE is deliberately outside SENSITIVE_ACTIONS: it moves no money and provisions
    # nothing, so an expired verification must not block a customer from filing a claim.
    result = _judge(
        reason_code="other",
        invoice_number="INV-1",
        open_disputes=0,
        identity_verified=False,
        verified_customer_id=None,
        identity_expires_at=None,
    )
    assert result.verdict == "authorized"


# --- UC-SUP-05: activating a line ---
def _line(**over):
    base = {"action_type": "ACTIVATE_LINE"}
    base.update(over)
    return _judge(**base)


def test_pending_line_activation_is_authorized() -> None:
    result = _line(line_status="PENDING_ACTIVATION")
    assert (result.verdict, result.rule_id) == ("authorized", "LINE_OK")


def test_line_status_is_case_insensitive() -> None:
    assert _line(line_status="pending_activation").verdict == "authorized"


def test_already_active_line_is_refused_with_a_speakable_reason() -> None:
    result = _line(line_status="ACTIVE")
    assert (result.verdict, result.rule_id) == ("refused", "LINE_ALREADY_ACTIVE")
    assert "already active" in result.justification


def test_terminated_line_cannot_be_activated() -> None:
    result = _line(line_status="TERMINATED")
    assert (result.verdict, result.rule_id) == ("refused", "LINE_TERMINATED")


def test_blocked_line_is_routed_to_the_right_remedy() -> None:
    # Activating a blocked line would bypass the reason it was blocked.
    result = _line(line_status="BLOCKED")
    assert (result.verdict, result.rule_id) == ("refused", "LINE_NOT_PENDING")


def test_suspended_line_is_routed_to_the_right_remedy() -> None:
    result = _line(line_status="SUSPENDED")
    assert (result.verdict, result.rule_id) == ("refused", "LINE_NOT_PENDING")


def test_unknown_line_status_escalates() -> None:
    result = _line(line_status=None)
    assert (result.verdict, result.rule_id) == ("escalate", "LINE_STATE_UNKNOWN")


def test_line_activation_requires_verified_identity() -> None:
    # ACTIVATE_LINE *is* sensitive: it puts a line into service in someone's name.
    result = _line(line_status="PENDING_ACTIVATION", identity_verified=False,
                   verified_customer_id=None, identity_expires_at=None)
    assert (result.verdict, result.rule_id) == ("escalate", "IDENTITY_STEP_UP")


def test_an_action_outside_the_allowlist_is_still_rejected() -> None:
    # The allowlist grew by two; it must not have become open-ended.
    result = _judge(action_type="ISSUE_CREDIT_NOTE")
    assert (result.verdict, result.rule_id) == ("escalate", "POLICY_UNKNOWN_ACTION")
