"""Technical tools: real line diagnosis, SIM triage, activation, recharge history, network status.

Diagnosis is no longer a facade. The previous `diagnose_data_issue` read the prepaid balance and
returned prose telling the model to offer a ticket, so every connectivity complaint became a
ticket - including the large share the platform could already explain from rows it held: a
blocked line, a spent data bundle, a replacement SIM still in the post, roaming off abroad.

The signals now come from context-service `/diagnostics/{customer_id}` in one round trip (voice
latency is audible), the network half comes from the NMS, and `tools.diagnosis` - pure and
unit-tested - ranks the causes. Each cause carries a confidence the agent is instructed to speak,
so a guess never lands as a fact.
"""
from __future__ import annotations

from clients.context_client import get_context_client
from livekit.agents import RunContext, function_tool

from tools import diagnosis, outcomes
from tools.guarded_action import execute_guarded_action
from tools.guards import ensure_identity_verified

# What the agent should offer for each remedy code, as spoken guidance rather than a script.
_REMEDY_GUIDANCE = {
    diagnosis.REMEDY_ESCALATE: (
        "This cannot be fixed on the line. Explain gently and offer escalate_to_manager."
    ),
    diagnosis.REMEDY_UNBLOCK_SIM: (
        "Offer to unblock the line now with unblock_sim."
    ),
    diagnosis.REMEDY_REACTIVATE: (
        "The line is suspended. Check what is owed with get_balance_summary and offer to settle "
        "it, or escalate if the caller disputes the suspension."
    ),
    diagnosis.REMEDY_ACTIVATE_LINE: (
        "Offer to activate the line now with activate_line."
    ),
    diagnosis.REMEDY_WAIT_OUTAGE: (
        "Explain the incident and the estimated restoration when one is given. Do NOT open a "
        "duplicate ticket for a known outage."
    ),
    diagnosis.REMEDY_TOP_UP: (
        "Offer to recharge the line now with top_up."
    ),
    diagnosis.REMEDY_BUY_DATA: (
        "The data bundle is spent. Offer a recharge with top_up, or a plan with more data via "
        "route_to_account_services."
    ),
    diagnosis.REMEDY_ENABLE_ROAMING: (
        "Offer to switch roaming on via route_to_account_services."
    ),
    diagnosis.REMEDY_AWAIT_SIM: (
        "A replacement SIM is already on its way. Tell the caller where it stands rather than "
        "ordering another one."
    ),
    diagnosis.REMEDY_AWAIT_PROVISIONING: (
        "A change is still being applied to the line. Ask the caller to allow a few minutes."
    ),
    diagnosis.REMEDY_RESET_EQUIPMENT: (
        "Walk the caller through the router or handset restart procedure. Use knowledge_search "
        "for the exact steps rather than inventing them, and open a ticket only if the steps do "
        "not help."
    ),
    diagnosis.REMEDY_CHECK_SIM_SEATING: (
        "Ask the caller to power down, reseat the SIM, clean the contacts, and try it in another "
        "handset if they can. Use knowledge_search for the exact procedure. If the SIM works "
        "nowhere, offer replace_sim."
    ),
}

_CONFIDENCE_PHRASING = {
    diagnosis.CERTAIN: "State this as the cause - it is confirmed.",
    diagnosis.LIKELY: "Say this is the most likely cause, not a certainty.",
    diagnosis.POSSIBLE: "Offer this as something to try, never as the answer.",
}


def _unavailable(what: str) -> dict:
    return {
        "outcome": "unavailable",
        "message": (
            f"The {what} could not be read, so NOTHING was diagnosed. Tell the caller honestly "
            "that you cannot check right now; do NOT say the line or the account is fine, and "
            "offer to open a ticket or escalate."
        ),
    }


def _report(causes: list[diagnosis.Cause], signals: dict, kind: str) -> dict:
    """Shape a ranked cause list into the standard tool outcome."""
    lead = diagnosis.primary(causes)
    if lead is None:  # unreachable in practice: both rankers always end with a fallback
        return _unavailable("diagnosis")

    return {
        "outcome": "diagnosed",
        "kind": kind,
        "line_status": signals.get("line_status"),
        "primary_cause": lead.code,
        "confidence": lead.confidence,
        "causes": [
            {"code": c.code, "confidence": c.confidence, "detail": c.detail, "remedy": c.remedy}
            for c in causes
        ],
        "message": (
            f"Most likely cause: {lead.detail}. "
            f"{_CONFIDENCE_PHRASING[lead.confidence]} "
            f"{_REMEDY_GUIDANCE.get(lead.remedy, '')} "
            "Lead with this one cause in plain spoken words - do NOT read the list out. Only "
            "mention a second cause if the caller rules the first one out."
        ),
    }


async def _signals_for(context: RunContext) -> tuple[dict | None, dict | None]:
    """Fetch the caller's account-side diagnostic signals, or a standard failure outcome."""
    customer = context.session.userdata.customer_context
    if customer is None:
        return None, {
            "outcome": "unavailable",
            "message": (
                "No active line is visible for this number. Ask the caller to confirm the line, "
                "or escalate."
            ),
        }
    signals = await get_context_client().get_diagnostics(customer.customer_id)
    if signals is None:
        return None, _unavailable("line diagnostics")
    return signals, None


@function_tool()
async def diagnose_data_issue(
    context: RunContext,
    area: str | None = None,
    caller_is_abroad: bool = False,
) -> dict:
    """Diagnose why the caller has no internet, no data, or a slow connection.

    Reads the line state, prepaid balances, work already in flight on the line, and any declared
    network incident, then returns the ranked probable causes. Use this BEFORE offering a ticket:
    most connectivity complaints have an explanation this can find.

    Args:
        area: The caller's city or area, when they have given it. Enables the incident check.
        caller_is_abroad: True only when the caller has SAID they are outside Tunisia.
    """
    signals, error = await _signals_for(context)
    if error:
        return error

    network = None
    if area and area.strip():
        network = await _check_network(context, area)
        if network.get("outcome") != "checked":
            # Area unknown, unverified or NMS unreachable: hand the caller's own question back
            # rather than diagnosing around a network half we never actually read.
            network = None

    causes = diagnosis.rank_connectivity_causes(
        signals, network, abroad=bool(caller_is_abroad)
    )
    report = _report(causes, signals, "connectivity")
    if area and network is None:
        report["network_checked"] = False
        report["message"] += (
            " The network incident check did not complete for that area, so do not claim the "
            "network is fine - say you could not verify it."
        )
    else:
        report["network_checked"] = network is not None
    return report


@function_tool()
async def diagnose_sim_issue(context: RunContext, area: str | None = None) -> dict:
    """Diagnose why the caller's SIM is not recognized, shows no service, or was rejected.

    A different question from "no internet" and ranked differently: a handset that cannot see the
    SIM is reporting a SIM or slot problem, not a spent data bundle. Use this when the caller
    says their SIM is not detected, not working, or their phone shows no SIM.

    Args:
        area: The caller's city or area, when they have given it.
    """
    signals, error = await _signals_for(context)
    if error:
        return error

    network = None
    if area and area.strip():
        checked = await _check_network(context, area)
        network = checked if checked.get("outcome") == "checked" else None

    causes = diagnosis.rank_sim_causes(signals, network)
    return _report(causes, signals, "sim")


@function_tool()
async def check_activation_status(context: RunContext) -> dict:
    """Report where the caller's line activation stands (UC-SUP-05).

    Use this when the caller asks whether their new line is active yet, or why it is not working
    since they subscribed.
    """
    signals, error = await _signals_for(context)
    if error:
        return error

    status = (signals.get("line_status") or "").upper()
    if status == "PENDING_ACTIVATION":
        return {
            "outcome": "pending",
            "line_status": status,
            "msisdn": signals.get("msisdn"),
            "message": (
                "The line is provisioned but not yet activated. Tell the caller it is ready to "
                "be switched on and offer to do it now with activate_line."
            ),
        }
    if status == "ACTIVE":
        since = signals.get("activation_date") or "its activation"
        return {
            "outcome": "active",
            "line_status": status,
            "activation_date": signals.get("activation_date"),
            "message": (
                f"The line has been active since {since}. Confirm that warmly. If the caller "
                "still has no service, run diagnose_data_issue instead of repeating the status."
            ),
        }
    return {
        "outcome": "not_activatable",
        "line_status": status,
        "message": (
            f"The line is {status.lower().replace('_', ' ')}, which is not a state activation "
            "applies to. Explain plainly and offer the right remedy: unblock_sim for a blocked "
            "line, escalate_to_manager for a terminated one."
        ),
    }


@function_tool()
async def activate_line(context: RunContext) -> dict:
    """Activate the caller's pending line (UC-SUP-05). Identity-gated, then Decision/Policy/Execution.

    Only a line waiting on activation can be activated; policy refuses anything else with a
    reason you can say out loud. Check with check_activation_status first when unsure.
    """
    if not await ensure_identity_verified(context):
        return outcomes.escalate("IDENTITY_REQUIRED", "identity not verified")

    signals, error = await _signals_for(context)
    if error:
        return error

    # Policy judges the transition, so it needs the CURRENT state. Stripped from the idempotency
    # fingerprint by _CONTEXTUAL_FIELDS: it changes to ACTIVE precisely because this succeeded.
    return await execute_guarded_action(context, "ACTIVATE_LINE", {
        # msisdn identifies the line and feeds the written confirmation; unlike line_status it
        # does not move between an attempt and its retry, so it belongs in the fingerprint.
        "msisdn": signals.get("msisdn"),
        "line_status": signals.get("line_status"),
    })


@function_tool()
async def get_recharge_history(context: RunContext) -> dict:
    """Return the caller's recent top-ups, including failed ones (UC-SUP-06).

    Use this when the caller says a recharge did not go through, their credit is missing after
    topping up, or asks what they recharged recently. `ocs.recharges` records failures as well as
    successes, so a failed attempt is an answer, not an absence.
    """
    customer = context.session.userdata.customer_context
    if customer is None:
        return {
            "outcome": "unavailable",
            "message": "No active line is visible for this number. Ask the caller to confirm it.",
        }
    if not await ensure_identity_verified(context):
        return outcomes.escalate("IDENTITY_REQUIRED", "identity not verified")

    recharges = await get_context_client().get_recharges(customer.customer_id)
    if not recharges:
        return {
            "outcome": "no_recharges",
            "message": (
                "No recharge is recorded on this line. Say so carefully - a top-up bought through "
                "a shop or scratch card may not have been applied at all. Ask when, where and how "
                "much, then offer create_support_ticket."
            ),
        }

    recent = recharges[:5]
    failed = [r for r in recent if r.get("status") == "failed"]
    spoken = "; ".join(
        f"{r['amount']:.3f} {r.get('currency', 'TND')} via {r['channel']} on "
        f"{(r.get('created_at') or '')[:10]} ({r['status']})"
        for r in recent
    )
    if failed:
        first = failed[0]
        return {
            "outcome": "failed_recharge_found",
            "recharges": recent,
            "message": (
                f"A recharge FAILED: {first['amount']:.3f} "
                f"{first.get('currency', 'TND')} on {(first.get('created_at') or '')[:10]}. "
                f"Recent history: {spoken}. Tell the caller the attempt did not complete, "
                "apologize, and offer to redo it with top_up or open a ticket if they were "
                "already debited."
            ),
        }
    return {
        "outcome": "success",
        "recharges": recent,
        "message": (
            f"Recent recharges: {spoken}. All completed. If the caller insists one is missing, "
            "the credit may already have been spent - check with get_balance_summary - and offer "
            "create_support_ticket if it still does not add up."
        ),
    }


async def _check_network(context: RunContext, area: str) -> dict:
    """Check whether a known network incident affects the caller's area.

    Reads live incident data from the NMS/OSS service. When the service cannot be reached the
    outcome is "unavailable" - say so honestly rather than telling the caller the network is fine,
    which we would not actually know.

    Args:
        area: The caller's city, area, or neighborhood.
    """
    from clients.nms_client import get_nms_client

    language = getattr(context.session.userdata, "language", "fr") or "fr"
    # If language is an enum or object, extract the string value
    if hasattr(language, "value"):
        language = language.value
    language = str(language).lower().strip()[:2] if language else "fr"

    normalized = (area or "").strip()
    if not normalized:
        return {
            "outcome": "area_unknown",
            "did_verify": False,
            "message": "Ask the caller for their city, area, or neighborhood.",
        }

    status = await get_nms_client().get_network_status(normalized, language)
    state = status.get("status")

    if state == "unavailable":
        return {
            "outcome": "unavailable",
            "area": normalized,
            "did_verify": False,
            "message": (
                "The network supervision system could not be reached, so NO incident check "
                "was possible. Tell the caller honestly that you cannot verify the network "
                "right now and that you will follow up; do NOT claim the network is fine."
            ),
        }

    if state == "area_unknown":
        suggestions = status.get("suggestions") or []
        return {
            "outcome": "area_unknown",
            "area": normalized,
            "did_verify": False,
            "suggestions": suggestions,
            "message": (
                "This area was NOT recognised, so NOTHING was verified. You must NOT say "
                "the network is fine. Ask the caller to confirm their exact city or "
                "delegation"
                + (
                    f", suggesting one of: {', '.join(suggestions)}."
                    if suggestions
                    else "."
                )
            ),
        }

    if status.get("match") == "approximate":
        return {
            "outcome": "needs_area_confirmation",
            "area_heard": normalized,
            "candidate": status.get("verified_area"),
            "did_verify": False,
            "suggestions": status.get("suggestions") or [],
            "message": (
                "The place name was only matched approximately, so NOTHING is "
                "confirmed. Ask the caller to confirm the candidate area by name "
                "before saying anything about the network. Never say the network "
                "is fine at this stage."
            ),
        }

    outages = status.get("outages") or []
    verified_area = status.get("verified_area") or normalized
    coverage = status.get("coverage")

    if not outages:
        return {
            "outcome": "checked",
            "area": verified_area,
            "did_verify": True,
            "incident_found": False,
            "message": (
                f"Verified against the supervision system for {verified_area}: no active "
                "incident is declared. You MAY tell the caller the network is normal there. "
                "If they still have trouble, run a diagnostic or open a technical ticket."
            ),
        }

    first = outages[0]
    return {
        "outcome": "checked",
        "area": verified_area,
        "did_verify": True,
        "incident_found": True,
        "coverage": coverage,
        "severity": first.get("severity"),
        "cause": first.get("cause"),
        "description": first.get("description"),
        "affected_services": first.get("affected_services", []),
        "eta": first.get("eta"),
        "outages": outages,
        "message": (
            "A known incident affects this area. Explain to the caller in their own "
            "language what is happening using 'description', mention the affected services "
            "and the estimated restoration time when given, and do not open a duplicate "
            "ticket for the same outage. If 'description' is empty, say only that an "
            "incident is identified and being worked on - never invent a cause."
            + (
                " When coverage is 'partial', an incident exists inside the area the caller"
                " named but not necessarily at their exact location: say that an incident is"
                " reported in part of that area and ask which delegation they are in."
                if coverage == "partial"
                else ""
            )
        ),
    }


@function_tool()
async def check_network_status(context: RunContext, area: str) -> dict:
    """Check whether a known network incident affects the caller's area.

    Thin wrapper over `_check_network`, which the diagnosis tools call directly: a
    @function_tool is an SDK object, not a plain coroutine, so it cannot be invoked from another
    tool. The logic lives in the helper and is exercised by both paths.

    Args:
        area: The caller's city, area, or neighborhood.
    """
    return await _check_network(context, area)
