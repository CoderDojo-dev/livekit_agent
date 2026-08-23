"""Operator-side dispute management (UC-FAC-06 / UC-FAC-07).

The customer half is built: the agent can open a claim, and the portal shows it with its reason,
its contested amount and its deadline. Without this module none of that could ever be ANSWERED -
a claim would be filed into a table nobody could work, which is worse than the GLPI ticket it
replaced, because at least a ticket had a queue.

TWO THINGS THIS DOES THAT A STATUS COLUMN ALONE WOULD NOT
---------------------------------------------------------
**It restores the invoice.** Opening a claim marks the invoice `disputed`, which deliberately
takes it out of the FIFO settlement in the execution projection - money arriving must not quietly
pay down the very invoice being contested. Closing the claim has to put it back, and to the status
it actually held, which is why `invoice_prior_status` was stored at open time rather than guessed
at close time.

**It refuses to reopen.** A dispute that has been answered is a decision, and a second decision
overwriting the first with no trace is how a customer ends up with two contradictory answers and
an operator with no idea which one was sent. Terminal is terminal; the transition is rejected with
a reason rather than silently applied.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from persistence.models.billing import Dispute, Invoice
from persistence.models.crm import Customer

logger = logging.getLogger(__name__)

OPEN_STATUSES = ("open", "under_review", "awaiting_customer")
TERMINAL_STATUSES = ("resolved_accepted", "resolved_rejected", "cancelled")
ALL_STATUSES = OPEN_STATUSES + TERMINAL_STATUSES

# Same ceiling as the other admin registries so one surface cannot sweep more rows than another.
_PAGE_MAX = 50


class DisputeError(ValueError):
    """A dispute transition the workflow does not allow. Surfaced as a 400 with its reason."""


def _page(limit: int | None, offset: int | None) -> tuple[int, int]:
    size = min(max(int(limit or 25), 1), _PAGE_MAX)
    return size, max(int(offset or 0), 0)


def _row(dispute: Dispute, customer: Customer | None, invoice_number: str | None) -> dict[str, Any]:
    return {
        "reference": dispute.reference,
        "status": dispute.status,
        "reason_code": dispute.reason_code,
        "disputed_amount": float(dispute.disputed_amount or 0),
        "currency_code": dispute.currency_code,
        "description": dispute.description,
        "invoice_number": invoice_number,
        "sla_due_at": dispute.sla_due_at.isoformat() if dispute.sla_due_at else None,
        "created_at": dispute.created_at.isoformat() if dispute.created_at else None,
        "resolved_at": dispute.resolved_at.isoformat() if dispute.resolved_at else None,
        "resolved_by": dispute.resolved_by,
        "resolution_note": dispute.resolution_note,
        "opened_via": dispute.opened_via,
        "ticket_id": dispute.ticket_id,
        "customer_id": str(dispute.customer_id),
        "customer_name": (
            f"{customer.first_name} {customer.last_name}" if customer is not None else None
        ),
        "is_open": dispute.status in OPEN_STATUSES,
        # Only meaningful while the claim is open: a deadline on an answered claim is history,
        # and colouring it red would send an operator chasing work that is already done.
        "is_overdue": bool(
            dispute.status in OPEN_STATUSES
            and dispute.sla_due_at is not None
            and dispute.sla_due_at < datetime.now(UTC)
        ),
    }


def list_disputes(
    session: Session,
    *,
    status: str = "",
    search: str = "",
    limit: int | None = None,
    offset: int | None = None,
) -> dict[str, Any]:
    """Paginated dispute registry for the console.

    `status="open"` is a shortcut for the three working states rather than the literal column
    value, because "show me what still needs an answer" is the question an operator opens this
    screen to ask.
    """
    size, start = _page(limit, offset)

    conditions = []
    wanted = (status or "").strip().lower()
    if wanted == "open":
        conditions.append(Dispute.status.in_(OPEN_STATUSES))
    elif wanted == "closed":
        conditions.append(Dispute.status.in_(TERMINAL_STATUSES))
    elif wanted:
        if wanted not in ALL_STATUSES:
            raise DisputeError(f"unknown dispute status '{status}'")
        conditions.append(Dispute.status == wanted)

    needle = (search or "").strip()
    if needle:
        like = f"%{needle}%"
        conditions.append(
            or_(
                Dispute.reference.ilike(like),
                Dispute.description.ilike(like),
                Customer.first_name.ilike(like),
                Customer.last_name.ilike(like),
            )
        )

    base = (
        select(Dispute, Customer, Invoice.invoice_number)
        .join(Customer, Customer.id == Dispute.customer_id, isouter=True)
        .join(Invoice, Invoice.id == Dispute.invoice_id, isouter=True)
    )
    if conditions:
        base = base.where(*conditions)

    total = session.scalar(
        select(func.count()).select_from(base.with_only_columns(Dispute.id).subquery())
    )

    rows = session.execute(
        base.order_by(
            # Oldest open claim first: the one closest to breaching its deadline is the one an
            # operator should see at the top, which a "newest first" list would bury.
            Dispute.status.in_(TERMINAL_STATUSES),
            Dispute.sla_due_at.asc().nullslast(),
            Dispute.created_at.asc(),
        )
        .offset(start)
        .limit(size)
    ).all()

    counts = dict(
        session.execute(
            select(Dispute.status, func.count(Dispute.id)).group_by(Dispute.status)
        ).all()
    )

    return {
        "total": int(total or 0),
        "limit": size,
        "offset": start,
        "items": [_row(row[0], row[1], row[2]) for row in rows],
        "counts": {
            "open": sum(counts.get(name, 0) for name in OPEN_STATUSES),
            "closed": sum(counts.get(name, 0) for name in TERMINAL_STATUSES),
            "overdue": int(
                session.scalar(
                    select(func.count(Dispute.id)).where(
                        Dispute.status.in_(OPEN_STATUSES),
                        Dispute.sla_due_at < datetime.now(UTC),
                    )
                )
                or 0
            ),
        },
    }


def update_dispute(
    session: Session,
    reference: str,
    *,
    status: str,
    note: str | None,
    actor: str,
) -> dict[str, Any] | None:
    """Advance or close a dispute. Returns the updated row, or None if the reference is unknown.

    Closing restores the contested invoice to the status it held before the claim, from the value
    stored at open time. Recomputing it would be a guess: an invoice that was `overdue` when
    contested is still overdue if the claim is rejected, and `issued` would quietly forgive it.
    """
    wanted = (status or "").strip().lower()
    if wanted not in ALL_STATUSES:
        raise DisputeError(f"unknown dispute status '{status}'")

    dispute = session.scalar(
        select(Dispute).where(Dispute.reference == reference.strip()).with_for_update()
    )
    if dispute is None:
        return None

    if dispute.status in TERMINAL_STATUSES:
        raise DisputeError(
            f"dispute {dispute.reference} is already {dispute.status.replace('_', ' ')} "
            "and cannot be changed"
        )
    if wanted in TERMINAL_STATUSES and not (note or "").strip():
        # A decision with no reason is not an answer the customer can be given, and it is the
        # operator's own record of why they decided it.
        raise DisputeError("closing a dispute requires a resolution note")

    dispute.status = wanted
    if (note or "").strip():
        dispute.resolution_note = note.strip()[:1000]

    if wanted in TERMINAL_STATUSES:
        dispute.resolved_at = datetime.now(UTC)
        dispute.resolved_by = actor
        _restore_invoice(session, dispute)

    session.flush()
    customer = session.get(Customer, dispute.customer_id)
    invoice_number = None
    if dispute.invoice_id is not None:
        invoice_number = session.scalar(
            select(Invoice.invoice_number).where(Invoice.id == dispute.invoice_id)
        )
    return _row(dispute, customer, invoice_number)


def _restore_invoice(session: Session, dispute: Dispute) -> None:
    """Put the contested invoice back to the status it held before the claim was opened."""
    if dispute.invoice_id is None or not dispute.invoice_prior_status:
        return
    invoice = session.scalar(
        select(Invoice).where(Invoice.id == dispute.invoice_id).with_for_update()
    )
    if invoice is None:
        return
    if invoice.status != "disputed":
        # Something else moved it meanwhile - a payment settling it, most likely. That is a more
        # current fact than the status we recorded at open time, so it wins.
        logger.info(
            "invoice %s is %s, not disputed; leaving it as is", invoice.invoice_number, invoice.status
        )
        return
    invoice.status = dispute.invoice_prior_status
