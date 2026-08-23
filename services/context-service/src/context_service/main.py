"""Customer-360, persisted identity verification, and billing read API."""
from __future__ import annotations

import os
from typing import Annotated

from cache import get_cache
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from context_service import caller_memory, line_diagnostics
from context_service.auth_service import verify_cin_last4
from context_service.billing_repository import BillingRepository
from context_service.repositories import CrmRepository
from context_service.schemas import (
    Balance,
    CallerMemory,
    Customer360,
    DisputeListResponse,
    DuplicateReport,
    InvoiceComparisonOut,
    InvoiceListResponse,
    LineDiagnostics,
    PaymentListResponse,
    PaymentPlanListResponse,
    RechargeListResponse,
    ResolveIdentityResponse,
    VerifyIdentityRequest,
    VerifyIdentityResponse,
)
from observability_kit import configure_tracer, instrument_app
from persistence import get_session
from service_auth import require_internal_key

app = FastAPI(
    title="context-service",
    dependencies=[Depends(require_internal_key)],
)

# Correlation id on every request and log line, Prometheus metrics on /metrics, and OTel
# tracing when an OTLP endpoint is configured. One call; each layer degrades to a
# pass-through when its dependency is absent.
configure_tracer("context-service")
instrument_app(app, "context-service")
_cache = get_cache()
DbSession = Annotated[Session, Depends(get_session)]


@app.get("/health")
async def health() -> dict:
    """Liveness probe."""
    return {"status": "ok"}


@app.get(
    "/internal/context/resolve",
    response_model=ResolveIdentityResponse,
)
def resolve_identity(
    msisdn: str,
    session: DbSession,
) -> ResolveIdentityResponse:
    """Resolve trusted MSISDN to canonical customer/subscription IDs."""
    normalized = msisdn.strip()
    cache_key = f"ctx:resolve:{normalized}"

    cached = _cache.get(cache_key)
    if cached is not None:
        return ResolveIdentityResponse.model_validate_json(cached)

    resolved = CrmRepository(session).resolve_identity(normalized)
    if resolved is None:
        raise HTTPException(
            status_code=404,
            detail="no active subscription for msisdn",
        )

    customer, subscription = resolved
    response = ResolveIdentityResponse(
        customer_id=str(customer.id),
        subscription_id=str(subscription.id),
        preferred_language=customer.preferred_language,
    )
    _cache.set(
        cache_key,
        response.model_dump_json(),
        ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "300")),
    )
    return response


@app.get(
    "/context/{msisdn}",
    response_model=Customer360,
)
def get_context(
    msisdn: str,
    session: DbSession,
) -> Customer360:
    """Return Customer-360 for a trusted caller MSISDN."""
    snapshot = CrmRepository(session).build_customer360(msisdn.strip())
    if snapshot is None:
        raise HTTPException(status_code=404, detail="caller not found")
    return snapshot


@app.post(
    "/verify-identity",
    response_model=VerifyIdentityResponse,
)
def verify_identity(
    req: VerifyIdentityRequest,
    session: DbSession,
) -> VerifyIdentityResponse:
    """Persist and evaluate a customer-bound CIN verification attempt."""
    result = verify_cin_last4(
        session,
        customer_id=req.customer_id,
        call_session_id=req.call_session_id,
        answer=req.answer,
    )
    return VerifyIdentityResponse.model_validate(result)


@app.get(
    "/billing/{customer_id}/invoices",
    response_model=InvoiceListResponse,
)
def get_invoices(
    customer_id: str,
    session: DbSession,
) -> InvoiceListResponse:
    """Return customer invoices."""
    invoices = CrmRepository(session).get_invoices(customer_id)
    return InvoiceListResponse(invoices=invoices)


@app.get(
    "/balance/{customer_id}",
    response_model=Balance,
)
def get_balance(
    customer_id: str,
    session: DbSession,
) -> Balance:
    """Return prepaid balance."""
    balance = CrmRepository(session).get_balance(customer_id)
    if balance is None:
        raise HTTPException(
            status_code=404,
            detail="no balance on file",
        )
    return balance



@app.get(
    "/billing/{customer_id}/invoices/comparison",
    response_model=InvoiceComparisonOut,
)
def get_invoice_comparison(
    customer_id: str,
    session: DbSession,
) -> InvoiceComparisonOut:
    """Explain how the latest invoice moved against the previous one (UC-FAC-02).

    Returns `available=false` with a reason rather than a 404 when there is nothing to compare:
    "you only have one invoice so far" is an answer the agent can speak, an error is not.
    """
    return BillingRepository(session).invoice_comparison(customer_id)


@app.get(
    "/billing/{customer_id}/duplicates",
    response_model=DuplicateReport,
)
def get_duplicate_report(
    customer_id: str,
    session: DbSession,
) -> DuplicateReport:
    """Scan recent invoices and payments for suspected double billing (UC-FAC-03)."""
    return BillingRepository(session).duplicate_report(customer_id)


@app.get(
    "/billing/{customer_id}/payments",
    response_model=PaymentListResponse,
)
def get_payments(
    customer_id: str,
    session: DbSession,
) -> PaymentListResponse:
    """Payment history, most recent first (UC-FAC-08)."""
    return PaymentListResponse(payments=BillingRepository(session).payments(customer_id))


@app.get(
    "/billing/{customer_id}/plans",
    response_model=PaymentPlanListResponse,
)
def get_payment_plans(
    customer_id: str,
    session: DbSession,
) -> PaymentPlanListResponse:
    """Open payment plans with their dated schedule and what is still owed (UC-FAC-05)."""
    return PaymentPlanListResponse(plans=BillingRepository(session).payment_plans(customer_id))


@app.get(
    "/billing/{customer_id}/disputes",
    response_model=DisputeListResponse,
)
def get_disputes(
    customer_id: str,
    session: DbSession,
) -> DisputeListResponse:
    """The customer's billing disputes, newest first (UC-FAC-07)."""
    return DisputeListResponse(disputes=BillingRepository(session).disputes(customer_id))


@app.get(
    "/ocs/{customer_id}/recharges",
    response_model=RechargeListResponse,
)
def get_recharges(
    customer_id: str,
    session: DbSession,
) -> RechargeListResponse:
    """Top-up history including failed attempts (UC-SUP-06)."""
    return RechargeListResponse(recharges=BillingRepository(session).recharges(customer_id))


@app.get(
    "/diagnostics/{customer_id}",
    response_model=LineDiagnostics,
)
def get_line_diagnostics(
    customer_id: str,
    session: DbSession,
) -> LineDiagnostics:
    """Every account-side signal bearing on a connectivity or SIM complaint (UC-SUP-01/04).

    One request rather than six: the caller is on a voice line, and each extra round trip is
    latency they hear as silence.
    """
    report = line_diagnostics.collect(session, customer_id)
    if report is None:
        raise HTTPException(status_code=404, detail="no line for this customer")
    return report


@app.get(
    "/memory/{customer_id}",
    response_model=CallerMemory,
)
def get_caller_memory(
    customer_id: str,
    session: DbSession,
) -> CallerMemory:
    """What the platform already knows about a returning caller.

    Always 200: "this is a first-time caller" and "this customer switched memory off" are both
    answers the agent needs to behave differently on, and neither is an error.
    """
    return caller_memory.collect(session, customer_id)


def run() -> None:
    """Run context-service on port 8101."""
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8101)
