"""Billing/OCS reads that answer a *question*, not just return a table.

`CrmRepository` returns rows: invoices, a balance. That is enough for "what do I owe" and nothing
else. The cases this module serves each need rows to be joined and then reasoned over:

  * UC-FAC-02 needs two invoices AND their line items, folded by charge type.
  * UC-FAC-03 needs every claiming invoice and every settled payment, compared pairwise.
  * UC-FAC-05 needs a plan AND its dated schedule, with "what is still owed" derived.
  * UC-FAC-07 needs disputes, which have a status of their own and an SLA.
  * UC-SUP-06 needs recharge history, which nothing in the platform has ever read back.

All arithmetic lives in `billing_analysis` (pure, unit-tested). This module only fetches rows and
shapes DTOs, so the interesting logic stays testable without Postgres.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from context_service import billing_analysis as analysis
from context_service.schemas import (
    ChargeDeltaOut,
    DisputeOut,
    DuplicateReport,
    DuplicateSignalOut,
    InstallmentOut,
    InvoiceComparisonOut,
    PaymentOut,
    PaymentPlanOut,
    RechargeOut,
)
from persistence.models.billing import (
    Dispute,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentPlan,
    PaymentPlanInstallment,
)
from persistence.models.ocs import Recharge
from persistence.util import to_uuid

# A caller asking about history means recent history. These caps keep a spoken answer bounded and
# a duplicate scan from degrading into a full-table pairwise comparison on a ten-year account.
_HISTORY_LIMIT = 24
_DUPLICATE_SCAN_LIMIT = 24

_OPEN_PLAN_STATUSES = ("proposed", "active")
_UNPAID_INSTALLMENT_STATUSES = frozenset({"pending", "partial", "overdue"})


def _f(value) -> float:
    """Read a Numeric column as a float for the wire (Decimal stays internal)."""
    return float(value) if value is not None else 0.0


class BillingRepository:
    """Read-side repository for billing analysis, plans, disputes and recharges."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # --- invoices ---
    def _recent_invoices(self, customer_id, limit: int = _DUPLICATE_SCAN_LIMIT) -> list[Invoice]:
        cid = to_uuid(customer_id)
        if cid is None:
            return []
        return list(self._session.scalars(
            select(Invoice)
            .where(Invoice.customer_id == cid)
            .order_by(Invoice.issue_date.desc())
            .limit(limit)
        ))

    def _charge_lines(self, invoice: Invoice) -> list[analysis.ChargeLine]:
        rows = self._session.scalars(
            select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)
        )
        return [
            analysis.ChargeLine(
                charge_type=row.charge_type,
                description=row.description,
                amount=Decimal(str(row.amount or 0)),
            )
            for row in rows
        ]

    def invoice_comparison(self, customer_id: str) -> InvoiceComparisonOut:
        """Compare the latest invoice with the one before it (UC-FAC-02)."""
        invoices = self._recent_invoices(customer_id, limit=2)
        if not invoices:
            return InvoiceComparisonOut(available=False, reason="no_invoice")
        if len(invoices) < 2:
            # One invoice is not a trend. Saying so is the honest answer; inventing a baseline of
            # zero would report a brand-new customer as a 100% increase.
            return InvoiceComparisonOut(
                available=False,
                reason="single_invoice",
                current_invoice=invoices[0].invoice_number,
                current_total=_f(invoices[0].total_amount),
                currency=invoices[0].currency_code,
            )

        current, previous = invoices[0], invoices[1]
        result = analysis.compare_invoices(
            self._charge_lines(current),
            self._charge_lines(previous),
            current_total=Decimal(str(current.total_amount or 0)),
            previous_total=Decimal(str(previous.total_amount or 0)),
        )

        return InvoiceComparisonOut(
            available=True,
            current_invoice=current.invoice_number,
            previous_invoice=previous.invoice_number,
            current_period=f"{current.period_start} - {current.period_end}",
            previous_period=f"{previous.period_start} - {previous.period_end}",
            current_total=float(result.current_total),
            previous_total=float(result.previous_total),
            delta=float(result.delta),
            delta_percent=result.delta_percent,
            direction=result.direction,
            currency=current.currency_code,
            drivers=[
                ChargeDeltaOut(
                    charge_type=d.charge_type,
                    current=float(d.current),
                    previous=float(d.previous),
                    delta=float(d.delta),
                    direction=d.direction,
                    is_new=d.is_new,
                )
                for d in result.drivers
            ],
            new_charge_types=result.new_charge_types,
        )

    # --- duplicates ---
    def duplicate_report(self, customer_id: str) -> DuplicateReport:
        """Scan recent invoices and payments for suspected double billing (UC-FAC-03)."""
        invoices = self._recent_invoices(customer_id)
        payments = self._payment_rows(customer_id, limit=_DUPLICATE_SCAN_LIMIT)

        invoice_signals = analysis.find_duplicate_invoices([
            analysis.InvoiceRecord(
                invoice_number=inv.invoice_number,
                period_start=inv.period_start,
                period_end=inv.period_end,
                issue_date=inv.issue_date,
                total_amount=Decimal(str(inv.total_amount or 0)),
                status=inv.status,
            )
            for inv in invoices
        ])
        payment_signals = analysis.find_duplicate_payments([
            analysis.PaymentRecord(
                reference=pay.gateway_reference or str(pay.id),
                amount=Decimal(str(pay.amount or 0)),
                method=pay.method,
                paid_at=pay.paid_at,
                status=pay.status,
            )
            for pay in payments
        ])

        currency = invoices[0].currency_code if invoices else "TND"
        return DuplicateReport(
            signals=[
                DuplicateSignalOut(
                    kind=s.kind,
                    confidence=s.confidence,
                    reason=s.reason,
                    amount=float(s.amount),
                    currency=currency,
                    references=s.references,
                )
                for s in (*invoice_signals, *payment_signals)
            ],
            invoices_checked=len(invoices),
            payments_checked=len(payments),
        )

    # --- payments ---
    def _payment_rows(self, customer_id, limit: int = _HISTORY_LIMIT) -> list[Payment]:
        cid = to_uuid(customer_id)
        if cid is None:
            return []
        return list(self._session.scalars(
            select(Payment)
            .where(Payment.customer_id == cid)
            .order_by(Payment.paid_at.desc().nullslast(), Payment.created_at.desc())
            .limit(limit)
        ))

    def payments(self, customer_id: str, limit: int = _HISTORY_LIMIT) -> list[PaymentOut]:
        """Payment history, most recent first (UC-FAC-08)."""
        rows = self._payment_rows(customer_id, limit=limit)
        numbers = self._invoice_numbers({row.invoice_id for row in rows if row.invoice_id})
        return [
            PaymentOut(
                reference=row.gateway_reference or str(row.id),
                amount=_f(row.amount),
                currency=row.currency_code,
                method=row.method,
                status=row.status,
                paid_at=row.paid_at,
                invoice_number=numbers.get(row.invoice_id),
            )
            for row in rows
        ]

    def _invoice_numbers(self, invoice_ids: set) -> dict:
        """Map invoice ids to their human-facing numbers in one query."""
        if not invoice_ids:
            return {}
        rows = self._session.execute(
            select(Invoice.id, Invoice.invoice_number).where(Invoice.id.in_(invoice_ids))
        )
        return {row[0]: row[1] for row in rows}

    # --- payment plans ---
    def payment_plans(self, customer_id: str) -> list[PaymentPlanOut]:
        """Active plans with their dated schedule and what is still owed (UC-FAC-05)."""
        cid = to_uuid(customer_id)
        if cid is None:
            return []
        plans = list(self._session.scalars(
            select(PaymentPlan)
            .where(PaymentPlan.customer_id == cid, PaymentPlan.status.in_(_OPEN_PLAN_STATUSES))
            .order_by(PaymentPlan.created_at.desc())
        ))

        result: list[PaymentPlanOut] = []
        for plan in plans:
            schedule = list(self._session.scalars(
                select(PaymentPlanInstallment)
                .where(PaymentPlanInstallment.payment_plan_id == plan.id)
                .order_by(PaymentPlanInstallment.sequence)
            ))
            unpaid = [row for row in schedule if row.status in _UNPAID_INSTALLMENT_STATUSES]
            next_due = unpaid[0] if unpaid else None

            result.append(PaymentPlanOut(
                plan_id=str(plan.id),
                # A plan granted before the schedule table existed has no installment rows. That
                # is NOT the same as a plan with nothing left to pay, and conflating them would
                # tell a customer mid-plan that they owe nothing. The flag lets the reader say
                # "I can see the plan but not its schedule", which is true.
                schedule_available=bool(schedule),
                total_amount=_f(plan.total_amount),
                installment_count=plan.installment_count,
                installment_amount=_f(plan.installment_amount),
                status=plan.status,
                deferral_until=plan.deferral_until.isoformat() if plan.deferral_until else None,
                installments=[
                    InstallmentOut(
                        sequence=row.sequence,
                        due_date=row.due_date.isoformat(),
                        amount=_f(row.amount),
                        paid_amount=_f(row.paid_amount),
                        status=row.status,
                    )
                    for row in schedule
                ],
                remaining_count=len(unpaid),
                remaining_amount=round(
                    sum(_f(row.amount) - _f(row.paid_amount) for row in unpaid), 3
                ),
                next_due_date=next_due.due_date.isoformat() if next_due else None,
                next_amount=(
                    round(_f(next_due.amount) - _f(next_due.paid_amount), 3) if next_due else None
                ),
            ))
        return result

    # --- disputes ---
    def disputes(self, customer_id: str, limit: int = _HISTORY_LIMIT) -> list[DisputeOut]:
        """The customer's billing disputes, newest first (UC-FAC-07)."""
        cid = to_uuid(customer_id)
        if cid is None:
            return []
        rows = list(self._session.scalars(
            select(Dispute)
            .where(Dispute.customer_id == cid)
            .order_by(Dispute.created_at.desc())
            .limit(limit)
        ))
        numbers = self._invoice_numbers({row.invoice_id for row in rows if row.invoice_id})
        return [self._dispute_out(row, numbers.get(row.invoice_id)) for row in rows]

    def dispute_by_reference(self, customer_id: str, reference: str) -> DisputeOut | None:
        """One dispute, scoped to its owner so a reference alone can never read another account."""
        cid = to_uuid(customer_id)
        if cid is None:
            return None
        row = self._session.scalar(
            select(Dispute).where(
                Dispute.customer_id == cid, Dispute.reference == reference.strip()
            )
        )
        if row is None:
            return None
        numbers = self._invoice_numbers({row.invoice_id} if row.invoice_id else set())
        return self._dispute_out(row, numbers.get(row.invoice_id))

    @staticmethod
    def _dispute_out(row: Dispute, invoice_number: str | None) -> DisputeOut:
        return DisputeOut(
            reference=row.reference,
            status=row.status,
            reason_code=row.reason_code,
            disputed_amount=_f(row.disputed_amount),
            currency=row.currency_code,
            invoice_number=invoice_number,
            description=row.description,
            sla_due_at=row.sla_due_at,
            created_at=row.created_at,
            resolved_at=row.resolved_at,
            resolution_note=row.resolution_note,
            ticket_id=row.ticket_id,
        )

    # --- recharges ---
    def recharges(self, customer_id: str, limit: int = _HISTORY_LIMIT) -> list[RechargeOut]:
        """Top-up history (UC-SUP-06).

        `ocs.recharges` has been written by the TOP_UP projection since 0004 and read back by
        nothing, so "my recharge yesterday did not go through" had no answer. A failed row is as
        much of an answer as a completed one, so status is not filtered here.
        """
        cid = to_uuid(customer_id)
        if cid is None:
            return []
        rows = self._session.scalars(
            select(Recharge)
            .where(Recharge.customer_id == cid)
            .order_by(Recharge.created_at.desc())
            .limit(limit)
        )
        return [
            RechargeOut(
                reference=row.transaction_reference,
                amount=_f(row.amount),
                bonus_amount=_f(row.bonus_amount),
                channel=row.channel,
                status=row.status,
                created_at=row.created_at,
            )
            for row in rows
        ]
