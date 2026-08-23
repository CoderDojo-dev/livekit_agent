"""Written confirmation of a completed action (UC-FAC-10).

WHY THIS EXISTS
---------------
Twilio and SMTP have been real since the notification-service was written, and the template
catalog covered tickets and callbacks only. Nothing in `tools/` or `agents/` ever called the
notification client, so a caller could pay a bill, be granted a deferral, top up a line or open a
claim and receive nothing in writing.

A reference spoken on a voice call is not a receipt. The caller cannot re-read it, cannot show it
to the advisor they call back tomorrow, and in practice will not have written it down.

WHERE IT SITS, AND WHY THERE
----------------------------
One dispatch point, at the end of `execute_guarded_action`, rather than a `notify` call copied
into each tool. Every guarded action passes through there, so a new action gets its confirmation
by adding a row to `_CONFIRMATIONS` - and cannot silently ship without one.

FIRE AND FORGET, DELIBERATELY
-----------------------------
The caller is on the phone. `NotificationClient` allows itself four seconds, and four seconds of
dead air after "your payment went through" is worse than a late SMS. The send is scheduled and
the tool returns immediately.

The send can therefore FAIL after the agent has already said the action succeeded - which is
correct, because it did. The action is the payment; the SMS is a courtesy on top of it, and
`billing.notifications` records the failure with its reason either way. What must never happen is
the reverse: a notification problem making a completed payment look unsuccessful.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from clients.notification_client import get_notification_client

logger = logging.getLogger(__name__)

# Strong references to in-flight sends. asyncio only holds a WEAK reference to a running task, so
# a task nobody keeps can be garbage-collected mid-flight and vanish without ever running.
_IN_FLIGHT: set[asyncio.Task] = set()

# Channels, in order. WhatsApp first because that is where a Tunisian customer looks; SMS last
# because it always works. `notify_first_available` stops at the first that actually delivers.
_CHANNELS = ("whatsapp", "sms", "email")


def _payment_params(payload: dict, result: dict) -> dict:
    return {
        "amount": f"{float(payload.get('amount') or 0):.3f}",
        "currency": payload.get("currency", "TND"),
        "reference": result.get("reference", ""),
    }


def _deferral_params(payload: dict, result: dict) -> dict:
    return {
        "days": str(int(payload.get("requested_days") or 0)),
        "reference": result.get("reference", ""),
    }


def _dispute_params(payload: dict, result: dict) -> dict:
    return {"reference": result.get("reference", "")}


def _line_params(payload: dict, result: dict) -> dict:
    return {"msisdn": payload.get("msisdn") or ""}


def _plan_params(payload: dict, result: dict) -> dict:
    return {
        "plan": payload.get("plan_code") or "",
        "reference": result.get("reference", ""),
    }


# action_type -> (template, param builder). An action absent from this map sends nothing, which
# is the right default: ACTIVATE_ROAMING and the SIM operations are already confirmed out loud
# and produce no figure a customer would need to keep.
_CONFIRMATIONS: dict[str, tuple[str, Callable[[dict, dict], dict]]] = {
    "EXECUTE_PAYMENT": ("payment_confirmed", _payment_params),
    "PAYMENT_DEFERRAL": ("deferral_granted", _deferral_params),
    "TOP_UP": ("topup_confirmed", _payment_params),
    "OPEN_DISPUTE": ("dispute_opened", _dispute_params),
    "ACTIVATE_LINE": ("line_activated", _line_params),
    "CHANGE_PLAN": ("plan_changed", _plan_params),
}


def confirmation_for(action_type: str) -> tuple[str, Callable[[dict, dict], dict]] | None:
    """The template and param builder for ``action_type``, or None when it needs no written trace."""
    return _CONFIRMATIONS.get(action_type)


async def _send(customer_id: str, template: str, language: str, params: dict) -> None:
    try:
        result = await get_notification_client().notify_first_available(
            customer_id, template, language, params, channels=_CHANNELS
        )
        if result.get("sent"):
            logger.info("confirmation %s sent to %s via %s",
                        template, customer_id, result.get("channel"))
        else:
            # Not an error path worth raising on: the service already wrote a billing.notifications
            # row carrying status='failed' and the reason, which is where an operator looks.
            logger.warning("confirmation %s not delivered to %s", template, customer_id)
    except Exception as exc:  # never let a courtesy message surface as a failed action
        logger.warning("confirmation %s crashed for %s: %s", template, customer_id, exc)


def schedule_confirmation(
    action_type: str, customer_id: str | None, language: str, payload: dict, result: dict
) -> None:
    """Schedule the written confirmation for a completed action. Never blocks, never raises."""
    entry = confirmation_for(action_type)
    if entry is None or not customer_id:
        return
    template, build_params = entry
    try:
        params = build_params(payload, result)
    except Exception as exc:
        logger.warning("confirmation params for %s could not be built: %s", action_type, exc)
        return

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # No running loop (unit tests, or a session torn down mid-call). Silence is correct here:
        # the action succeeded and that is what the ledger records. The coroutine is built AFTER
        # this check so we never leave an un-awaited one behind.
        logger.debug("no event loop for %s confirmation; skipped", action_type)
        return

    task = loop.create_task(_send(customer_id, template, language, params))
    _IN_FLIGHT.add(task)
    task.add_done_callback(_IN_FLIGHT.discard)
