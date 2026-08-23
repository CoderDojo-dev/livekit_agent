"""Identity-gated personal billing reads."""
from __future__ import annotations

from clients.context_client import get_context_client
from livekit.agents import RunContext, function_tool

from tools import outcomes
from tools.guarded_action import execute_guarded_action
from tools.guards import ensure_identity_verified


async def _verified_customer(context: RunContext):
    user_data = context.session.userdata
    customer = user_data.customer_context
    if customer is None:
        return None, outcomes.escalate(
            "UNKNOWN_CALLER",
            "No customer context is available.",
        )

    if not await ensure_identity_verified(context):
        return None, outcomes.escalate(
            "IDENTITY_REQUIRED",
            "Identity verification is required.",
        )

    return customer, None


@function_tool()
async def get_invoice_summary(context: RunContext) -> dict:
    """Return the verified caller's latest invoice."""
    customer, error = await _verified_customer(context)
    if error:
        return error

    invoices = await get_context_client().get_invoices(customer.customer_id)
    if not invoices:
        return {
            "outcome": "no_open_invoice",
            "message": "No invoice is currently available.",
        }

    latest = invoices[0]
    total = latest["amount"]
    # `outstanding` is what is still owed after payments; `amount` is the frozen invoice total.
    outstanding = latest.get("outstanding", total)
    currency = latest.get("currency", "TND")
    status = latest["status"]
    settled = status == "paid" or outstanding <= 0
    return {
        "outcome": "success",
        "amount_due": outstanding,
        "invoice_total": total,
        "currency": currency,
        "due_date": latest["due_date"],
        "status": status,
        "message": (
            f"Your latest invoice of {total:.3f} {currency} is fully paid; nothing is due."
            if settled else
            f"Your latest invoice is {total:.3f} {currency}, with {outstanding:.3f} {currency} "
            f"still due on {latest['due_date']}, status {status}."
        ),
    }


@function_tool()
async def get_balance_summary(context: RunContext) -> dict:
    """Return prepaid balance or postpaid outstanding invoice information."""
    customer, error = await _verified_customer(context)
    if error:
        return error

    if customer.subscription_type.upper() == "PREPAID":
        balance = await get_context_client().get_balance(customer.customer_id)
        if balance is None:
            return {
                "outcome": "no_balance_on_file",
                "message": "No prepaid balance is available.",
            }

        credit = balance["credit"]
        currency = balance.get("currency", "TND")
        data_mb = balance.get("data_remaining_mb", 0)
        return {
            "outcome": "success",
            "account_type": "prepaid",
            "credit": credit,
            "currency": currency,
            "data_remaining_mb": data_mb,
            "message": (
                f"Your prepaid credit is {credit:.3f} {currency}, "
                f"with {data_mb} MB remaining."
            ),
        }

    invoices = await get_context_client().get_invoices(customer.customer_id)
    if not invoices:
        return {
            "outcome": "success",
            "account_type": "postpaid",
            "amount_due": 0.0,
            "currency": "TND",
            "message": "Your postpaid account has no invoice on file.",
        }

    # Postpaid "balance" is what is still owed across open invoices, not the frozen total.
    outstanding = sum(
        inv.get("outstanding", inv["amount"])
        for inv in invoices
        if inv.get("status") != "paid"
    )
    latest = invoices[0]
    currency = latest.get("currency", "TND")
    return {
        "outcome": "success",
        "account_type": "postpaid",
        "amount_due": outstanding,
        "currency": currency,
        "status": latest["status"],
        "due_date": latest["due_date"],
        "message": (
            "Your postpaid account is settled; nothing is currently due."
            if outstanding <= 0 else
            f"You currently owe {outstanding:.3f} {currency}, due on {latest['due_date']}."
        ),
    }


# --- UC-FAC-02: why is my bill higher? ---
@function_tool()
async def explain_invoice_increase(context: RunContext) -> dict:
    """Explain how the caller's latest invoice differs from the previous one, and what drove it.

    Use this whenever the caller says their bill is high, higher than usual, or asks why they are
    being charged more. Do NOT use get_invoice_summary for that question: it reads one total and
    cannot explain anything.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    report = await get_context_client().get_invoice_comparison(customer.customer_id)
    if not report.get("available"):
        reason = report.get("reason")
        if reason == "single_invoice":
            return {
                "outcome": "not_comparable",
                "reason": reason,
                "message": (
                    "This is the caller's first invoice, so there is no previous period to "
                    "compare it with. Say so plainly and offer to walk through what the invoice "
                    "contains instead."
                ),
            }
        if reason == "no_invoice":
            return {
                "outcome": "no_invoice",
                "message": "There is no invoice on file for this caller.",
            }
        return {
            "outcome": "unavailable",
            "message": (
                "The comparison could not be retrieved right now. Say so honestly and offer to "
                "open a ticket or escalate; never guess at a reason for the increase."
            ),
        }

    currency = report.get("currency", "TND")
    current_total = report.get("current_total", 0.0)
    previous_total = report.get("previous_total", 0.0)
    delta = report.get("delta", 0.0)
    percent = report.get("delta_percent")
    drivers = report.get("drivers", [])

    if report.get("direction") == "unchanged" or not drivers:
        return {
            "outcome": "no_material_change",
            "current_total": current_total,
            "previous_total": previous_total,
            "currency": currency,
            "message": (
                f"The invoice is essentially unchanged: {current_total:.3f} {currency} against "
                f"{previous_total:.3f} {currency} last period. Tell the caller warmly that "
                "nothing material moved, and offer to go through the lines with them."
            ),
        }

    spoken = "; ".join(
        f"{driver['charge_type'].replace('_', ' ')} "
        f"{'+' if driver['delta'] > 0 else ''}{driver['delta']:.3f} {currency}"
        f"{' (new this period)' if driver.get('is_new') else ''}"
        for driver in drivers
    )
    percent_text = f", {percent:+.1f}%" if percent is not None else ""
    return {
        "outcome": "success",
        "direction": report.get("direction"),
        "current_total": current_total,
        "previous_total": previous_total,
        "delta": delta,
        "delta_percent": percent,
        "currency": currency,
        "drivers": drivers,
        "new_charge_types": report.get("new_charge_types", []),
        "message": (
            f"The invoice moved from {previous_total:.3f} to {current_total:.3f} {currency} "
            f"({'+' if delta > 0 else ''}{delta:.3f} {currency}{percent_text}). "
            f"What drove it: {spoken}. "
            "Explain this in plain spoken words, leading with the single biggest driver. Give "
            "amounts, never charge-type codes. Do NOT invent a cause that is not in this list; if "
            "the caller disputes a charge, offer open_billing_dispute."
        ),
    }


# --- UC-FAC-03: have I been billed twice? ---
@function_tool()
async def check_duplicate_billing(context: RunContext) -> dict:
    """Check whether the caller has been billed or charged twice for the same thing.

    Use this when the caller says they were billed twice, charged twice, or paid twice. The result
    is graded: a `certain` signal may be stated as a fact, a `likely` one must be offered as
    "let me have this checked", never asserted.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    report = await get_context_client().get_duplicate_report(customer.customer_id)
    signals = report.get("signals", [])
    invoices_checked = report.get("invoices_checked", 0)
    payments_checked = report.get("payments_checked", 0)

    if not signals:
        return {
            "outcome": "none_found",
            "invoices_checked": invoices_checked,
            "payments_checked": payments_checked,
            "message": (
                f"No duplicate was found across {invoices_checked} recent invoices and "
                f"{payments_checked} payments. Say so gently - the caller believes otherwise, so "
                "acknowledge the concern, state what was checked, and offer to open a formal "
                "dispute anyway with open_billing_dispute."
            ),
        }

    certain = [signal for signal in signals if signal.get("confidence") == "certain"]
    strongest = certain[0] if certain else signals[0]
    currency = strongest.get("currency", "TND")
    amount = strongest.get("amount", 0.0)
    described = ", ".join(strongest.get("references", []))

    if certain:
        return {
            "outcome": "duplicate_found",
            "confidence": "certain",
            "signals": signals,
            "message": (
                f"A confirmed duplicate: {described} both cover the same period for "
                f"{amount:.3f} {currency}. Tell the caller plainly that they are right, "
                "apologize, and offer to open the dispute with open_billing_dispute using "
                "reason_code 'double_billing'."
            ),
        }

    return {
        "outcome": "possible_duplicate",
        "confidence": "likely",
        "signals": signals,
        "message": (
            f"A possible duplicate: {described} for {amount:.3f} {currency}. This is NOT "
            "confirmed - say it looks like it may have been charged twice and that you will have "
            "it checked. Never state it as a fact. Offer open_billing_dispute with reason_code "
            "'double_billing'."
        ),
    }


# --- UC-FAC-08: was my payment recorded? ---
@function_tool()
async def get_payment_history(context: RunContext) -> dict:
    """Return the caller's recent payments so a missing or unrecorded one can be checked.

    Use this when the caller says they already paid, that a payment is not showing, or asks what
    they have paid recently.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    payments = await get_context_client().get_payments(customer.customer_id)
    if not payments:
        return {
            "outcome": "no_payments",
            "message": (
                "No payment is recorded on this account. Say so carefully: the caller may have "
                "paid through a channel that has not settled yet. Ask when and how they paid, "
                "then offer open_billing_dispute with reason_code 'payment_not_credited'."
            ),
        }

    recent = payments[:5]
    spoken = "; ".join(
        f"{payment['amount']:.3f} {payment.get('currency', 'TND')} by {payment['method']} on "
        f"{(payment.get('paid_at') or '')[:10]} ({payment['status']})"
        for payment in recent
    )
    return {
        "outcome": "success",
        "payments": recent,
        "message": (
            f"Recent payments: {spoken}. Read back only what the caller asks about, with dates "
            "and amounts in plain words. If the payment they describe is NOT in this list, do not "
            "argue - offer open_billing_dispute with reason_code 'payment_not_credited'."
        ),
    }


# --- UC-FAC-05: how many installments are left? ---
@function_tool()
async def get_installment_plan(context: RunContext) -> dict:
    """Return the caller's active payment plan: what is left, how much, and when the next is due.

    Use this when the caller asks about an existing installment plan or deferral - how many are
    left, when the next payment is due, how much remains.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    plans = await get_context_client().get_payment_plans(customer.customer_id)
    if not plans:
        return {
            "outcome": "no_plan",
            "message": (
                "There is no active payment plan on this account. If the caller wants one, offer "
                "request_payment_deferral."
            ),
        }

    plan = plans[0]
    currency = plan.get("currency", "TND")
    if not plan.get("schedule_available"):
        # The plan exists but its dated schedule does not (it predates the schedule table).
        # Reporting "nothing left" here would tell a caller mid-plan that they owe nothing.
        return {
            "outcome": "schedule_unavailable",
            "plan": plan,
            "message": (
                f"A payment plan of {plan['total_amount']:.3f} {currency} in "
                f"{plan['installment_count']} installments is active, but its exact due dates "
                "are not available. Give the caller the total and the number of installments, "
                "say plainly that you cannot see the individual dates, and offer to have a "
                "colleague confirm them. Do NOT say the plan is settled."
            ),
        }
    if not plan.get("remaining_count"):
        return {
            "outcome": "plan_complete",
            "plan": plan,
            "message": (
                f"The plan of {plan['total_amount']:.3f} {currency} is fully paid; nothing is "
                "left to settle. Confirm that warmly."
            ),
        }

    return {
        "outcome": "success",
        "plan": plan,
        "message": (
            f"{plan['remaining_count']} of {plan['installment_count']} installments remain, "
            f"{plan['remaining_amount']:.3f} {currency} in total. The next is "
            f"{plan['next_amount']:.3f} {currency} on {plan['next_due_date']}. "
            "Give the caller the next date and amount first - that is what they called to hear - "
            "then the remaining count if they want it."
        ),
    }


# --- UC-FAC-06 / UC-FAC-07: disputes ---
@function_tool()
async def open_billing_dispute(
    context: RunContext,
    reason_code: str,
    description: str,
    disputed_amount: float | None = None,
    invoice_number: str | None = None,
) -> dict:
    """Open a formal billing dispute on the caller's behalf.

    Use this when the caller contests a charge, an invoice or a payment and wants it reviewed.
    Prefer this over create_support_ticket for anything about money on a bill: a dispute carries
    the contested amount, a reason and a deadline, and the caller can follow it by reference.

    Args:
        reason_code: One of amount_incorrect, service_not_rendered, double_billing,
            unrecognized_charge, payment_not_credited, other. Choose from what the caller said.
        description: The caller's own account of the problem, in one or two sentences.
        disputed_amount: The contested amount in TND, when the caller names one.
        invoice_number: The invoice being contested, when there is one.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    # Policy caps how many claims may be open at once. Counting them here (rather than letting
    # policy assume) is what makes DSP_CAP enforceable; the count is stripped from the
    # idempotency fingerprint by _CONTEXTUAL_FIELDS, because it changes precisely BECAUSE the
    # first attempt succeeded.
    existing = await get_context_client().get_disputes(customer.customer_id)
    open_count = sum(
        1 for dispute in existing
        if dispute.get("status") in ("open", "under_review", "awaiting_customer")
    )

    return await execute_guarded_action(context, "OPEN_DISPUTE", {
        "reason_code": (reason_code or "").strip().lower(),
        "description": (description or "").strip()[:1000],
        "disputed_amount": disputed_amount,
        "invoice_number": (invoice_number or "").strip() or None,
        "open_disputes": open_count,
        "opened_via": "agent",
    })


@function_tool()
async def check_dispute_status(context: RunContext) -> dict:
    """Return the status of the caller's billing disputes, newest first.

    Use this when the caller asks where their complaint, claim or dispute stands. This is the
    billing-claim tracker; get_ticket_state tracks technical tickets.
    """
    customer, error = await _verified_customer(context)
    if error:
        return error

    disputes = await get_context_client().get_disputes(customer.customer_id)
    if not disputes:
        return {
            "outcome": "no_disputes",
            "message": (
                "No billing dispute is on file for this caller. If they believe they filed one, "
                "check for a technical ticket with check_customer_tickets before saying it does "
                "not exist."
            ),
        }

    latest = disputes[0]
    currency = latest.get("currency", "TND")
    status = latest["status"]
    if status.startswith("resolved") and latest.get("resolution_note"):
        closing = f" Resolution: {latest['resolution_note']}."
    elif latest.get("sla_due_at"):
        closing = f" A decision is due by {latest['sla_due_at'][:10]}."
    else:
        closing = ""

    return {
        "outcome": "success",
        "disputes": disputes,
        "message": (
            f"Latest dispute {latest['reference']}: {status.replace('_', ' ')}, "
            f"{latest['disputed_amount']:.3f} {currency}, reason "
            f"{latest['reason_code'].replace('_', ' ')}.{closing} "
            "Give the reference and the plain-language status. Never read the status code "
            "verbatim - say 'being reviewed', 'accepted', 'not upheld' as appropriate."
        ),
    }
