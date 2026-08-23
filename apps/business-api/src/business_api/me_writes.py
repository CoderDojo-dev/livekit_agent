"""Client-portal writes. The mirror of me_reads: scoped by the TOKEN, never by the URL.

The writable surface is deliberately narrow: the customer's preferred agent
language, and the two controls over cross-call memory. `crm.customers` carries
identity and commercial data a customer must not be able to edit from a
browser, so this module exposes one function per writable field rather than a
generic patch.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from persistence.models.crm import Customer

logger = logging.getLogger(__name__)

# Mirrors the crm.customers CHECK constraint (`preferred_language IN
# ('fr','ar','en')`, persistence/models/crm.py) and agents/domains.py's
# SUPPORTED_LANGUAGES. Validating here turns a would-be 500 from the constraint
# into a 400 that names the problem. The agent worker re-validates the stored
# value independently at session start (config/language_policy.py), so an
# unsupported value could never start a call in an unsupported language even if
# it reached the column by another route.
SUPPORTED_LANGUAGES: tuple[str, ...] = ("fr", "ar", "en")


class UnsupportedLanguage(ValueError):
    """Raised for a language the platform has no STT/TTS preset for."""


def normalise_language(value: str | None) -> str:
    """Reduce a raw language value to a supported bare ISO-639-1 subtag.

    Accepts 'fr', 'FR', 'fr-FR', 'fr_FR', ' fr '. Mirrors
    agent-worker config/language_policy.normalise so the two ends of the
    pipeline agree on what a language value is.
    """
    subtag = str(value or "").strip().lower().replace("_", "-").split("-")[0]
    if subtag not in SUPPORTED_LANGUAGES:
        raise UnsupportedLanguage(
            f"language must be one of {', '.join(SUPPORTED_LANGUAGES)}"
        )
    return subtag


def set_preferred_language(session: Session, customer_id: UUID, language: str) -> dict:
    """Persist the caller's preferred agent language on their own CRM row.

    Returns the previous and current values so the endpoint can audit the
    change and so a no-op is distinguishable from a real edit.
    """
    code = normalise_language(language)
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise LookupError("customer not found")

    previous = customer.preferred_language
    customer.preferred_language = code
    session.flush()
    logger.info("preferred_language %s -> %s for customer %s", previous, code, customer_id)
    return {"preferred_language": code, "previous": previous, "changed": previous != code}


def set_memory_enabled(session: Session, customer_id: UUID, enabled: bool) -> dict:
    """Turn cross-call conversational memory on or off for this customer.

    Off means the agent is handed an empty brief and starts every call from nothing. It does not
    stop conversations being recorded: transcripts, the audit ledger and the retention schedule
    are governed by consent and by law, not by a convenience toggle, and pretending otherwise in
    a UI would be the dishonest kind of privacy control.
    """
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise LookupError("customer not found")

    previous = bool(customer.memory_enabled)
    customer.memory_enabled = bool(enabled)
    session.flush()
    logger.info("memory_enabled %s -> %s for customer %s", previous, enabled, customer_id)
    return {"memory_enabled": bool(enabled), "previous": previous, "changed": previous != enabled}


def clear_memory(session: Session, customer_id: UUID, now: datetime | None = None) -> dict:
    """Move the caller's memory watermark to now: the agent starts from zero on the next call.

    A watermark, not a delete. `audit.audit_ledger` is a hash chain and `conversation.turns` feeds
    a retention job on its own schedule; deleting rows to satisfy a button would break the chain
    that makes every other guarantee here checkable. Moving the watermark achieves what the
    customer actually asked for - the agent genuinely knows nothing about previous calls - while
    the record stays intact and auditable.
    """
    customer = session.get(Customer, customer_id)
    if customer is None:
        raise LookupError("customer not found")

    previous = customer.memory_cleared_at
    customer.memory_cleared_at = now or datetime.now(UTC)
    session.flush()
    logger.info("memory watermark moved for customer %s", customer_id)
    return {
        "cleared_at": customer.memory_cleared_at.isoformat(),
        "previously_cleared_at": previous.isoformat() if previous else None,
    }
