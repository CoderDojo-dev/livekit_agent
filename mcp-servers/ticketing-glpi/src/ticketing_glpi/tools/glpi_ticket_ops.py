"""GLPI ticket lifecycle MCP tools: create / status / resolve / close / update / delete / lookup.

GLPI is the source of truth; the Postgres mirror (adapters/mirror.py) is the durable local
projection the agent reads on the voice path and a future UI reads for CRUD. Every write goes to
GLPI first, then the mirror, so the two stay consistent; every read prefers the mirror and
reconciles from GLPI when the mirror is cold, so an admin's GLPI-side status change is reflected
back to the caller on a later turn.

Identity (customer_id / subscription_id) is NOT invented by the model: the agent-side tool
wrappers inject the caller's verified ids from session context before these tools run, which is
why the mirror rows carry a real customer_id instead of NULL.
"""
import asyncio
import logging
import os

import httpx

from ticketing_glpi.adapters import mirror
from ticketing_glpi.adapters.glpi_client import get_glpi_client

logger = logging.getLogger(__name__)

_client = None

# How long a reconciled view of a customer's tickets stays trustworthy. This is a
# freshness budget on a voice path, not a cache size: see lookup_tickets for why
# it exists at all.
_DEFAULT_MIRROR_TTL_S = 120.0


def _mirror_ttl_s() -> float:
    """Seconds before a customer's mirrored tickets are re-read from GLPI.

    0 (or a negative value) means "reconcile on every lookup" - correct, and slow
    on a call. An unparseable value falls back to the default rather than taking
    ticketing down.
    """
    raw = os.getenv("TICKET_MIRROR_TTL_S")
    if raw is None:
        return _DEFAULT_MIRROR_TTL_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("TICKET_MIRROR_TTL_S=%r is not a number; using %.0fs",
                       raw, _DEFAULT_MIRROR_TTL_S)
        return _DEFAULT_MIRROR_TTL_S


def _glpi():
    """Lazily build the live GLPI client on first use.

    Lazy so the module imports even before GLPI env is loaded (the /health route and tests do
    not need a live client); the first ticket operation is what requires - and validates - a
    real GLPI, raising GlpiConfigError if it is not configured.
    """
    global _client
    if _client is None:
        _client = get_glpi_client()
    return _client

NOTIFICATION_SERVICE_URL = os.getenv("NOTIFICATION_SERVICE_URL", "http://localhost:8106")
_INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "")


def _internal_headers() -> dict:
    headers = {"X-API-Key": _INTERNAL_API_KEY} if _INTERNAL_API_KEY else {}
    try:
        from observability_kit.telemetry import inject_trace_context
        return inject_trace_context(headers)
    except Exception:
        return headers


async def _notify(customer_id: str, template: str, params: dict, language: str = "") -> bool:
    """Send one written confirmation. Returns whether it went out. Never raises.

    WHY THIS IS A FUNCTION AND NOT FIVE COPIES
    create_ticket had this inline and no other lifecycle step had it at all, so a
    caller was told when a ticket was OPENED and then heard nothing when it was
    updated, resolved, closed or withdrawn. The templates for those steps already
    existed in three languages -- `ticket_resolved` and `ticket_updated` were
    fully written and had zero senders anywhere in the tree.

    ``language`` empty means "use the customer's preferred language": the
    notification-service resolves it from crm.customers, which is a better source
    than whatever the caller happened to pass, and the only source at all when a
    ticket moves because a technician changed it rather than because someone rang.

    A confirmation that cannot be sent must never fail the ticket operation that
    triggered it. The ticket really did move; the message is a courtesy on top.
    """
    if not customer_id:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{NOTIFICATION_SERVICE_URL}/notify",
                json={
                    # Centralized resolution: the notification-service maps customer_id -> the
                    # customer's WhatsApp/phone/email itself. We never pass a contact handle.
                    "customer_id": customer_id,
                    "channel": "whatsapp",
                    "template": template,
                    "language": language,
                    "params": params,
                },
                headers=_internal_headers(),
            )
            return resp.status_code == 200 and bool(resp.json().get("sent", False))
    except httpx.HTTPError:
        return False


async def _customer_of(ticket_id: str) -> str:
    """Who to tell about this ticket, from the mirror. Empty when unknown."""
    row = await asyncio.to_thread(mirror.read_status, ticket_id)
    return (row or {}).get("customer_id") or ""


async def create_ticket(customer_id: str, subject: str, description: str,
                        language: str = "fr", category: str = "other",
                        subscription_id: str = "", priority: str = "",
                        requester_glpi_id: int | None = None) -> dict:
    """Open a support ticket for an unresolved issue and text the caller a written confirmation.

    Args:
        customer_id: The caller's customer UUID (injected by the agent from session context).
        subject: Short ticket subject.
        description: What needs follow-up.
        language: Caller language for the confirmation (fr/ar/en).
        category: network_complaint / formal_complaint / technical / billing / other.
        subscription_id: The caller's subscription UUID, when known.
        priority: low / medium / high / urgent (optional).
        requester_glpi_id: The caller's GLPI user id, when mapped (enables live search).
    """
    # Resolve the caller's GLPI requester id from the stored mapping when not supplied, so the
    # ticket is filed under a real GLPI user and becomes searchable by requester.
    if not requester_glpi_id:
        requester_glpi_id = await asyncio.to_thread(mirror.read_glpi_user_id, customer_id)
    ticket = await asyncio.to_thread(
        _glpi().create, customer_id, subject, description,
        mirror.normalize_category(category), priority or None, requester_glpi_id,
    )
    await asyncio.to_thread(
        mirror.mirror_create, ticket.ticket_id, customer_id, subject,
        category, subscription_id or None, priority or None,
    )

    confirmation_sent = await _notify(
        customer_id, "ticket_created", {"ticket_id": ticket.ticket_id}, language
    )

    return {
        "ticket_id": ticket.ticket_id,
        "status": ticket.status,
        "category": ticket.category,
        "priority": ticket.priority,
        "written_confirmation_sent": confirmation_sent,
    }


async def get_ticket_status(ticket_id: str) -> dict:
    """Look up one ticket's status. Reconciles GLPI -> mirror so admin changes are reflected."""
    live = await asyncio.to_thread(_glpi().get, ticket_id)
    if live is not None:
        # GLPI answered: write the fresh status through so the local view stays current.
        await asyncio.to_thread(
            mirror.upsert_from_glpi, ticket_id, live.customer_id or None,
            live.subject or None, live.status,
        )
        mirrored = await asyncio.to_thread(mirror.read_status, ticket_id)
        return {"found": True, **(mirrored or {
            "ticket_id": live.ticket_id, "status": live.status, "subject": live.subject})}

    mirrored = await asyncio.to_thread(mirror.read_status, ticket_id)
    if mirrored is not None:
        return {"found": True, **mirrored}
    return {"found": False}


async def update_ticket(ticket_id: str, subject: str = "", description: str = "",
                        priority: str = "", category: str = "", status: str = "") -> dict:
    """Update a ticket's fields (subject/description/priority/category/status) in GLPI + mirror."""
    ticket = await asyncio.to_thread(
        _glpi().update, ticket_id, subject or None, description or None,
        priority or None, status or None,
    )
    await asyncio.to_thread(
        mirror.mirror_update, ticket_id, subject or None, category or None,
        priority or None, (ticket.status if ticket else status) or None,
    )
    # A ticket the customer opened has changed. Whether an agent edited it on a
    # call or a supervisor moved it in the console, the person waiting on it is
    # the last one who should find out by asking.
    await _notify(await _customer_of(ticket_id), "ticket_updated", {"ticket_id": ticket_id})
    if ticket is None:
        mirrored = await asyncio.to_thread(mirror.read_status, ticket_id)
        if mirrored is not None:
            return {"found": True, **mirrored}
        return {"found": False}
    return {"found": True, "ticket_id": ticket.ticket_id, "status": ticket.status,
            "priority": ticket.priority}


async def resolve_ticket(ticket_id: str, resolution: str) -> dict:
    """Resolve a ticket when the issue is solved during the call (GLPI status=5 + mirror)."""
    customer_id = await _customer_of(ticket_id)
    ticket = await asyncio.to_thread(_glpi().resolve, ticket_id, resolution)
    await asyncio.to_thread(mirror.mirror_set_status, ticket_id, "resolved")
    # Read BEFORE the write, told AFTER it: the customer is only notified once the
    # status really moved, and the lookup still works for a ticket the mirror is
    # about to stop describing as open.
    await _notify(customer_id, "ticket_resolved", {"ticket_id": ticket_id})
    if ticket is None:
        mirrored = await asyncio.to_thread(mirror.read_status, ticket_id)
        if mirrored is not None:
            return {"found": True, "ticket_id": ticket_id, "status": "resolved"}
        return {"found": False}
    return {"found": True, "ticket_id": ticket.ticket_id, "status": ticket.status}


async def close_ticket(ticket_id: str) -> dict:
    """Close a ticket (GLPI status=6 + mirror)."""
    customer_id = await _customer_of(ticket_id)
    ticket = await asyncio.to_thread(_glpi().close, ticket_id)
    await asyncio.to_thread(mirror.mirror_set_status, ticket_id, "closed")
    await _notify(customer_id, "ticket_closed", {"ticket_id": ticket_id})
    if ticket is None:
        mirrored = await asyncio.to_thread(mirror.read_status, ticket_id)
        if mirrored is not None:
            return {"found": True, "ticket_id": ticket_id, "status": "closed"}
        return {"found": False}
    return {"found": True, "ticket_id": ticket.ticket_id, "status": ticket.status}


async def delete_ticket(ticket_id: str) -> dict:
    """Delete a ticket from GLPI and the mirror (used to withdraw a mistaken ticket)."""
    # Resolved before the delete for the same reason as resolve/close: afterwards
    # there is no mirror row left to ask who this belonged to.
    customer_id = await _customer_of(ticket_id)
    deleted = await asyncio.to_thread(_glpi().delete, ticket_id)
    mirror_deleted = await asyncio.to_thread(mirror.mirror_delete, ticket_id)
    if deleted or mirror_deleted:
        await _notify(customer_id, "ticket_withdrawn", {"ticket_id": ticket_id})
    return {"deleted": bool(deleted or mirror_deleted), "ticket_id": ticket_id}


async def lookup_tickets(customer_id: str, requester_glpi_id: int | None = None) -> list[dict]:
    """List a customer's tickets, reconciling from GLPI when the local view has gone stale.

    THE BUG THIS REPLACES
    Reconciliation used to happen only when the mirror was EMPTY. Every other read
    returned whatever the mirror held, forever. So a ticket a technician resolved
    directly in the GLPI console stayed "open" to the agent and to the portal
    indefinitely, and the assistant cheerfully told the caller their problem was
    still being worked on. The one case that needed refreshing - rows that exist
    but whose status has moved upstream - was the one case that never got it.

    THE THREE PATHS
      * mirror empty          -> search GLPI, write through (unchanged: first contact)
      * mirror stale (TTL)    -> search GLPI, write through, re-read
      * mirror fresh          -> return it, no network at all

    WHY A TTL AND NOT "ALWAYS RECONCILE"
    A caller is on the phone. Reconciling means a GLPI round trip - openSession,
    search, killSession - on a path the agent hits before every ticket operation,
    including the ownership check behind resolve, update and delete. Always
    reconciling would put that on the caller's ear several times per call.
    TICKET_MIRROR_TTL_S (default 120s) means the FIRST ticket question in a call
    pays for freshness and the rest of the call is instant, which is exactly the
    shape of a real conversation.

    GLPI FAILING IS NOT AN ERROR HERE
    If the reconciliation cannot reach GLPI we serve the mirror we already have.
    Slightly stale history is worth having; no history at all is not, and the
    caller's other tools still work. The failure is logged, not raised.
    """
    mirrored = await asyncio.to_thread(mirror.read_for_customer, customer_id)
    stale = bool(mirrored) and await asyncio.to_thread(
        mirror.is_stale_for_customer, customer_id, _mirror_ttl_s()
    )
    if mirrored and not stale:
        return mirrored

    if not requester_glpi_id:
        requester_glpi_id = await asyncio.to_thread(mirror.read_glpi_user_id, customer_id)

    try:
        live = await asyncio.to_thread(_glpi().list_for, requester_glpi_id or customer_id)
    except Exception as exc:
        logger.warning("ticket reconcile skipped, GLPI unreachable (%s): %s", customer_id, exc)
        return mirrored or []

    for ticket in live:
        await asyncio.to_thread(
            mirror.upsert_from_glpi, ticket.ticket_id, customer_id,
            ticket.subject or None, ticket.status,
        )
    # A pass that changed nothing still proves the view is current. Without this,
    # a customer whose tickets simply are not moving stays permanently "stale" and
    # pays a GLPI round trip on every single lookup - upsert_from_glpi only bumps
    # last_synced_at on rows it actually wrote.
    await asyncio.to_thread(mirror.touch_customer, customer_id)

    reconciled = await asyncio.to_thread(mirror.read_for_customer, customer_id)
    if reconciled:
        return reconciled
    return [
        {"ticket_id": t.ticket_id, "status": t.status, "subject": t.subject}
        for t in live
    ]


async def ensure_customer_glpi_user(customer_id: str, login: str, first_name: str = "",
                                    last_name: str = "", email: str = "") -> dict:
    """Ensure the customer has a GLPI user and persist the mapping (customer.glpi_user_id).

    Called when a customer is created (and by the backfill for existing customers). Idempotent:
    if the mapping already exists it is returned unchanged; otherwise the GLPI user is
    found-or-created and the id is written back to crm.customers.
    """
    existing = await asyncio.to_thread(mirror.read_glpi_user_id, customer_id)
    if existing:
        return {"customer_id": customer_id, "glpi_user_id": existing, "created": False}

    glpi_user_id = await asyncio.to_thread(
        _glpi().ensure_user, login or customer_id, first_name, last_name, email,
    )
    if glpi_user_id is None:
        return {"customer_id": customer_id, "glpi_user_id": None, "created": False,
                "error": "GLPI user could not be created"}

    await asyncio.to_thread(mirror.write_glpi_user_id, customer_id, glpi_user_id)
    return {"customer_id": customer_id, "glpi_user_id": glpi_user_id, "created": True}


def backfill_glpi_users() -> dict:
    """Create GLPI users for all active customers missing a mapping. Idempotent; run any time.

    Synchronous entrypoint (console script) so operators can map existing customers in one pass.
    """
    import asyncio as _asyncio

    pending = mirror.customers_without_glpi_user()
    mapped = 0
    for row in pending:
        result = _asyncio.run(ensure_customer_glpi_user(
            row["customer_id"], row["login"], row["first_name"], row["last_name"], row["email"],
        ))
        if result.get("glpi_user_id"):
            mapped += 1
    print(f"GLPI_USER_BACKFILL pending={len(pending)} mapped={mapped}")
    return {"pending": len(pending), "mapped": mapped}
