"""Pure cause ranking for connectivity and SIM complaints (UC-SUP-01, UC-SUP-04).

No I/O, no LiveKit, no network - the tools gather the signals, this decides what they mean. That
split is what makes the interesting half unit-testable: "a blocked line outranks an exhausted
data bundle" is an assertion you can write, and a facade that always ends in a ticket is not.

WHAT THIS REPLACES
------------------
`diagnose_data_issue` read the prepaid balance and returned prose advising the model to offer a
ticket. Every connectivity complaint therefore became a ticket, including the ones the platform
could already explain. The signals were there; nothing read them together.

TWO RULES THIS FILE OBEYS
-------------------------
1. **Ranked, not listed.** The caller wants the reason, not six candidates. Causes come back
   ordered, strongest first, and the agent leads with the first one.
2. **Graded, never overstated.** `CERTAIN` means the signal alone explains the symptom (a
   terminated line cannot carry traffic). `LIKELY` means it usually does. `POSSIBLE` means it is
   worth trying. The agent is instructed to speak the grade, so a guess never lands as a fact -
   which is the failure mode that makes a caller trust nothing you say afterwards.
"""
from __future__ import annotations

from dataclasses import dataclass

CERTAIN = "certain"
LIKELY = "likely"
POSSIBLE = "possible"

# What the agent should DO about a cause. Kept as codes rather than prose so the tool layer owns
# the wording and this module stays language-free.
REMEDY_ESCALATE = "escalate"
REMEDY_UNBLOCK_SIM = "unblock_sim"
REMEDY_REACTIVATE = "reactivate_or_settle"
REMEDY_ACTIVATE_LINE = "activate_line"
REMEDY_WAIT_OUTAGE = "wait_for_outage"
REMEDY_TOP_UP = "top_up"
REMEDY_BUY_DATA = "buy_data_bundle"
REMEDY_ENABLE_ROAMING = "enable_roaming"
REMEDY_AWAIT_SIM = "await_sim_delivery"
REMEDY_AWAIT_PROVISIONING = "await_provisioning"
REMEDY_RESET_EQUIPMENT = "reset_equipment"
REMEDY_CHECK_SIM_SEATING = "check_sim_seating"


@dataclass(frozen=True)
class Cause:
    """One candidate explanation, with how sure we are and what to do about it."""

    code: str
    confidence: str
    detail: str
    remedy: str


_RANK = {CERTAIN: 0, LIKELY: 1, POSSIBLE: 2}


def _line_causes(signals: dict) -> list[Cause]:
    """Causes that follow from the line's own state. These outrank everything else.

    A line that is not in service does not have a connectivity problem - it has a line problem,
    and every other signal is noise until it is resolved.
    """
    status = (signals.get("line_status") or "").upper()
    if status == "TERMINATED":
        return [Cause(
            "LINE_TERMINATED", CERTAIN,
            "the line is terminated and cannot carry traffic",
            REMEDY_ESCALATE,
        )]
    if status == "BLOCKED":
        return [Cause(
            "LINE_BLOCKED", CERTAIN,
            "the line is blocked",
            REMEDY_UNBLOCK_SIM,
        )]
    if status == "SUSPENDED":
        return [Cause(
            "LINE_SUSPENDED", CERTAIN,
            "the line is suspended",
            REMEDY_REACTIVATE,
        )]
    if status == "PENDING_ACTIVATION":
        return [Cause(
            "LINE_PENDING_ACTIVATION", CERTAIN,
            "the line has not been activated yet",
            REMEDY_ACTIVATE_LINE,
        )]
    return []


def _outage_cause(network: dict | None) -> list[Cause]:
    """The network-side half, graded by how well the outage covers the caller's area."""
    if not network or not network.get("incident_found"):
        return []
    coverage = network.get("coverage")
    description = network.get("description") or "a network incident is in progress"
    if coverage == "partial":
        # An incident exists somewhere inside the area the caller named, not necessarily where
        # they are standing. Asserting it would be wrong for whoever is outside the affected part.
        return [Cause(
            "NETWORK_OUTAGE_PARTIAL", LIKELY,
            f"{description} (affecting part of the area)",
            REMEDY_WAIT_OUTAGE,
        )]
    return [Cause("NETWORK_OUTAGE", CERTAIN, description, REMEDY_WAIT_OUTAGE)]


def _balance_causes(signals: dict) -> list[Cause]:
    """Prepaid exhaustion. Flagged by the reader only for prepaid lines, never for postpaid."""
    causes: list[Cause] = []
    if signals.get("data_exhausted"):
        remaining = signals.get("data_remaining_mb")
        causes.append(Cause(
            "DATA_EXHAUSTED", CERTAIN,
            f"the data bundle is spent ({remaining} MB left)",
            REMEDY_BUY_DATA,
        ))
    if signals.get("credit_exhausted"):
        causes.append(Cause(
            "CREDIT_EXHAUSTED", CERTAIN,
            f"the prepaid credit is spent ({signals.get('credit')} "
            f"{signals.get('credit_currency', 'TND')} left)",
            REMEDY_TOP_UP,
        ))
    return causes


def _in_flight_causes(signals: dict) -> list[Cause]:
    """Work already under way on this line that would explain the symptom by itself."""
    causes: list[Cause] = []
    sim_status = signals.get("sim_order_status")
    if sim_status in ("requested", "shipped"):
        causes.append(Cause(
            "SIM_REPLACEMENT_IN_FLIGHT", LIKELY,
            f"a replacement SIM is {sim_status} and not yet in service",
            REMEDY_AWAIT_SIM,
        ))
    pending = signals.get("pending_provisioning")
    if pending:
        causes.append(Cause(
            "PROVISIONING_IN_PROGRESS", POSSIBLE,
            f"a {pending} request is still being applied",
            REMEDY_AWAIT_PROVISIONING,
        ))
    return causes


def rank_connectivity_causes(
    signals: dict,
    network: dict | None = None,
    *,
    abroad: bool = False,
) -> list[Cause]:
    """Rank what is most likely behind "my internet does not work" (UC-SUP-01).

    ``abroad`` is only ever True when the caller SAID so. Roaming being off is not a defect on a
    line sitting in Tunis, and offering to enable it there would be noise.
    """
    causes = _line_causes(signals)
    if causes:
        return causes  # nothing below matters until the line is in service

    causes.extend(_outage_cause(network))
    causes.extend(_balance_causes(signals))

    if abroad and not signals.get("roaming_enabled"):
        causes.append(Cause(
            "ROAMING_DISABLED", CERTAIN,
            "roaming is switched off and the caller is abroad",
            REMEDY_ENABLE_ROAMING,
        ))

    causes.extend(_in_flight_causes(signals))

    # The honest fallback. Not a shrug: the RAG corpus carries real router/wifi procedures, and
    # the equipment genuinely is the most common cause once the account side is clean.
    causes.append(Cause(
        "EQUIPMENT_OR_DEVICE", POSSIBLE,
        "no account or network fault was found; the device or router is the likely cause",
        REMEDY_RESET_EQUIPMENT,
    ))
    return sorted(causes, key=lambda cause: _RANK[cause.confidence])


def rank_sim_causes(signals: dict, network: dict | None = None) -> list[Cause]:
    """Rank what is most likely behind "my SIM is not recognized" (UC-SUP-04).

    A different symptom from "no internet" and so a different ranking: a handset that cannot see
    the SIM at all is telling you about the SIM or the slot, not about a data bundle. Balance is
    deliberately NOT considered - an empty prepaid account still registers on the network, and
    offering a top-up here would send the caller to buy credit that fixes nothing.
    """
    causes = _line_causes(signals)
    if causes:
        return causes

    causes.extend(_in_flight_causes(signals))

    # A total outage can present as "no service", which a caller reasonably describes as the SIM
    # not working. Worth naming, below the SIM-side causes.
    for cause in _outage_cause(network):
        causes.append(Cause(cause.code, LIKELY, cause.detail, cause.remedy))

    causes.append(Cause(
        "SIM_SEATING_OR_DEVICE", POSSIBLE,
        "the SIM may be badly seated, dirty, or the handset may be the problem",
        REMEDY_CHECK_SIM_SEATING,
    ))
    return sorted(causes, key=lambda cause: _RANK[cause.confidence])


def primary(causes: list[Cause]) -> Cause | None:
    """The one cause to lead with, or None when there is nothing to say."""
    return causes[0] if causes else None
