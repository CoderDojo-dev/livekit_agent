"""Billing schema (spec section 5): postpaid accounts, invoices, line items.

Payments / payment_plans (write paths) land with the execution-service persistence slice.
"""
from __future__ import annotations

import datetime
import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

if TYPE_CHECKING:
    from persistence.models.crm import Customer

from persistence.base import Base, SoftDelete, Timestamps, UUIDPrimaryKey


class Account(UUIDPrimaryKey, Timestamps, SoftDelete, Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("account_type IN ('postpaid','hybrid')", name="account_type"),
        CheckConstraint("billing_cycle_day BETWEEN 1 AND 28", name="cycle_day"),
        CheckConstraint("status IN ('active','dunning','suspended','closed')", name="status"),
        {"schema": "billing"},
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False, index=True
    )
    account_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'postpaid'"))
    billing_cycle_day: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_terms_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("15"))
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'TND'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))

    customer: Mapped[Customer] = relationship("Customer")
    invoices: Mapped[list[Invoice]] = relationship(back_populates="account")


class Invoice(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft','issued','paid','partial','overdue','disputed','void')", name="status"
        ),
        {"schema": "billing"},
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.accounts.id"), nullable=False, index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False, index=True
    )
    invoice_number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    period_end: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    issue_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    due_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    subtotal: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    tax_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    outstanding_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'TND'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'issued'"), index=True)

    account: Mapped[Account] = relationship(back_populates="invoices")
    customer: Mapped[Customer] = relationship("Customer")
    items: Mapped[list[InvoiceItem]] = relationship(back_populates="invoice", cascade="all, delete-orphan")


class InvoiceItem(UUIDPrimaryKey, Base):
    __tablename__ = "invoice_items"
    __table_args__ = ({"schema": "billing"},)

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    charge_type: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False, server_default=text("1"))
    unit_price: Mapped[float] = mapped_column(Numeric(12, 4), nullable=False, server_default=text("0"))
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    invoice: Mapped[Invoice] = relationship(back_populates="items")


class Payment(UUIDPrimaryKey, Timestamps, Base):
    """A payment capture (spec section 5.1). `idempotency_key` mirrors execution.action_ledger."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("method IN ('card','bank_transfer','wallet','voucher','cash')", name="method"),
        CheckConstraint("status IN ('pending','succeeded','failed','refunded')", name="status"),
        {"schema": "billing"},
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.accounts.id"), nullable=False, index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.invoices.id"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False
    )
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'TND'"))
    method: Mapped[str] = mapped_column(String(30), nullable=False)
    gateway_reference: Mapped[str | None] = mapped_column(String(120))
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    paid_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentPlan(UUIDPrimaryKey, Timestamps, Base):
    """A payment deferral / installment plan (spec section 5.1, CDC 5.3)."""

    __tablename__ = "payment_plans"
    __table_args__ = (
        CheckConstraint("installment_count BETWEEN 1 AND 12", name="installments"),
        CheckConstraint(
            "status IN ('proposed','active','completed','defaulted','cancelled')", name="status"
        ),
        {"schema": "billing"},
    )

    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.accounts.id"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False
    )
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    installment_count: Mapped[int] = mapped_column(Integer, nullable=False)
    installment_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    deferral_until: Mapped[datetime.date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    policy_verdict_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # loose ref (spec)

    installments: Mapped[list[PaymentPlanInstallment]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", order_by="PaymentPlanInstallment.sequence"
    )


class PaymentPlanInstallment(UUIDPrimaryKey, Timestamps, Base):
    """One dated echeance of a payment plan.

    `payment_plans` alone answers "how many installments and how much each"; it cannot answer
    "when is the next one and how many are left", which is the question a caller on an installment
    plan actually asks. Each row is one due date, so the schedule is data rather than arithmetic
    re-derived at read time (and re-derived differently by every reader).

    `sequence` is 1-based and unique per plan, so a re-run of the generator cannot duplicate a
    row - the same defence `payments.idempotency_key` gives the payment path.
    """

    __tablename__ = "payment_plan_installments"
    __table_args__ = (
        CheckConstraint("sequence >= 1", name="sequence_positive"),
        CheckConstraint("amount >= 0", name="amount_non_negative"),
        CheckConstraint("paid_amount >= 0", name="paid_amount_non_negative"),
        CheckConstraint(
            "status IN ('pending','paid','partial','overdue','cancelled')", name="status"
        ),
        UniqueConstraint("payment_plan_id", "sequence", name="plan_sequence"),
        {"schema": "billing"},
    )

    payment_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("billing.payment_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False, index=True
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    paid_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'TND'"))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'"), index=True
    )
    paid_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))

    plan: Mapped[PaymentPlan] = relationship(back_populates="installments")


class Dispute(UUIDPrimaryKey, Timestamps, Base):
    """A billing dispute (reclamation) as a first-class business object.

    Before this table the only recourse for "I contest this invoice" was a GLPI ticket with
    category `formal_complaint`: free text, no disputed amount, no reason code, no SLA, and no
    link back to the invoice. Ticket status then had to stand in for dispute status, which
    answers "has someone touched the ticket", not "is my money being reviewed".

    A dispute carries what a ticket cannot: the contested amount, a coded reason, an SLA due
    date, and the invoice it is about. `ticket_id` still links the GLPI ticket when one is
    raised alongside, so the operational workflow is unchanged - the dispute is the record of
    the claim, the ticket remains the record of the work.

    `invoice_prior_status` exists so resolving a dispute can restore exactly the status the
    invoice held before it was marked `disputed`. Recomputing it would be a guess; storing it
    is a fact.
    """

    __tablename__ = "disputes"
    __table_args__ = (
        CheckConstraint(
            "reason_code IN ('amount_incorrect','service_not_rendered','double_billing',"
            "'unrecognized_charge','payment_not_credited','other')",
            name="reason_code",
        ),
        CheckConstraint(
            "status IN ('open','under_review','awaiting_customer','resolved_accepted',"
            "'resolved_rejected','cancelled')",
            name="status",
        ),
        CheckConstraint("opened_via IN ('agent','advisor','portal')", name="opened_via"),
        CheckConstraint("disputed_amount >= 0", name="disputed_amount_non_negative"),
        CheckConstraint(
            "resolved_at IS NULL OR status IN "
            "('resolved_accepted','resolved_rejected','cancelled')",
            name="resolved_at_only_when_closed",
        ),
        {"schema": "billing"},
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.accounts.id"), index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("billing.invoices.id"), index=True
    )
    reference: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    reason_code: Mapped[str] = mapped_column(String(40), nullable=False)
    disputed_amount: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'TND'"))
    # Caller's own wording, PII-masked by the writer before it lands (same rule as turns.content).
    description: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'open'"), index=True
    )
    sla_due_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    resolution_note: Mapped[str | None] = mapped_column(String(1000))
    resolved_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[str | None] = mapped_column(String(120))
    invoice_prior_status: Mapped[str | None] = mapped_column(String(20))
    ticket_id: Mapped[str | None] = mapped_column(String(60), index=True)
    opened_via: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'agent'"))
    policy_verdict_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # loose ref (spec)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)


class Notification(UUIDPrimaryKey, Base):
    """Outbound customer notification log (spec section 5.2): reminder/alert/confirmation dispatch."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("channel IN ('sms','whatsapp','email')", name="channel"),
        CheckConstraint("status IN ('queued','sent','failed')", name="status"),
        CheckConstraint(
            "failure_reason IS NULL OR status = 'failed'",
            name="failure_reason_only_when_failed",
        ),
        {"schema": "billing"},
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), index=True
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    template_code: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'sent'"))
    failure_reason: Mapped[str | None] = mapped_column(String(200))
    # The provider's own id for this message (a Twilio SID, an SMTP message id).
    # It is what lets a "queued" row be resolved to its real outcome later without
    # Twilio needing to reach back in: the reconciler asks, rather than being told.
    provider_reference: Mapped[str | None] = mapped_column(String(64))
    sent_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
