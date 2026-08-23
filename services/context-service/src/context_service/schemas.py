"""Wire DTOs for Customer-360, identity, invoices, and balances."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class Customer360(BaseModel):
    customer_id: str
    subscription_id: str | None = None
    full_name: str
    msisdn: str
    subscription_type: str
    preferred_language: str = "fr"
    is_vip: bool = False
    fraud_suspected: bool = False
    account_age_days: int = 0
    glpi_user_id: int | None = None
    open_invoice_count: int = 0
    balance_summary: str | None = None


class ResolveIdentityResponse(BaseModel):
    customer_id: str
    subscription_id: str
    preferred_language: str = "fr"


class VerifyIdentityRequest(BaseModel):
    customer_id: str
    call_session_id: str
    answer: str


class VerifyIdentityResponse(BaseModel):
    verified: bool
    status: str
    reason: str | None = None
    verification_session_id: str | None = None
    verified_customer_id: str | None = None
    verification_level: str | None = None
    verification_method: str | None = None
    verified_at: datetime | None = None
    expires_at: datetime | None = None
    attempt_count: int = 0


class Invoice(BaseModel):
    invoice_id: str
    amount: float             # the invoice total (never changes once issued)
    outstanding: float = 0.0  # what is still owed after payments (0 once settled)
    currency: str = "TND"
    due_date: str
    status: str


class InvoiceListResponse(BaseModel):
    invoices: list[Invoice]


class Balance(BaseModel):
    customer_id: str
    credit: float
    currency: str = "TND"
    data_remaining_mb: int = 0
    valid_until: str | None = None


# --- billing analysis (UC-FAC-02 / UC-FAC-03) ---
class ChargeDeltaOut(BaseModel):
    charge_type: str
    current: float
    previous: float
    delta: float
    direction: str
    is_new: bool = False


class InvoiceComparisonOut(BaseModel):
    """Why the latest invoice differs from the one before it.

    `available` is false when the customer has fewer than two invoices: there is nothing to
    compare, which is a fact worth returning rather than an empty comparison that reads as "no
    change".
    """

    available: bool = False
    reason: str | None = None
    current_invoice: str | None = None
    previous_invoice: str | None = None
    current_period: str | None = None
    previous_period: str | None = None
    current_total: float = 0.0
    previous_total: float = 0.0
    delta: float = 0.0
    delta_percent: float | None = None
    direction: str = "unchanged"
    currency: str = "TND"
    drivers: list[ChargeDeltaOut] = []
    new_charge_types: list[str] = []


class DuplicateSignalOut(BaseModel):
    kind: str
    confidence: str
    reason: str
    amount: float
    currency: str = "TND"
    references: list[str] = []


class DuplicateReport(BaseModel):
    """Suspected double billing. Graded, never asserted - a human or a dispute decides."""

    signals: list[DuplicateSignalOut] = []
    invoices_checked: int = 0
    payments_checked: int = 0


# --- payments / plans (UC-FAC-05 / UC-FAC-08) ---
class PaymentOut(BaseModel):
    reference: str
    amount: float
    currency: str = "TND"
    method: str
    status: str
    paid_at: datetime | None = None
    invoice_number: str | None = None


class PaymentListResponse(BaseModel):
    payments: list[PaymentOut] = []


class InstallmentOut(BaseModel):
    sequence: int
    due_date: str
    amount: float
    paid_amount: float = 0.0
    status: str


class PaymentPlanOut(BaseModel):
    plan_id: str
    total_amount: float
    installment_count: int
    installment_amount: float
    currency: str = "TND"
    status: str
    deferral_until: str | None = None
    installments: list[InstallmentOut] = []
    schedule_available: bool = False
    remaining_count: int = 0
    remaining_amount: float = 0.0
    next_due_date: str | None = None
    next_amount: float | None = None


class PaymentPlanListResponse(BaseModel):
    plans: list[PaymentPlanOut] = []


# --- disputes (UC-FAC-06 / UC-FAC-07) ---
class DisputeOut(BaseModel):
    reference: str
    status: str
    reason_code: str
    disputed_amount: float
    currency: str = "TND"
    invoice_number: str | None = None
    description: str | None = None
    sla_due_at: datetime | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_note: str | None = None
    ticket_id: str | None = None


class DisputeListResponse(BaseModel):
    disputes: list[DisputeOut] = []


# --- recharges (UC-SUP-06) ---
class RechargeOut(BaseModel):
    reference: str | None = None
    amount: float
    bonus_amount: float = 0.0
    currency: str = "TND"
    channel: str
    status: str
    created_at: datetime | None = None


class RechargeListResponse(BaseModel):
    recharges: list[RechargeOut] = []


# --- line diagnostics (UC-SUP-01 / UC-SUP-04) ---
class LineDiagnostics(BaseModel):
    """Every account-side signal bearing on a connectivity or SIM complaint, in one read.

    Reports facts; concludes nothing. The agent combines this with the network-side outage check
    and ranks the probable causes, because only the agent holds both halves.
    """

    customer_id: str
    subscription_id: str
    msisdn: str
    line_status: str
    plan_type: str
    plan_code: str | None = None
    roaming_enabled: bool = False
    activation_date: str | None = None
    pending_activation: bool = False
    credit: float | None = None
    credit_currency: str = "TND"
    data_remaining_mb: int | None = None
    credit_exhausted: bool = False
    data_exhausted: bool = False
    outstanding_amount: float = 0.0
    last_recharge_status: str | None = None
    last_recharge_at: datetime | None = None
    sim_order_status: str | None = None
    pending_provisioning: str | None = None


# --- cross-call memory ---
class MemoryItem(BaseModel):
    """One thing still open for this caller, in the vocabulary the caller would recognize."""

    kind: str          # ticket | dispute | payment_plan | callback
    reference: str
    summary: str
    status: str


class CallerMemory(BaseModel):
    """What the platform already knows about a returning caller.

    `available=False` with `enabled=True` means a genuine first-time caller; `enabled=False` means
    the customer switched memory off. The agent must treat those differently - the second is a
    choice to respect, not a gap to fill.

    TWO KINDS OF FIELD, AND THE DIFFERENCE MATTERS
    ----------------------------------------------
    `previous_calls`, `last_call_at`, `last_disposition` and `recent_actions` are CONVERSATION
    MEMORY: what we remember of past calls. The watermark clears them.

    `open_items` is LIVE ACCOUNT STATE: a ticket that is still open, a claim still under review, a
    callback still booked. The watermark does NOT clear those, and must not - they are the
    customer's file, not our recollection of them. A customer who asks us to forget the
    conversation has not asked us to lose their complaint, and an agent that "forgot" an open
    dispute would be broken rather than discreet.

    The portal says this in as many words next to the button, because a reset that silently did
    one and not the other would read as a bug either way round.
    """

    customer_id: str
    enabled: bool = True
    available: bool = False
    reason: str | None = None
    cleared_at: datetime | None = None
    previous_calls: int = 0
    last_call_at: datetime | None = None
    last_disposition: str | None = None
    open_items: list[MemoryItem] = []
    recent_actions: list[str] = []
