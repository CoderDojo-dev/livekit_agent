"""business-api entrypoint (spec section 17): read-or-audited supervisor/admin endpoints.

RBAC per the section 17 matrix (conseiller / superviseur / administrateur). No endpoint mutates
the audit ledger; the integrity job only verifies it.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from audit_trail import PgAuditLedger
from business_api import advisors as advisor_repo
from business_api import availability as availability_repo
from business_api import callbacks as callback_repo
from business_api import disputes as dispute_repo
from business_api import me_reads, me_writes, onboarding, policy_view, portal_auth
from business_api.infrastructure.auth import rate_limit
from business_api.infrastructure.auth.principal import (
    Principal,
    bearer_token,
    current_client,
    current_principal,
)
from business_api.jobs.integrity import run_integrity
from business_api.jobs.retention import run_retention
from business_api.repositories import SupervisionRepository
from business_api.security import require_role
from business_api.service_health import aggregate_service_health
from observability_kit import configure_tracer, correlation_headers, instrument_app
from persistence import get_session, session_scope
from persistence.util import to_uuid

logger = logging.getLogger(__name__)

app = FastAPI(title="business-api")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5174").split(","),
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)

# Correlation id on every request and log line, Prometheus metrics on /metrics, and OTel
# tracing when an OTLP endpoint is configured. One call; each layer degrades to a
# pass-through when its dependency is absent.
configure_tracer("business-api")
instrument_app(app, "business-api")

DbSession = Annotated[Session, Depends(get_session)]
ConseillerRole = Annotated[str, Depends(require_role("conseiller"))]
SuperviseurRole = Annotated[str, Depends(require_role("superviseur"))]
AdministrateurRole = Annotated[str, Depends(require_role("administrateur"))]
CurrentPrincipal = Annotated[Principal, Depends(current_principal)]
ClientPrincipal = Annotated[Principal, Depends(current_client)]


@app.get("/health")
async def health() -> dict:
    """Liveness probe."""
    return {"status": "ok"}


# ---------------- Authentication (P0-1). One identity layer, two front ends. ----------------
class LoginPayload(BaseModel):
    """Credentials for either portal. The role comes from the account, never from the client."""

    email: str
    password: str


class SignupPayload(BaseModel):
    """A subscriber CLAIMING their existing account. It never creates telecom data."""

    msisdn: str
    cin_last4: str
    email: str
    password: str


class RegistrationPayload(BaseModel):
    """A person with NO line yet, becoming a customer.

    Only what somebody knows about themselves. The plan, the phone number, the
    starting balance and the identity verifier are all derived server-side -- see
    business_api.onboarding for why asking a new customer to choose an offer
    before they have an account is the wrong question.
    """

    first_name: str
    last_name: str
    national_id: str          # CIN, 8 digits
    contact_number: str       # a phone they can be reached on today
    city_code: str            # governorate code from GET /api/v1/reference/cities
    email: str
    password: str
    preferred_language: str = "fr"


class PasswordChangePayload(BaseModel):
    """Rotate your own password. Closes every other session."""

    current_password: str
    new_password: str


_AUTH_STATUS = {
    "invalid_credentials": 401,
    "signup_failed": 401,
    "weak_password": 400,
    "locked": 429,
    "rate_limited": 429,
}


def _client_ip(request: Request) -> str:
    """Best-effort caller address for throttling. Never used for authorisation."""
    return request.client.host if request.client else "unknown"


def _auth_http(error: portal_auth.AuthError) -> HTTPException:
    return HTTPException(
        status_code=_AUTH_STATUS.get(error.code, 401), detail=error.message
    )


@app.post("/api/v1/auth/login")
def auth_login(payload: LoginPayload, request: Request, session: DbSession) -> dict:
    """Exchange credentials for an opaque bearer token. Ungated by design.

    Audited on success with the acting account. Failed logins are deliberately NOT audited: the
    login path is rate-limited (429) and lockout-bearing already, so the ledger stays free of
    rejected-attempt noise rather than duplicating the throttling record.
    """
    bucket = f"login:{_client_ip(request)}"
    if not rate_limit.check(bucket):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    try:
        account = portal_auth.authenticate(session, payload.email, payload.password)
    except portal_auth.AuthError as error:
        raise _auth_http(error) from None

    rate_limit.reset(bucket)
    token, expires_at = portal_auth.open_session(
        session,
        account,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    PgAuditLedger(session).append(
        None, "auth_login",
        {"actor": _audit_actor(Principal(
            subject=account.email,
            kind=account.kind,
            role=account.role,
            account_id=account.id,
        ))},
        entity_reference=f"portal_accounts:{account.id}",
    )
    session.commit()
    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "email": account.email,
        "role": account.role,
        "kind": account.kind,
        "customer_id": str(account.customer_id) if account.customer_id else None,
    }


@app.get("/api/v1/reference/cities")
def reference_cities(session: DbSession) -> dict:
    """Governorates for the registration dropdown. Public: needed before any login exists."""
    return {"cities": onboarding.cities(session)}


@app.post("/api/v1/auth/register", status_code=201)
def auth_register(payload: RegistrationPayload, request: Request, session: DbSession) -> dict:
    """Create a NEW customer, their line, their starting balance and their login.

    Distinct from /auth/signup, which CLAIMS a login for a line that already
    exists. Both are public and both end with a session token, so the portal can
    sign the person straight in either way.
    """
    bucket = f"register:{_client_ip(request)}"
    if not rate_limit.check(bucket, limit=5):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    try:
        account = onboarding.register_new_client(
            session,
            first_name=payload.first_name,
            last_name=payload.last_name,
            national_id=payload.national_id,
            contact_number=payload.contact_number,
            city_code=payload.city_code,
            email=payload.email,
            password=payload.password,
            preferred_language=payload.preferred_language,
        )
    except portal_auth.AuthError as error:
        raise _auth_http(error) from None

    token, expires_at = portal_auth.open_session(
        session,
        account,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    PgAuditLedger(session).append(
        None, "auth_register",
        {"actor": _audit_actor(Principal(
            subject=account.email,
            kind=account.kind,
            role=account.role,
            account_id=account.id,
        ))},
        entity_reference=f"portal_accounts:{account.id}",
    )
    session.commit()
    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "email": account.email,
        "role": account.role,
        "kind": account.kind,
        "customer_id": str(account.customer_id) if account.customer_id else None,
    }


@app.post("/api/v1/auth/signup")
def auth_signup(payload: SignupPayload, request: Request, session: DbSession) -> dict:
    """Create a CLIENT login for an existing subscriber. Staff accounts are never self-served."""
    bucket = f"signup:{_client_ip(request)}"
    if not rate_limit.check(bucket, limit=10):
        raise HTTPException(status_code=429, detail="Too many attempts. Try again later.")
    try:
        account = portal_auth.signup_client(
            session,
            msisdn=payload.msisdn,
            cin_last4=payload.cin_last4,
            email=payload.email,
            password=payload.password,
        )
    except portal_auth.AuthError as error:
        raise _auth_http(error) from None

    token, expires_at = portal_auth.open_session(
        session,
        account,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    PgAuditLedger(session).append(
        None, "auth_signup",
        {"actor": _audit_actor(Principal(
            subject=account.email,
            kind=account.kind,
            role=account.role,
            account_id=account.id,
        ))},
        entity_reference=f"portal_accounts:{account.id}",
    )
    session.commit()
    return {
        "token": token,
        "expires_at": expires_at.isoformat(),
        "email": account.email,
        "role": account.role,
        "kind": account.kind,
        "customer_id": str(account.customer_id),
    }


@app.post("/api/v1/auth/logout")
def auth_logout(request: Request, session: DbSession, principal: CurrentPrincipal) -> dict:
    """Revoke the presented session. Idempotent."""
    token = bearer_token(request.headers.get("authorization"))
    if token:
        portal_auth.revoke_session(session, token)
    return {"signed_out": True}


@app.get("/api/v1/auth/me")
def auth_me(principal: CurrentPrincipal) -> dict:
    """Who the presented credential belongs to. The front ends use this to validate a session."""
    return {
        "subject": principal.subject,
        "kind": principal.kind,
        "role": principal.role,
        "customer_id": str(principal.customer_id) if principal.customer_id else None,
    }


@app.post("/api/v1/auth/password")
def auth_change_password(
    payload: PasswordChangePayload, session: DbSession, principal: CurrentPrincipal
) -> dict:
    """Change your own password. Machine principals have no password to change."""
    if principal.account_id is None:
        raise HTTPException(status_code=403, detail="requires a user account")
    try:
        revoked = portal_auth.change_password(
            session, principal.account_id, payload.current_password, payload.new_password
        )
    except portal_auth.AuthError as error:
        raise _auth_http(error) from None
    PgAuditLedger(session).append(
        None, "auth_password_changed",
        {"actor": _audit_actor(principal)},
        entity_reference=f"portal_accounts:{principal.account_id}",
    )
    session.commit()
    return {"changed": True, "sessions_revoked": revoked}


@app.post("/api/v1/auth/sessions/revoke-all")
def auth_revoke_all(session: DbSession, principal: CurrentPrincipal) -> dict:
    """Sign out of all devices. Backs the affordance already rendered on the portal Security page."""
    if principal.account_id is None:
        raise HTTPException(status_code=403, detail="requires a user account")
    revoked = portal_auth.revoke_all(session, principal.account_id)
    PgAuditLedger(session).append(
        None, "auth_sessions_revoked",
        {"actor": _audit_actor(principal), "sessions_revoked": revoked},
        entity_reference=f"portal_accounts:{principal.account_id}",
    )
    session.commit()
    return {"sessions_revoked": revoked}


# ---------------- Client portal reads. Scoped by the TOKEN, never by the URL. ----------------
@app.get("/api/v1/me/profile")
def me_profile(session: DbSession, principal: ClientPrincipal) -> dict:
    """The signed-in customer's own 360.

    customer_id comes from the authenticated principal, so there is no identifier in the request
    for a caller to tamper with: client A cannot address customer B's data at all.
    """
    data = SupervisionRepository(session).customer_360(str(principal.customer_id))
    if data is None:
        raise HTTPException(status_code=404, detail="customer not found")
    # VIP tiering is internal commercial segmentation (CB12 12.5.4): the shared
    # 360 builder serves it to advisors, and this customer-facing route drops it
    # before the response leaves the boundary.
    data.pop("vip", None)
    return data


@app.get("/api/v1/me/profile/detail")
def me_profile_detail(session: DbSession, principal: ClientPrincipal) -> dict:
    """Profile fields for the signed-in client's own record.

    customer_id comes from the authenticated principal, so there is no identifier in the request
    for a caller to tamper with: client A cannot address customer B's data at all. National id is
    never selected — the CIN is tokenised in audit.pii_token_map and must not reach a browser.
    """
    return SupervisionRepository(session).me_profile_detail(str(principal.customer_id))


def _client_customer_id(principal: Principal) -> UUID:
    """Narrow the principal's customer_id for the /me/* reads.

    current_client (ClientPrincipal) already refuses any principal without a
    customer_id (403), so this re-check is dead at runtime; it exists so mypy
    can prove the UUID to the read functions.
    """
    if principal.customer_id is None:
        raise HTTPException(status_code=403, detail="requires a client account")
    return principal.customer_id


class PreferredLanguagePayload(BaseModel):
    """The language the assistant should open a new conversation in."""

    language: str


class MemoryPreferencePayload(BaseModel):
    """Whether the assistant may remember previous conversations with this customer."""

    enabled: bool


@app.put("/api/v1/me/profile/language")
def me_set_preferred_language(
    payload: PreferredLanguagePayload, session: DbSession, principal: ClientPrincipal
) -> dict:
    """Set your own preferred agent language.

    customer_id comes from the authenticated principal, so there is no identifier in the request
    for a caller to tamper with: client A cannot change customer B's preference.

    This writes crm.customers.preferred_language, the column the agent worker already reads as
    the *saved preference* candidate in config/language_policy.resolve_session_language. The
    precedence there is unchanged and is not re-implemented here: an explicit in-conversation
    request still outranks this value, and this value still outranks the French default.
    """
    try:
        result = me_writes.set_preferred_language(
            session, _client_customer_id(principal), payload.language
        )
    except me_writes.UnsupportedLanguage as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="customer not found") from exc

    if result["changed"]:
        PgAuditLedger(session).append(
            None, "me_preferred_language_changed",
            {
                "actor": _audit_actor(principal),
                "previous": result["previous"],
                "language": result["preferred_language"],
            },
            entity_reference=f"customers:{_client_customer_id(principal)}",
        )
    session.commit()
    return {"preferred_language": result["preferred_language"], "changed": result["changed"]}


@app.get("/api/v1/me/memory")
def me_memory(session: DbSession, principal: ClientPrincipal) -> dict:
    """What the assistant currently remembers about your previous conversations.

    Scoped by the token like every other /me route, so there is no identifier in the request for
    a caller to tamper with.
    """
    return me_reads.memory(session, _client_customer_id(principal))


@app.put("/api/v1/me/memory")
def me_set_memory_enabled(
    payload: MemoryPreferencePayload, session: DbSession, principal: ClientPrincipal
) -> dict:
    """Turn cross-call memory on or off for your own account."""
    try:
        result = me_writes.set_memory_enabled(
            session, _client_customer_id(principal), payload.enabled
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="customer not found") from exc

    if result["changed"]:
        PgAuditLedger(session).append(
            None, "me_memory_preference_changed",
            {
                "actor": _audit_actor(principal),
                "previous": result["previous"],
                "enabled": result["memory_enabled"],
            },
            entity_reference=f"customers:{_client_customer_id(principal)}",
        )
    session.commit()
    return {"memory_enabled": result["memory_enabled"], "changed": result["changed"]}


@app.post("/api/v1/me/memory/reset")
def me_reset_memory(session: DbSession, principal: ClientPrincipal) -> dict:
    """Make the assistant start from zero on your next conversation.

    Audited like every other write, and deliberately so: a privacy action leaving no trace that it
    happened is the one kind of trace nobody benefits from losing. The entry records that the
    watermark moved, never what was behind it.
    """
    try:
        result = me_writes.clear_memory(session, _client_customer_id(principal))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="customer not found") from exc

    PgAuditLedger(session).append(
        None, "me_memory_cleared",
        {"actor": _audit_actor(principal), "cleared_at": result["cleared_at"]},
        entity_reference=f"customers:{_client_customer_id(principal)}",
    )
    session.commit()
    return {"cleared_at": result["cleared_at"], "memory_available": False}


@app.get("/api/v1/customers")
def list_customers(
    session: DbSession,
    role: ConseillerRole,
    search: str = "",
    status: str = "",
    limit: int = 25,
    offset: int = 0,
) -> dict:
    """Paginated CRM customer registry (admin dashboard lookup)."""
    return SupervisionRepository(session).customer_list(search, status, limit, offset)


@app.get("/api/v1/customers/{customer_id}/360")
def customer_360(customer_id: str, session: DbSession, role: ConseillerRole) -> dict:
    """Full Customer-360 (profile + subscriptions + open invoices + tickets)."""
    data = SupervisionRepository(session).customer_360(customer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return data


@app.get("/api/v1/customers/{customer_id}/ledger")
def customer_ledger(customer_id: str, session: DbSession, role: ConseillerRole) -> dict:
    """Payments, deferral plans and consent captures for one customer (read-only)."""
    data = SupervisionRepository(session).customer_ledger(customer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return data


@app.get("/api/v1/customers/{customer_id}/service-actions")
def customer_service_actions(customer_id: str, session: DbSession, role: ConseillerRole) -> dict:
    """Live balances, plan history and service-action projections for one customer (read-only)."""
    data = SupervisionRepository(session).customer_service_actions(customer_id)
    if data is None:
        raise HTTPException(status_code=404, detail="customer not found")
    return data


@app.get("/api/v1/tickets")
def ticket_index(session: DbSession, role: SuperviseurRole, limit: int = 50, offset: int = 0,
                 status: str | None = None, category: str | None = None,
                 priority: str | None = None, customer_id: str | None = None,
                 search: str | None = None) -> dict:
    """Supervision list over the local GLPI ticket mirror.

    GLPI stays the source of truth. This never writes: ticket mutations must go through the
    ticketing-glpi MCP server so GLPI is updated first and the mirror stays consistent.
    """
    return SupervisionRepository(session).ticket_list(
        limit=limit, offset=offset, status=status, category=category,
        priority=priority, customer_id=customer_id, search=search,
    )


@app.get("/api/v1/notifications")
def notification_index(session: DbSession, role: SuperviseurRole, limit: int = 50,
                       offset: int = 0, channel: str | None = None,
                       status: str | None = None) -> dict:
    """Outbound notification sends (billing.notifications), newest first.

    Read-only. The notification-service owns the write path; this endpoint never sends anything
    and never retries a failed send.
    """
    return SupervisionRepository(session).notification_list(
        limit=limit, offset=offset, channel=channel, status=status,
    )


@app.get("/api/v1/sessions")
def session_index(session: DbSession, role: SuperviseurRole, limit: int = 50, offset: int = 0,
                  disposition: str | None = None, customer_id: str | None = None,
                  search: str | None = None) -> dict:
    """Paginated index of call sessions (supervision list view).

    The detail endpoint below answers "what happened on this call"; this one answers
    "which calls exist", which is otherwise undiscoverable from outside the database.
    """
    return SupervisionRepository(session).session_list(
        limit=limit, offset=offset, disposition=disposition,
        customer_id=customer_id, search=search,
    )


@app.get("/api/v1/sessions/{session_id}")
def session_detail(session_id: str, session: DbSession, role: ConseillerRole) -> dict:
    """Masked transcript + sentiment timeline + disposition for a call session."""
    data = SupervisionRepository(session).session_detail(session_id)
    if data is None:
        raise HTTPException(status_code=404, detail="session not found")
    return data


@app.get("/api/v1/escalations")
def escalations(session: DbSession, role: SuperviseurRole, status: str = "open") -> dict:
    """Escalation queue with dossiers."""
    return {"escalations": SupervisionRepository(session).escalations(status)}


def _audit_actor(principal: Principal) -> dict:
    """Actor block for audit payloads. Inside the hash, so it is tamper-evident.

    Deliberately omits principal.session_id: that is the auth-session identifier and the ledger is
    append-only and immutable. Never include national_id or any other PII.
    """
    return {
        "subject": principal.subject,
        "kind": principal.kind,
        "role": principal.role,
        "account_id": str(principal.account_id) if principal.account_id else None,
    }


class EscalationClosePayload(BaseModel):
    resolution: str


@app.post("/api/v1/escalations/{escalation_id}/close")
def close_escalation(
    escalation_id: str,
    payload: EscalationClosePayload,
    role: SuperviseurRole,
    principal: CurrentPrincipal,
) -> dict:
    """Set the outcome on an open handoff (idempotent). Audited with the acting principal."""
    with session_scope() as session:
        try:
            closed = SupervisionRepository(session).close_escalation(
                escalation_id, payload.resolution
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if closed:
            PgAuditLedger(session).append(
                to_uuid(closed["session_id"]), "escalation_closed",
                {
                    "actor": _audit_actor(principal),
                    "escalation_id": closed["id"],
                    "requested_resolution": payload.resolution,
                    "resolution": closed["resolution"],
                    "target": closed["target"],
                    "trigger": closed["trigger"],
                },
                entity_reference=f"escalation_cases:{closed['id']}",
            )
    if not closed:
        raise HTTPException(status_code=404, detail="escalation not found")
    return closed


class DisputeUpdatePayload(BaseModel):
    """Advance a claim through the workflow, or close it with a decision."""

    status: str
    note: str | None = None


@app.get("/api/v1/disputes")
def list_disputes(
    session: DbSession,
    role: SuperviseurRole,
    status: str = "open",
    search: str = "",
    limit: int = 25,
    offset: int = 0,
) -> dict:
    """Billing claims registry (UC-FAC-07). Oldest deadline first, not newest claim first."""
    try:
        return dispute_repo.list_disputes(
            session, status=status, search=search, limit=limit, offset=offset
        )
    except dispute_repo.DisputeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/v1/disputes/{reference}")
def update_dispute(
    reference: str,
    payload: DisputeUpdatePayload,
    role: SuperviseurRole,
    principal: CurrentPrincipal,
) -> dict:
    """Advance or close a billing claim (UC-FAC-06). Audited with the acting principal.

    The database write is the authoritative act - it is OUR record of the decision - so it is
    committed and audited before the customer is told. The notification is a courtesy on top;
    if it fails, the decision still stands and billing.notifications records why it did not go
    out. The reverse order would let a dead SMS provider block an operator from answering a claim.
    """
    actor = _audit_actor(principal)
    actor_name = actor.get("subject") or actor.get("kind") or "operator"

    with session_scope() as session:
        try:
            updated = dispute_repo.update_dispute(
                session, reference, status=payload.status, note=payload.note, actor=actor_name
            )
        except dispute_repo.DisputeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="dispute not found")

        PgAuditLedger(session).append(
            None, "dispute_updated",
            {
                "actor": actor,
                "reference": updated["reference"],
                "status": updated["status"],
                "resolution_note": updated["resolution_note"],
                "invoice_number": updated["invoice_number"],
            },
            entity_reference=f"disputes:{updated['reference']}",
        )

    if not updated["is_open"]:
        _notify_dispute_resolved(updated)
    return updated


# Outcome wording the customer actually receives. Kept out of the notification-service catalog
# because it is the DECISION, not the template: `dispute_resolved` renders one sentence in three
# languages and this fills its one blank.
_DISPUTE_OUTCOME = {
    "resolved_accepted": {"fr": "acceptée", "ar": "مقبولة", "en": "upheld"},
    "resolved_rejected": {"fr": "non retenue", "ar": "غير مقبولة", "en": "not upheld"},
    "cancelled": {"fr": "retirée", "ar": "مسحوبة", "en": "withdrawn"},
}


def _notify_dispute_resolved(dispute: dict) -> None:
    """Tell the customer their claim was answered. Best effort: never raises into the request."""
    endpoint = os.getenv("NOTIFICATION_SERVICE_URL", "http://localhost:8106").rstrip("/")
    outcome = _DISPUTE_OUTCOME.get(dispute["status"], {})
    body = json.dumps({
        "customer_id": dispute["customer_id"],
        "channel": "sms",
        "template": "dispute_resolved",
        # No language: the notification-service resolves the customer's own preferred_language,
        # which is more current than anything this request knows.
        "language": "",
        "params": {
            "reference": dispute["reference"],
            "outcome": outcome.get("fr", dispute["status"].replace("_", " ")),
        },
    }).encode()

    headers = correlation_headers({"Content-Type": "application/json"})
    internal_key = os.getenv("INTERNAL_API_KEY", "")
    if internal_key:
        headers["X-API-Key"] = internal_key

    request = urllib.request.Request(f"{endpoint}/notify", data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
    except Exception as exc:  # a courtesy message must never fail a decision that already landed
        logger.warning("dispute %s resolved but notification failed: %s", dispute["reference"], exc)


@app.get("/api/v1/policy/verdicts")
def verdicts(session_id: str, session: DbSession, role: SuperviseurRole) -> dict:
    """All policy verdicts for a session (audit review)."""
    return {"verdicts": SupervisionRepository(session).verdicts(session_id)}


@app.get("/api/v1/decisions")
def decisions(
    session: DbSession,
    role: SuperviseurRole,
    verdict: str | None = None,
    session_id: str | None = None,
    limit: int = 100,
) -> dict:
    """Policy decisions newest-first with the actions they authorized (supervision review)."""
    return {
        "decisions": SupervisionRepository(session).decision_ledger(
            verdict=verdict, session_id=session_id, limit=limit
        )
    }


@app.get("/api/v1/actions")
def actions(session: DbSession, role: SuperviseurRole, status: str = "failed") -> dict:
    """Failed / retrying actions from the action ledger."""
    return {"actions": SupervisionRepository(session).actions(status)}


@app.get("/api/v1/kpis")
def kpis(session: DbSession, role: SuperviseurRole) -> dict:
    """Containment / escalation KPIs over the persisted conversation record."""
    return SupervisionRepository(session).kpis().__dict__


@app.get("/api/v1/system/overview")
def system_overview(session: DbSession, role: SuperviseurRole) -> dict:
    """Persisted platform totals and service catalog (not runtime health)."""
    return SupervisionRepository(session).system_overview()


@app.get("/api/v1/system/health")
async def system_health(
    response: Response,
    role: AdministrateurRole,
) -> dict:
    """Return a bounded administrator-only runtime health snapshot."""
    response.headers["Cache-Control"] = "private, no-store"
    return await aggregate_service_health()


@app.get("/api/v1/telemetry/timeline")
def telemetry_timeline(session: DbSession, role: SuperviseurRole) -> dict:
    """Time-series metrics and verdict distributions derived from persisted records."""
    return SupervisionRepository(session).telemetry_timeline()


@app.get("/api/v1/agents/activity")
def agent_activity(
    session: DbSession,
    role: SuperviseurRole,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> dict:
    """Return truthful per-persona call attribution and provider token telemetry."""
    return SupervisionRepository(session).agent_activity(days)


@app.get("/api/v1/agents/tool-usage")
def agent_tool_usage(
    session: DbSession,
    role: SuperviseurRole,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
) -> dict:
    """Per-persona function-tool usage: which tools ran, how often, how they went."""
    return SupervisionRepository(session).agent_tool_usage(days)


@app.get("/api/v1/analytics/trend")
def analytics_trend(session: DbSession, role: SuperviseurRole, days: int = 7) -> dict:
    """Windowed KPIs versus the preceding equal window, plus daily volume buckets."""
    if days < 1 or days > 90:
        raise HTTPException(status_code=400, detail="days must be between 1 and 90")
    return SupervisionRepository(session).analytics_trend(days)


@app.get("/api/v1/audit/verify")
def audit_verify(
    session: DbSession,
    role: AdministrateurRole,
    from_seq: int | None = None,
    to_seq: int | None = None,
) -> dict:
    """Run the hash-chain integrity check (whole chain; range is a later refinement)."""
    ledger = PgAuditLedger(session)
    return {"intact": ledger.verify(), "entries": ledger.count()}


@app.get("/api/v1/audit/entries")
def audit_entries(session: DbSession, role: AdministrateurRole, limit: int = 50,
                  before_seq: int | None = None, event_type: str | None = None) -> dict:
    """Browse the append-only audit ledger, newest first (read-only)."""
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 200")
    return SupervisionRepository(session).audit_entries(limit, before_seq, event_type)


@app.get("/api/v1/reference/business-rules")
def business_rules(session: DbSession, role: AdministrateurRole) -> dict:
    """List the versioned Policy rule registry with the LIVE enforced thresholds.

    The DB row supplies governance metadata; the numeric thresholds are overlaid from the same
    POLICY_* env the policy engine enforces, so the registry can never drift from what is applied.
    """
    rows = SupervisionRepository(session).business_rules()
    return {"rules": policy_view.overlay(rows)}


_TICKET_ADMIN_STATUSES = {"open", "in_progress", "pending", "resolved", "closed"}


class TicketAdminUpdatePayload(BaseModel):
    """An administrator's manual ticket change. Both fields are optional; at least one is required."""

    status: str | None = None
    # The note the voice agent will read back to the caller. "" clears an existing note.
    note: str | None = Field(default=None, max_length=2000)


def _ticketing_admin_url(ticket_id: str) -> str:
    """Internal route on the ticketing-glpi MCP server (see its server.py).

    Derived from TICKETING_MCP_URL so there is one place that knows where ticketing lives; the
    MCP transport path (/mcp) is swapped for the internal REST path.
    """
    base = os.getenv("TICKETING_MCP_URL", "http://localhost:8202/mcp")
    root = base[: -len("/mcp")] if base.endswith("/mcp") else base.rstrip("/")
    return f"{root}/internal/tickets/{ticket_id}/admin-update"


@app.patch("/api/v1/tickets/{ticket_id}")
def admin_update_ticket(
    ticket_id: str,
    payload: TicketAdminUpdatePayload,
    role: SuperviseurRole,
    principal: CurrentPrincipal,
) -> dict:
    """Move a ticket's state by hand and leave a note the agent can read to the customer.

    The change is applied by ticketing-glpi, which writes GLPI FIRST and only then the local
    mirror — so the two can never disagree. This endpoint owns the authorization and the audit
    entry; it deliberately does not hold a GLPI client of its own.

    The note lands in ticketing.tickets.admin_note, which is what get_ticket_status and
    lookup_tickets return, so the agent picks it up with no agent-side change.
    """
    status = (payload.status or "").strip()
    if status and status not in _TICKET_ADMIN_STATUSES:
        raise HTTPException(
            status_code=400, detail=f"status must be one of {sorted(_TICKET_ADMIN_STATUSES)}"
        )
    if not status and payload.note is None:
        raise HTTPException(status_code=400, detail="provide a status, a note, or both")

    actor = _audit_actor(principal)
    body = json.dumps(
        {
            "status": status,
            "note": payload.note,
            "note_author": actor.get("subject") or actor.get("kind"),
        }
    ).encode()

    # correlation_headers() carries this request's id across the hop, so the ticketing service's
    # own log lines join the ones written here.
    headers = correlation_headers({"Content-Type": "application/json"})
    internal_key = os.getenv("INTERNAL_API_KEY", "")
    if internal_key:
        headers["X-API-Key"] = internal_key

    request = urllib.request.Request(
        _ticketing_admin_url(ticket_id), data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:300] or exc.reason
        # 4xx from ticketing is a client error here too (unknown ticket, bad status); anything
        # else means the upstream failed and nothing was written.
        code = exc.code if exc.code in (400, 401, 404) else 502
        raise HTTPException(status_code=code, detail=f"ticketing refused the update: {detail}") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"ticketing service unreachable: {exc}"
        ) from exc

    ticket = result.get("ticket") or {"ticket_id": ticket_id}

    # Audited only after the write succeeded upstream: the ledger records what HAPPENED, never
    # what was merely attempted.
    with session_scope() as session:
        PgAuditLedger(session).append(
            None,
            "ticket_admin_updated",
            {
                "actor": actor,
                "ticket_id": ticket_id,
                "requested_status": status or None,
                "status": ticket.get("status"),
                "note_written": bool((payload.note or "").strip()),
            },
            entity_reference=f"tickets:{ticket_id}",
        )

    return ticket


# ==============================================================================================
# Reference catalogs — the agent's runtime inputs.
#
# Unlike the policy registry, these ARE read by the agent mid-call: products and recharges are
# what it can offer, and geo areas are how it resolves "I'm in Sfax" into an area it can check for
# outages. An edit here therefore changes agent behaviour on the very next call, which is the
# whole point of exposing them.
#
# Every mutation is administrateur-only and audited.
# ==============================================================================================


class ProductPayload(BaseModel):
    product_code: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=120)
    plan_type: str = Field(default="PREPAID")


class ProductUpdatePayload(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    plan_type: str | None = None
    active: bool | None = None


class RechargePayload(BaseModel):
    code: str = Field(min_length=1, max_length=50)
    amount: float
    bonus_amount: float = 0.0


class RechargeUpdatePayload(BaseModel):
    amount: float | None = None
    bonus_amount: float | None = None


class GeoAreaPayload(BaseModel):
    area_code: str = Field(min_length=1, max_length=40)
    name_fr: str = Field(min_length=1, max_length=120)
    area_type: str = Field(default="locality")
    parent_code: str | None = None
    name_ar: str | None = Field(default=None, max_length=120)
    name_en: str | None = Field(default=None, max_length=120)


class GeoAreaUpdatePayload(BaseModel):
    name_fr: str | None = Field(default=None, max_length=120)
    name_ar: str | None = Field(default=None, max_length=120)
    name_en: str | None = Field(default=None, max_length=120)
    active: bool | None = None


class OutagePayload(BaseModel):
    """A network incident the agent will report to callers in the affected area."""

    area_code: str = Field(min_length=1, max_length=40)
    severity: str = Field(default="minor")
    cause: str | None = Field(default=None, max_length=60)
    affected_services: str | None = Field(default=None, max_length=120)
    # Required by the repository: FR is the agent's default and its fallback for every other
    # language, so an outage without it is one the agent can detect but not explain.
    description_fr: str = Field(min_length=1)
    description_ar: str | None = None
    description_en: str | None = None
    end_time: datetime | None = None


class OutageUpdatePayload(BaseModel):
    severity: str | None = None
    resolved: bool | None = None
    end_time: datetime | None = None
    description_fr: str | None = None
    description_ar: str | None = None
    description_en: str | None = None


def _audit_reference(session, principal, event: str, payload: dict, reference: str) -> None:
    PgAuditLedger(session).append(
        None, event, {"actor": _audit_actor(principal), **payload}, entity_reference=reference
    )


# ---------------------------------------------------------------------------- products (plans)


@app.post("/api/v1/reference/products", status_code=201)
def create_product(payload: ProductPayload, role: AdministrateurRole,
                   principal: CurrentPrincipal) -> dict:
    """Add a plan the agent may offer from the next call onward."""
    with session_scope() as session:
        try:
            created = SupervisionRepository(session).create_product(
                payload.product_code, payload.name, payload.plan_type
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        _audit_reference(session, principal, "reference_product_created",
                         {"product_code": created["product_code"]},
                         f"products:{created['product_code']}")
    return created


@app.patch("/api/v1/reference/products/{product_code}")
def update_product(product_code: str, payload: ProductUpdatePayload,
                   role: AdministrateurRole, principal: CurrentPrincipal) -> dict:
    with session_scope() as session:
        try:
            updated = SupervisionRepository(session).update_product(
                product_code, payload.name, payload.plan_type, payload.active
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="product not found")
        _audit_reference(session, principal, "reference_product_updated",
                         {"product_code": product_code, "active": updated["active"]},
                         f"products:{product_code}")
    return updated


@app.delete("/api/v1/reference/products/{product_code}", status_code=204,
            response_class=Response)
def delete_product(product_code: str, role: AdministrateurRole,
                   principal: CurrentPrincipal) -> Response:
    """Delete an unused plan. One a subscription points at is refused — deactivate it instead."""
    with session_scope() as session:
        try:
            removed = SupervisionRepository(session).delete_product(product_code)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail="product not found")
        _audit_reference(session, principal, "reference_product_deleted",
                         {"product_code": product_code}, f"products:{product_code}")
    return Response(status_code=204)


# ---------------------------------------------------------------------------------- recharges


@app.post("/api/v1/reference/recharges", status_code=201)
def create_recharge(payload: RechargePayload, role: AdministrateurRole,
                    principal: CurrentPrincipal) -> dict:
    with session_scope() as session:
        try:
            created = SupervisionRepository(session).create_recharge(
                payload.code, payload.amount, payload.bonus_amount
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        _audit_reference(session, principal, "reference_recharge_created",
                         {"code": created["code"], "amount": created["amount"]},
                         f"recharge_catalog:{created['code']}")
    return created


@app.patch("/api/v1/reference/recharges/{code}")
def update_recharge(code: str, payload: RechargeUpdatePayload,
                    role: AdministrateurRole, principal: CurrentPrincipal) -> dict:
    with session_scope() as session:
        try:
            updated = SupervisionRepository(session).update_recharge(
                code, payload.amount, payload.bonus_amount
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="recharge not found")
        _audit_reference(session, principal, "reference_recharge_updated",
                         {"code": code, "amount": updated["amount"]},
                         f"recharge_catalog:{code}")
    return updated


@app.delete("/api/v1/reference/recharges/{code}", status_code=204, response_class=Response)
def delete_recharge(code: str, role: AdministrateurRole,
                    principal: CurrentPrincipal) -> Response:
    with session_scope() as session:
        if not SupervisionRepository(session).delete_recharge(code):
            raise HTTPException(status_code=404, detail="recharge not found")
        _audit_reference(session, principal, "reference_recharge_deleted",
                         {"code": code}, f"recharge_catalog:{code}")
    return Response(status_code=204)


# ---------------------------------------------------------------------------------- geo areas


@app.post("/api/v1/reference/geo-areas", status_code=201)
def create_geo_area(payload: GeoAreaPayload, role: AdministrateurRole,
                    principal: CurrentPrincipal) -> dict:
    with session_scope() as session:
        try:
            created = SupervisionRepository(session).create_geo_area(
                payload.area_code, payload.name_fr, payload.area_type,
                payload.parent_code, payload.name_ar, payload.name_en,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        _audit_reference(session, principal, "reference_geo_area_created",
                         {"area_code": created["area_code"]},
                         f"geo_areas:{created['area_code']}")
    return created


@app.patch("/api/v1/reference/geo-areas/{area_code}")
def update_geo_area(area_code: str, payload: GeoAreaUpdatePayload,
                    role: AdministrateurRole, principal: CurrentPrincipal) -> dict:
    with session_scope() as session:
        updated = SupervisionRepository(session).update_geo_area(
            area_code, payload.name_fr, payload.active, payload.name_ar, payload.name_en
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="area not found")
        _audit_reference(session, principal, "reference_geo_area_updated",
                         {"area_code": area_code, "active": updated["active"]},
                         f"geo_areas:{area_code}")
    return updated


@app.delete("/api/v1/reference/geo-areas/{area_code}", status_code=204,
            response_class=Response)
def delete_geo_area(area_code: str, role: AdministrateurRole,
                    principal: CurrentPrincipal) -> Response:
    """Refused while children or outages still reference the area."""
    with session_scope() as session:
        try:
            removed = SupervisionRepository(session).delete_geo_area(area_code)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail="area not found")
        _audit_reference(session, principal, "reference_geo_area_deleted",
                         {"area_code": area_code}, f"geo_areas:{area_code}")
    return Response(status_code=204)


# ------------------------------------------------------------------------------------ outages


@app.get("/api/v1/outages")
def list_outages(role: SuperviseurRole, active_only: bool = False, limit: int = 200) -> dict:
    """Known network incidents. These are exactly what the agent reports to callers."""
    with session_scope() as session:
        return {"outages": SupervisionRepository(session).list_outages(active_only, limit)}


@app.post("/api/v1/outages", status_code=201)
def create_outage(payload: OutagePayload, role: AdministrateurRole,
                  principal: CurrentPrincipal) -> dict:
    """Declare an incident on an area.

    The agent picks this up immediately: get_network_status() resolves the caller's spoken place
    to an area, walks the geo hierarchy, and reads the active outages here — so `description_fr`
    is the sentence a caller in that area will hear on their next call.
    """
    with session_scope() as session:
        try:
            created = SupervisionRepository(session).create_outage(
                area_code=payload.area_code,
                severity=payload.severity,
                cause=payload.cause,
                affected_services=payload.affected_services,
                description_fr=payload.description_fr,
                description_ar=payload.description_ar,
                description_en=payload.description_en,
                end_time=payload.end_time,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        _audit_reference(session, principal, "outage_declared",
                         {"area_code": created["area_code"], "severity": created["severity"]},
                         f"outages:{created['id']}")
    return created


@app.patch("/api/v1/outages/{outage_id}")
def update_outage(outage_id: str, payload: OutageUpdatePayload,
                  role: AdministrateurRole, principal: CurrentPrincipal) -> dict:
    """Edit or resolve an incident. Resolving stamps an end time if none was given."""
    with session_scope() as session:
        try:
            updated = SupervisionRepository(session).update_outage(
                outage_id,
                severity=payload.severity,
                resolved=payload.resolved,
                end_time=payload.end_time,
                description_fr=payload.description_fr,
                description_ar=payload.description_ar,
                description_en=payload.description_en,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="outage not found")
        _audit_reference(session, principal, "outage_updated",
                         {"outage_id": outage_id, "resolved": updated["resolved"]},
                         f"outages:{outage_id}")
    return updated


class BusinessRuleCreatePayload(BaseModel):
    """A new CATALOG rule. Thresholds are deliberately absent - see the note on the PATCH route."""

    rule_id: str = Field(min_length=1, max_length=80)
    domain: str = Field(default="general", max_length=40)
    description: str | None = Field(default=None, max_length=4000)


class BusinessRuleUpdatePayload(BaseModel):
    """The writable governance fields. Anything omitted is left untouched."""

    description: str | None = Field(default=None, max_length=4000)
    active: bool | None = None


@app.post("/api/v1/reference/business-rules", status_code=201)
def create_business_rule(
    payload: BusinessRuleCreatePayload,
    role: AdministrateurRole,
    principal: CurrentPrincipal,
) -> dict:
    """Register a governance rule.

    THRESHOLDS ARE NOT ACCEPTED HERE, and that is the whole safety story. The deterministic policy
    engine reads its numbers from POLICY_* environment variables and never from this table (see
    policy_view), so a rule created here is a governance record: it documents intent, it is
    reviewable and versioned, and it cannot alter what the agent enforces.
    """
    with session_scope() as session:
        try:
            created = SupervisionRepository(session).create_business_rule(
                payload.rule_id, payload.domain, payload.description
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        PgAuditLedger(session).append(
            None, "policy_rule_created",
            {"actor": _audit_actor(principal), "rule_id": created["rule_id"],
             "domain": created["domain"]},
            entity_reference=f"business_rules:{created['rule_id']}",
        )
    return created


@app.patch("/api/v1/reference/business-rules/{rule_id}")
def update_business_rule(
    rule_id: str,
    payload: BusinessRuleUpdatePayload,
    role: AdministrateurRole,
    principal: CurrentPrincipal,
) -> dict:
    """Edit a rule's description or active flag. Audited, and version-bumped on a real change.

    Only those two fields are writable. The numeric thresholds a supervisor sees on this rule are
    overlaid at read time from POLICY_* env, so there is nothing numeric here to write - and
    accepting one would let the registry advertise a limit the engine is not applying.

    A GOVERNED rule additionally cannot be deactivated: its row documents a guardrail that is
    live, and marking it inactive while the env var still applies would make the registry lie.
    """
    with session_scope() as session:
        try:
            updated = SupervisionRepository(session).update_business_rule(
                rule_id, payload.description, payload.active
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="rule not found")

        # Only a real change earns a ledger entry; a no-op PATCH must not pad the audit trail.
        if updated.get("changed"):
            PgAuditLedger(session).append(
                None, "policy_rule_updated",
                {"actor": _audit_actor(principal), "rule_id": rule_id,
                 "version": updated["version"], "active": updated["active"]},
                entity_reference=f"business_rules:{rule_id}",
            )
    return updated


@app.delete("/api/v1/reference/business-rules/{rule_id}", status_code=204,
            response_class=Response)
def delete_business_rule(
    rule_id: str,
    role: AdministrateurRole,
    principal: CurrentPrincipal,
) -> Response:
    """Delete a CATALOG rule. Governed rules are refused - see update_business_rule."""
    with session_scope() as session:
        try:
            removed = SupervisionRepository(session).delete_business_rule(rule_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail="rule not found")

        PgAuditLedger(session).append(
            None, "policy_rule_deleted",
            {"actor": _audit_actor(principal), "rule_id": rule_id},
            entity_reference=f"business_rules:{rule_id}",
        )

    # 204 carries no body; FastAPI rejects a serialized return value at this status.
    return Response(status_code=204)


@app.get("/api/v1/reference/catalogs/{catalog}")
def reference_catalog(
    catalog: str,
    db: DbSession,
    _role: AdministrateurRole,
    search: str = "",
    limit: int = 200,
) -> list[dict]:
    """Read one admin-managed reference catalog (spec section 13.1). Read-only."""
    if catalog not in {"errors", "products", "recharges", "areas"}:
        raise HTTPException(status_code=404, detail="unknown catalog")
    return SupervisionRepository(db).reference_catalog(catalog, search, limit)


@app.get("/api/v1/jobs/integrity")
def integrity(session: DbSession, role: AdministrateurRole) -> dict:
    """Cross-domain referential integrity + audit-chain verification (spec section 20.4)."""
    report = run_integrity(session)
    return {
        "ok": report.ok, "orphans": report.orphans,
        "audit_chain_intact": report.audit_chain_intact, "audit_entries": report.audit_entries,
    }


@app.post("/api/v1/jobs/retention")
def retention(
    session: DbSession,
    role: AdministrateurRole,
    retention_days: int = 90,
    dry_run: bool = True,
) -> dict:
    """Run the audited retention/purge job (dry_run=True by default) - spec section 8.3."""
    if retention_days < 30:
        raise HTTPException(status_code=422, detail="retention_days must be >= 30")
    return run_retention(session, retention_days=retention_days, dry_run=dry_run).__dict__


# ---------------- Advisor working hours (admin dashboard + agent negotiation) ----------------
class ShiftWindow(BaseModel):
    """One working window, in business-local time."""

    weekday: int          # 0 = Monday ... 6 = Sunday
    start: str            # "08:00"
    end: str              # "16:00"
    is_active: bool = True


class ShiftGrid(BaseModel):
    """The complete weekly grid for one advisor. Sent whole, replaced whole."""

    windows: list[ShiftWindow]


class TimeOffPayload(BaseModel):
    """A dated absence (ISO-8601 instants)."""

    starts_at: str
    ends_at: str
    reason: str | None = None


# Coverage must be declared BEFORE {advisor_id} routes so FastAPI doesn't route "coverage" as an id.
@app.get("/api/v1/advisors/coverage")
def advisor_coverage(session: DbSession, role: SuperviseurRole, days: int = 7) -> dict:
    """Hour-by-hour coverage, including the hours nobody covers (supervision view)."""
    return availability_repo.coverage_report(session, days)


@app.get("/api/v1/advisors/{advisor_id}/schedule")
def advisor_schedule(advisor_id: str, session: DbSession, role: SuperviseurRole) -> dict:
    """One advisor's weekly grid plus upcoming absences (dashboard detail panel)."""
    return availability_repo.advisor_week(session, advisor_id)


@app.put("/api/v1/advisors/{advisor_id}/schedule")
def replace_advisor_schedule(advisor_id: str, grid: ShiftGrid, session: DbSession,
                             role: AdministrateurRole) -> dict:
    """Replace an advisor's whole weekly grid. Overlapping windows are rejected."""
    try:
        shifts = availability_repo.replace_shifts(
            session, advisor_id, [w.model_dump() for w in grid.windows]
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="advisor not found")
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    session.commit()
    return {"advisor_id": advisor_id, "shifts": shifts}


@app.get("/api/v1/advisors/{advisor_id}/time-off")
def advisor_time_off(advisor_id: str, session: DbSession, role: SuperviseurRole,
                     upcoming_only: bool = True) -> dict:
    """An advisor's absences."""
    return {"time_off": availability_repo.list_time_off(session, advisor_id, upcoming_only)}


@app.post("/api/v1/advisors/{advisor_id}/time-off", status_code=201)
def create_advisor_time_off(advisor_id: str, payload: TimeOffPayload, session: DbSession,
                            role: AdministrateurRole) -> dict:
    """Declare an absence; it removes the advisor from every slot it covers, immediately."""
    try:
        created = availability_repo.create_time_off(
            session, advisor_id, payload.starts_at, payload.ends_at, payload.reason
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="advisor not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    session.commit()
    return created


@app.delete("/api/v1/advisors/time-off/{time_off_id}")
def delete_advisor_time_off(time_off_id: str, session: DbSession,
                            role: AdministrateurRole) -> dict:
    """Cancel an absence; the weekly grid applies again from that instant."""
    if not availability_repo.delete_time_off(session, time_off_id):
        raise HTTPException(status_code=404, detail="time off not found")
    session.commit()
    return {"deleted": True, "time_off_id": time_off_id}


# ---------------- Advisor registry (admin dashboard + agent routing) ----------------
class AdvisorPayload(BaseModel):
    """Advisor create/update body. Skills are tags matched against the escalating persona."""

    full_name: str | None = None
    email: str | None = None
    phone_e164: str | None = None
    sip_uri: str | None = None
    skills: list[str] | None = None
    language: str | None = None
    status: str | None = None
    max_concurrent_calls: int | None = None
    is_on_call: bool | None = None
    is_active: bool | None = None


@app.get("/api/v1/advisors")
def list_advisors(session: DbSession, role: SuperviseurRole, include_inactive: bool = False) -> dict:
    """List advisors (admin dashboard)."""
    return {"advisors": advisor_repo.list_advisors(session, include_inactive)}


@app.post("/api/v1/advisors", status_code=201)
def create_advisor(payload: AdvisorPayload, session: DbSession, role: AdministrateurRole) -> dict:
    """Register a new advisor."""
    if not payload.full_name:
        raise HTTPException(status_code=400, detail="full_name is required")
    try:
        result = advisor_repo.create_advisor(session, payload.model_dump(exclude_none=True))
        session.commit()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.patch("/api/v1/advisors/{advisor_id}")
def update_advisor(advisor_id: str, payload: AdvisorPayload, session: DbSession,
                   role: AdministrateurRole) -> dict:
    """Update an advisor (availability, skills, contact details)."""
    try:
        updated = advisor_repo.update_advisor(session, advisor_id, payload.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if updated is None:
        raise HTTPException(status_code=404, detail="advisor not found")
    session.commit()
    return updated


@app.delete("/api/v1/advisors/{advisor_id}")
def delete_advisor(advisor_id: str, session: DbSession, role: AdministrateurRole) -> dict:
    """Remove an advisor from the registry."""
    if not advisor_repo.delete_advisor(session, advisor_id):
        raise HTTPException(status_code=404, detail="advisor not found")
    session.commit()
    return {"deleted": True, "advisor_id": advisor_id}


@app.post("/api/v1/advisors/claim")
def claim_advisor(session: DbSession, role: ConseillerRole, skill_tag: str = "general") -> dict:
    """Atomically reserve an available advisor for ``skill_tag`` (used by the voice agent).

    Returns {"advisor": null} when nobody is free - the caller then offers a callback. It never
    invents a destination.
    """
    claimed = advisor_repo.claim_advisor(session, skill_tag)
    session.commit()
    return {"advisor": claimed}


@app.post("/api/v1/advisors/{advisor_id}/release")
def release_advisor(advisor_id: str, session: DbSession, role: ConseillerRole) -> dict:
    """Release a claimed advisor (call ended, or the transfer failed)."""
    if not advisor_repo.release_advisor(session, advisor_id):
        raise HTTPException(status_code=404, detail="advisor not found")
    session.commit()
    return {"released": True, "advisor_id": advisor_id}


@app.get("/api/v1/advisors/on-call")
def on_call_advisors(session: DbSession, role: ConseillerRole) -> dict:
    """Advisors who receive the dossier when a callback is scheduled."""
    return {"advisors": advisor_repo.on_call_advisors(session)}


# ---------------- Callback queue (the promise made when no advisor was free) ----------------
class CallbackReservation(BaseModel):
    """A slot the caller agreed to, plus who it is for."""

    slot_start: str
    customer_id: str | None = None
    subscription_id: str | None = None
    session_id: str | None = None
    preferred_window: str | None = None
    reason: str | None = None


class CallbackOutcome(BaseModel):
    """Result of an attempted callback."""

    note: str = ""
    reached: bool = True      # False -> the caller did not answer; return it to the queue
    advisor_id: str | None = None


@app.get("/api/v1/callbacks/slots")
def callback_slots(session: DbSession, role: ConseillerRole, days: int = 2, limit: int = 6,
                   day: str | None = None, skill_tag: str | None = None,
                   language: str | None = None) -> dict:
    """Bookable slots, soonest first. ``day`` (YYYY-MM-DD) answers "what about Thursday?"."""
    return {"slots": callback_repo.free_slots(session, days, limit, day, skill_tag, language)}


@app.get("/api/v1/callbacks/check")
def callback_check(requested: str, session: DbSession, role: ConseillerRole,
                   alternatives: int = 3, skill_tag: str | None = None,
                   language: str | None = None) -> dict:
    """Is this exact time bookable? Returns a reason and the nearest real alternatives.

    This is what makes the negotiation honest: the agent proposes only times this endpoint
    returned, and declines with a reason it did not invent.
    """
    return callback_repo.check_slot(session, requested, alternatives, skill_tag, language)


@app.post("/api/v1/callbacks/reserve", status_code=201)
def reserve_callback(payload: CallbackReservation, session: DbSession,
                     role: ConseillerRole) -> dict:
    """Book one slot for a caller. 409 when it was taken between the offer and the answer."""
    booked = callback_repo.reserve(session, **payload.model_dump())
    if booked is None:
        raise HTTPException(status_code=409, detail="slot no longer available")
    session.commit()
    return booked


@app.get("/api/v1/callbacks")
def list_callbacks(session: DbSession, role: ConseillerRole, status: str = "pending",
                   overdue_only: bool = False, limit: int = 100) -> dict:
    """The callback queue, soonest and highest priority first."""
    return {"callbacks": callback_repo.list_callbacks(session, status, overdue_only, limit)}


@app.get("/api/v1/callbacks/stats")
def callback_stats(session: DbSession, role: SuperviseurRole) -> dict:
    """Queue health: pending, overdue, completed."""
    return callback_repo.queue_stats(session)


@app.post("/api/v1/callbacks/claim")
def claim_callback(session: DbSession, role: ConseillerRole, advisor_id: str | None = None) -> dict:
    """Atomically take the next due callback. {"callback": null} when the queue is empty."""
    claimed = callback_repo.claim_next(session, advisor_id)
    session.commit()
    return {"callback": claimed}


@app.post("/api/v1/callbacks/{callback_id}/complete")
def complete_callback(callback_id: str, outcome: CallbackOutcome, session: DbSession,
                      role: ConseillerRole) -> dict:
    """Close a callback with its outcome, or return it to the queue if the caller did not answer."""
    updated = callback_repo.complete_callback(session, callback_id, outcome.note, outcome.reached)
    if updated is None:
        raise HTTPException(status_code=404, detail="callback not found")
    session.commit()
    return updated


@app.post("/api/v1/callbacks/{callback_id}/cancel")
def cancel_callback(callback_id: str, outcome: CallbackOutcome, session: DbSession,
                    role: SuperviseurRole) -> dict:
    """Cancel a callback that is no longer needed."""
    updated = callback_repo.cancel_callback(session, callback_id, outcome.note)
    if updated is None:
        raise HTTPException(status_code=404, detail="callback not found")
    session.commit()
    return updated


# ---------------------------------------------------------------------------
# Client self-service reads (customer portal).
#
# Additive by construction:
#   * every route is gated by ClientPrincipal -> current_client, which refuses
#     staff and machine principals;
#   * customer_id and account_id come from the principal, never from the
#     request, so there is no client-supplied identifier to tamper with;
#   * every path parameter is re-checked against the caller's customer_id and
#     answers 404 on a miss, so existence is not leaked through 403;
#   * reads are not audited, matching every other read route in this file;
#   * projections live in me_reads.py and no advisor projection was widened.
# ---------------------------------------------------------------------------


@app.get("/api/v1/me/sessions", tags=["me"])
def me_sessions(
    principal: ClientPrincipal,
    db: DbSession,
) -> dict[str, Any]:
    if principal.account_id is None:
        raise HTTPException(status_code=403, detail="requires a portal account")
    return me_reads.portal_sessions(
        db,
        account_id=principal.account_id,
        current_session_id=principal.session_id,
    )


@app.get("/api/v1/me/conversations", tags=["me"])
def me_conversations(
    principal: ClientPrincipal,
    db: DbSession,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    return me_reads.conversations(
        db,
        customer_id=_client_customer_id(principal),
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/me/conversations/{session_id}", tags=["me"])
def me_conversation_detail(
    session_id: UUID,
    principal: ClientPrincipal,
    db: DbSession,
) -> dict[str, Any]:
    payload = me_reads.conversation_detail(
        db,
        customer_id=_client_customer_id(principal),
        session_id=session_id,
    )
    if payload is None:
        # 404, not 403: a conversation belonging to someone else must be
        # indistinguishable from one that does not exist.
        raise HTTPException(status_code=404, detail="conversation not found")
    return payload


@app.get("/api/v1/me/requests", tags=["me"])
def me_requests(
    principal: ClientPrincipal,
    db: DbSession,
    status: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    return me_reads.requests(
        db,
        customer_id=_client_customer_id(principal),
        status=status,
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/me/billing", tags=["me"])
async def me_billing(
    principal: ClientPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return me_reads.billing(
        db,
        customer_id=_client_customer_id(principal),
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/me/balance", tags=["me"])
def me_balance(
    principal: ClientPrincipal,
    db: DbSession,
) -> dict[str, Any]:
    return me_reads.balance(db, customer_id=_client_customer_id(principal))


@app.get("/api/v1/me/notifications", tags=["me"])
async def me_notifications(
    principal: ClientPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return me_reads.notifications(
        db,
        customer_id=_client_customer_id(principal),
        limit=limit,
        offset=offset,
    )


@app.get("/api/v1/me/callbacks", tags=["me"])
async def me_callbacks(
    principal: ClientPrincipal,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    return me_reads.callbacks(
        db,
        customer_id=_client_customer_id(principal),
        limit=limit,
        offset=offset,
    )


def run() -> None:
    """Console-script entrypoint: `business-api` (see [project.scripts]). Serves on :8108."""
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8108)
