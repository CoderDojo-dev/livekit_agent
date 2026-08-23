"""Account-side diagnostic signals for a connectivity or SIM complaint (UC-SUP-01, UC-SUP-04).

WHY THIS EXISTS
---------------
`diagnose_data_issue` in the agent read the prepaid balance and returned a sentence advising the
model to offer a ticket. Its own module docstring admitted it was a facade. So "my internet does
not work" produced a ticket every time, including the large fraction of cases the platform could
already have explained: an exhausted data bundle, a blocked line, a SIM replacement still in the
post, roaming switched off abroad.

None of that needed a new integration. Every signal below is a row the database already held; it
had simply never been gathered in one place and read together.

ONE ROUND TRIP, ON PURPOSE
--------------------------
The caller is on a voice line. Six separate reads would be six chances to add latency to a
silence the caller can hear, so this assembles the whole account-side picture in one request. The
network-side half (is there an outage in their area?) stays with the NMS, because that is keyed on
geography rather than on the customer, and the agent combines the two.

This module REPORTS; it does not conclude. Ranking probable causes is the agent's pure
`diagnosis` module, which is where the network half arrives.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from context_service.schemas import LineDiagnostics
from persistence.models.billing import Invoice
from persistence.models.crm import Subscription
from persistence.models.ocs import BalanceAccount, Recharge
from persistence.models.provisioning import ProvisioningRequest, SimOrder
from persistence.util import to_uuid

# A recharge older than this tells us nothing about a complaint happening now.
_RECENT_RECHARGE_DAYS = 7

# Below this, a prepaid line is out of credit for practical purposes (a few millimes buys
# nothing) and that IS the explanation for "nothing works".
_CREDIT_EXHAUSTED_BELOW = 0.100

# Below this, the data bundle is spent. Not zero: a line with 3 MB left behaves like a line with
# none, and telling the caller they still have data would be true and useless.
_DATA_EXHAUSTED_BELOW_MB = 5

_OPEN_INVOICE_STATUSES = ("issued", "overdue", "partial")
_IN_FLIGHT_SIM_STATUSES = ("requested", "shipped")


def _mb(value: float, unit: str) -> int:
    if unit == "GB":
        return int(value * 1024)
    if unit == "MB":
        return int(value)
    return 0


def collect(session: Session, customer_id: str) -> LineDiagnostics | None:
    """Gather every account-side signal bearing on a connectivity or SIM complaint."""
    cid = to_uuid(customer_id)
    if cid is None:
        return None

    subscription = session.scalar(
        select(Subscription)
        .where(Subscription.customer_id == cid, Subscription.deleted_at.is_(None))
        .order_by(Subscription.created_at.asc())
    )
    if subscription is None:
        return None

    credit, data_mb, credit_unit = None, None, "TND"
    for row in session.scalars(
        select(BalanceAccount).where(BalanceAccount.subscription_id == subscription.id)
    ):
        if row.balance_type == "main":
            credit, credit_unit = float(row.balance_value or 0), row.balance_unit
        elif row.balance_type == "data":
            data_mb = _mb(float(row.balance_value or 0), row.balance_unit)

    outstanding = sum(
        float(row.outstanding_amount or 0)
        for row in session.scalars(
            select(Invoice).where(
                Invoice.customer_id == cid, Invoice.status.in_(_OPEN_INVOICE_STATUSES)
            )
        )
    )

    since = datetime.now(UTC) - timedelta(days=_RECENT_RECHARGE_DAYS)
    last_recharge = session.scalar(
        select(Recharge)
        .where(Recharge.subscription_id == subscription.id, Recharge.created_at >= since)
        .order_by(Recharge.created_at.desc())
    )

    sim_order = session.scalar(
        select(SimOrder)
        .where(
            SimOrder.subscription_id == subscription.id,
            SimOrder.status.in_(_IN_FLIGHT_SIM_STATUSES),
        )
        .order_by(SimOrder.created_at.desc())
    )

    pending_request = session.scalar(
        select(ProvisioningRequest)
        .where(
            ProvisioningRequest.subscription_id == subscription.id,
            ProvisioningRequest.status.in_(("pending", "in_progress")),
        )
        .order_by(ProvisioningRequest.requested_at.desc())
    )

    is_prepaid = (subscription.plan_type or "").upper() == "PREPAID"
    return LineDiagnostics(
        customer_id=str(cid),
        subscription_id=str(subscription.id),
        msisdn=subscription.msisdn,
        line_status=subscription.status,
        plan_type=subscription.plan_type,
        plan_code=subscription.plan_code,
        roaming_enabled=bool(subscription.roaming_enabled),
        activation_date=(
            subscription.activation_date.isoformat() if subscription.activation_date else None
        ),
        pending_activation=subscription.status == "PENDING_ACTIVATION",
        credit=credit,
        credit_currency=credit_unit,
        data_remaining_mb=data_mb,
        # Only meaningful for a prepaid line: a postpaid line does not stop working because a
        # balance row is low, and saying it does would send the caller chasing a non-problem.
        credit_exhausted=bool(is_prepaid and credit is not None and credit < _CREDIT_EXHAUSTED_BELOW),
        data_exhausted=bool(
            is_prepaid and data_mb is not None and data_mb < _DATA_EXHAUSTED_BELOW_MB
        ),
        outstanding_amount=round(outstanding, 3),
        last_recharge_status=last_recharge.status if last_recharge is not None else None,
        last_recharge_at=last_recharge.created_at if last_recharge is not None else None,
        sim_order_status=sim_order.status if sim_order is not None else None,
        pending_provisioning=pending_request.action_type if pending_request is not None else None,
    )
