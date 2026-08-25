"""Resolve accepted notifications to what the provider actually did with them.

WHY THIS EXISTS
---------------
Twilio answers a create call with 201 Created and status "queued". That is
ACCEPTANCE. Whether the message was delivered is decided seconds later, and the
create response cannot know it. So a notification log built only from send-time
information records intent, not outcome — and on 23 Aug it recorded a WhatsApp
message as delivered while Twilio's own log recorded the same message failed with
error 63015, the recipient not being joined to the sandbox.

WHY PULL AND NOT A WEBHOOK
--------------------------
The textbook answer is a Twilio status callback. It needs a URL Twilio can reach
from the public internet, which a laptop running docker compose does not have.
The usual workaround is a tunnel: a second process to keep alive, a URL that
changes every restart, and an inbound hole into the machine holding customer
data — all so a message can travel INWARD that we could just as easily go and
fetch.

We already hold Twilio's own id for every message (billing.notifications
.provider_reference). Asking is therefore an ordinary authenticated outbound
call, needs no public address, survives restarts, and works identically on a
laptop and in production. Pull, because this deployment cannot receive a push.

WHAT IT WILL NOT DO
-------------------
It cannot resolve a row written before provider_reference existed, and it does
not try: those outcomes are no longer knowable, and inventing one would be worse
than leaving the row honest. It also stops chasing a message after
RECONCILE_MAX_AGE_MINUTES — a message Twilio has not resolved in that window is
not going to resolve, and retrying it forever would turn a quiet log into an
endless source of outbound calls.
"""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

import httpx

from notification_service.channels import _delivery_status, _messages_url

logger = logging.getLogger(__name__)

# How long to keep asking about one message. Twilio resolves a WhatsApp or SMS
# send in seconds; anything still "queued" after this is stuck upstream, and the
# honest record of it is "we accepted it and never learned more".
_DEFAULT_MAX_AGE_MINUTES = 60.0
# Bound on one pass, so a backlog cannot turn into a burst of API calls.
_DEFAULT_BATCH = 50


def _max_age_minutes() -> float:
    return _positive_float("NOTIFICATION_RECONCILE_MAX_AGE_MINUTES", _DEFAULT_MAX_AGE_MINUTES)


def _batch_size() -> int:
    return int(_positive_float("NOTIFICATION_RECONCILE_BATCH", float(_DEFAULT_BATCH)))


def interval_seconds() -> float:
    """How often the background pass runs. 0 disables it."""
    raw = os.getenv("NOTIFICATION_RECONCILE_INTERVAL_S")
    if raw is None:
        return 30.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        logger.warning("NOTIFICATION_RECONCILE_INTERVAL_S=%r is not a number; using 30s", raw)
        return 30.0


def _positive_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("%s=%r is not a number; using %s", name, raw, default)
        return default
    return value if value > 0 else default


async def reconcile_pending() -> dict[str, int]:
    """Resolve one batch of accepted messages. Returns a small tally. Never raises."""
    if not os.getenv("DATABASE_URL"):
        return {"checked": 0, "resolved": 0, "still_pending": 0, "gave_up": 0}

    sid = os.getenv("TWILIO_ACCOUNT_SID", "")
    token = os.getenv("TWILIO_AUTH_TOKEN", "")
    if not (sid and token):
        return {"checked": 0, "resolved": 0, "still_pending": 0, "gave_up": 0}

    rows = _pending_rows(_batch_size())
    if not rows:
        return {"checked": 0, "resolved": 0, "still_pending": 0, "gave_up": 0}

    tally = {"checked": 0, "resolved": 0, "still_pending": 0, "gave_up": 0}
    cutoff = datetime.now(UTC) - timedelta(minutes=_max_age_minutes())

    async with httpx.AsyncClient(timeout=8.0) as client:
        for row_id, reference, created_at in rows:
            tally["checked"] += 1
            outcome = await _fetch_status(client, sid, token, reference)
            if outcome is None:
                # Provider unreachable or the id is unknown to it. Leave the row
                # alone: an unanswered question is not an answer.
                if created_at is not None and created_at < cutoff:
                    _mark_unresolved(row_id)
                    tally["gave_up"] += 1
                else:
                    tally["still_pending"] += 1
                continue

            status, reason = outcome
            if status == "queued":
                if created_at is not None and created_at < cutoff:
                    _mark_unresolved(row_id)
                    tally["gave_up"] += 1
                else:
                    tally["still_pending"] += 1
                continue
            _apply(row_id, status, reason)
            tally["resolved"] += 1

    if tally["resolved"] or tally["gave_up"]:
        logger.info("notification reconcile: %s", tally)
    return tally


async def _fetch_status(
    client: httpx.AsyncClient, sid: str, token: str, reference: str
) -> tuple[str, str] | None:
    """``(status, reason)`` from Twilio, or None when it could not be asked."""
    url = f"{_messages_url(sid)[: -len('.json')]}/{reference}.json"
    try:
        resp = await client.get(url, auth=(sid, token))
    except httpx.HTTPError as exc:
        logger.debug("reconcile: cannot reach Twilio for %s: %s", reference, exc)
        return None
    if resp.is_error:
        logger.debug("reconcile: Twilio returned %s for %s", resp.status_code, reference)
        return None
    try:
        payload = resp.json()
    except ValueError:
        return None

    status = _delivery_status(payload.get("status"))
    if str(payload.get("status") or "").lower() in {"failed", "undelivered"}:
        code = payload.get("error_code")
        message = str(payload.get("error_message") or "").strip()
        label = f"Twilio {code}" if code else "Twilio"
        # Twilio often returns error_code with a null error_message. "Twilio 63015:
        # failed" reads as though "failed" were the explanation; the code is the
        # part that identifies the fix, so say plainly that there was no text.
        detail = f"{label}: {message}" if message else f"{label} (no message from provider)"
        return "failed", detail[:180]
    return status, ""


def _pending_rows(limit: int) -> list[tuple[object, str, datetime | None]]:
    """Accepted messages that still have no outcome, oldest first."""
    from sqlalchemy import select

    from persistence.engine import session_scope
    from persistence.models.billing import Notification

    try:
        with session_scope() as session:
            rows = session.execute(
                select(Notification.id, Notification.provider_reference, Notification.created_at)
                .where(
                    Notification.status == "queued",
                    Notification.provider_reference.is_not(None),
                )
                .order_by(Notification.created_at.asc())
                .limit(limit)
            ).all()
            return [(r[0], r[1], r[2]) for r in rows]
    except Exception as exc:
        logger.warning("reconcile: cannot read pending notifications: %s", exc)
        return []


def _apply(row_id: object, status: str, reason: str) -> None:
    from persistence.engine import session_scope
    from persistence.models.billing import Notification

    try:
        with session_scope() as session:
            row = session.get(Notification, row_id)
            if row is None or row.status != "queued":
                return
            row.status = status
            # The CHECK constraint allows a reason only on a failure, and a
            # delivery has nothing to explain.
            row.failure_reason = reason[:200] if status == "failed" and reason else None
    except Exception as exc:
        logger.warning("reconcile: cannot update notification %s: %s", row_id, exc)


def _mark_unresolved(row_id: object) -> None:
    """Stop chasing a message the provider never resolved, and say so.

    Recorded as failed rather than left queued forever: from the customer's side
    a message that never left is a message that did not arrive, and a log that
    keeps it "in flight" for weeks is the same lie in a slower form.
    """
    _apply(
        row_id,
        "failed",
        f"provider never reported an outcome within {_max_age_minutes():.0f} minutes",
    )
