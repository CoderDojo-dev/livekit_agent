"""Demo history for conversation.agent_tool_invocations — idempotent.

WHAT THIS IS, PLAINLY
---------------------
The table is written by the LIVE worker: `attach_metrics` records one row per
finished function-tool call, attributed to the persona holding the turn. That is
the real pipeline and it needs no seeding.

But it only started recording when it was built, and it has no backfill, so on an
existing database the console's 30-day window is empty. This script gives that
window a past, so the tool views can be looked at, reviewed and demoed before the
next call comes in.

WHAT MAKES IT HONEST
--------------------
Nothing here is invented that the platform does not already have:

  * the SESSIONS are real rows from conversation.call_sessions;
  * the PERSONA on each row is the one really observed in that session, read from
    conversation.turns.active_agent — not assigned at random;
  * the TOOL NAMES are the tools that persona actually registers, copied from the
    worker's own agent classes. A BillingAgent row can only carry a tool the
    billing agent really has;
  * the TIMESTAMPS fall inside that session's real start/end window.

What IS synthetic is the shape: which of its tools a persona reached for on a
given call, how long each took, and which ones failed. Those are drawn from the
weights below. So this is a plausible past built out of real parts, and once real
calls start landing the two are indistinguishable in kind — same columns, same
attribution rule.

Run after `alembic upgrade head`:
    DATABASE_URL=... python -m seed.seed_tool_invocations
"""
from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import func, select

from persistence.engine import session_scope
from persistence.models.conversation import AgentToolInvocation, CallSession, Turn

#: Fixed so re-running on a fresh database produces the same history, and so a
#: screenshot taken today still matches the data tomorrow.
SEED = 20260826

#: The tools each persona really registers, read off the worker's agent classes.
#: A persona is only ever given a tool from its own list.
TOOLS: dict[str, tuple[str, ...]] = {
    "TriageAgent": (
        "request_clarification",
        "check_customer_tickets",
        "get_ticket_state",
        "route_to_billing",
        "route_to_technical",
        "route_to_account_services",
        "escalate_to_manager",
        "switch_spoken_language",
        "end_conversation",
    ),
    "BillingAgent": (
        "get_invoice_summary",
        "get_balance_summary",
        "get_payment_history",
        "explain_invoice_increase",
        "check_duplicate_billing",
        "open_billing_dispute",
        "check_dispute_status",
        "make_payment",
        "get_installment_plan",
        "request_payment_deferral",
        "create_support_ticket",
        "check_customer_tickets",
        "mark_ticket_resolved",
        "route_to_technical",
        "escalate_to_manager",
    ),
    "TechnicalAgent": (
        "diagnose_data_issue",
        "diagnose_sim_issue",
        "check_network_status",
        "check_activation_status",
        "unblock_sim",
        "replace_sim",
        "activate_line",
        "get_recharge_history",
        "create_support_ticket",
        "check_customer_tickets",
        "update_support_ticket",
        "mark_ticket_resolved",
        "route_to_billing",
        "escalate_to_manager",
    ),
    "AccountServicesAgent": (
        "get_plan_details",
        "change_plan",
        "toggle_roaming",
        "top_up",
        "get_balance_summary",
        "get_recharge_history",
        "get_invoice_summary",
        "create_support_ticket",
        "check_customer_tickets",
        "mark_ticket_resolved",
        "route_to_billing",
        "escalate_to_manager",
    ),
    "ManagerAgent": (
        "transfer_to_human",
        "check_customer_tickets",
        "get_ticket_state",
        "create_support_ticket",
        "end_conversation",
    ),
}

#: Relative likelihood a persona reaches for a tool. Reads follow the shape of the
#: conversations these personas actually have: a lot of looking things up, less
#: changing them. Anything unlisted falls back to 1.
WEIGHTS: dict[str, int] = {
    "request_clarification": 9,
    "check_customer_tickets": 7,
    "get_invoice_summary": 8,
    "get_balance_summary": 8,
    "diagnose_data_issue": 7,
    "check_network_status": 6,
    "get_plan_details": 6,
    "get_payment_history": 5,
    "get_recharge_history": 4,
    "route_to_billing": 4,
    "route_to_technical": 4,
    "route_to_account_services": 3,
    "create_support_ticket": 4,
    "get_ticket_state": 4,
    "top_up": 3,
    "make_payment": 2,
    "change_plan": 2,
    "toggle_roaming": 2,
    "escalate_to_manager": 2,
    "transfer_to_human": 3,
    "replace_sim": 1,
    "open_billing_dispute": 1,
    "request_payment_deferral": 1,
}

#: (median ms, spread) per tool family. A local computation answers in
#: milliseconds; anything crossing MCP or a third party takes far longer, and the
#: ticketing tools talk to GLPI.
LATENCY: dict[str, tuple[int, int]] = {
    "ticket": (1400, 900),
    "network": (900, 600),
    "diagnose": (1100, 700),
    "payment": (700, 400),
    "route": (40, 25),
    "local": (180, 120),
}

#: Tools that reach a third party fail sometimes; local ones essentially never.
FAILURE_RATE: dict[str, float] = {
    "ticket": 0.06,
    "network": 0.04,
    "diagnose": 0.03,
    "payment": 0.02,
    "route": 0.0,
    "local": 0.005,
}


def _family(tool: str) -> str:
    if "ticket" in tool:
        return "ticket"
    if "network" in tool or "activation" in tool:
        return "network"
    if tool.startswith("diagnose") or "sim" in tool or tool == "activate_line":
        return "diagnose"
    if tool in {"make_payment", "top_up", "request_payment_deferral", "get_installment_plan"}:
        return "payment"
    if tool.startswith("route_") or tool in {"escalate_to_manager", "transfer_to_human"}:
        return "route"
    return "local"


def _duration_ms(rng: random.Random, tool: str) -> int | None:
    # 1 in 25 has no duration, the way a tool raising StopResponse produces no
    # output row for the worker to measure against.
    if rng.random() < 0.04:
        return None
    median, spread = LATENCY[_family(tool)]
    return max(5, int(rng.gauss(median, spread)))


def seed() -> None:
    """Insert a plausible tool history over the real sessions. Safe to re-run."""
    rng = random.Random(SEED)

    with session_scope() as session:
        existing = session.scalar(select(func.count()).select_from(AgentToolInvocation)) or 0
        if existing:
            print(f"tool invocations already present ({existing} rows) - nothing to do")
            return

        # The real personas observed per real session.
        pairs = session.execute(
            select(Turn.session_id, Turn.active_agent)
            .where(Turn.active_agent.isnot(None), Turn.active_agent != "")
            .distinct()
        ).all()
        if not pairs:
            print("no attributed turns to build a history from - nothing to do")
            return

        windows = {
            row.id: (row.start_time, row.end_time)
            for row in session.execute(
                select(CallSession.id, CallSession.start_time, CallSession.end_time)
            ).all()
        }

        rows: list[AgentToolInvocation] = []
        for session_id, persona in pairs:
            catalogue = TOOLS.get(persona)
            if not catalogue:
                continue  # a persona this script has no tool list for is skipped, not guessed at
            window = windows.get(session_id)
            if window is None or window[0] is None:
                continue
            start, end = window
            span = max(30, int(((end or start) - start).total_seconds()))

            weights = [WEIGHTS.get(tool, 1) for tool in catalogue]
            for _ in range(rng.randint(2, 7)):
                tool = rng.choices(catalogue, weights=weights, k=1)[0]
                family = _family(tool)
                rows.append(
                    AgentToolInvocation(
                        session_id=session_id,
                        agent=persona,
                        tool_name=tool,
                        status="failed"
                        if rng.random() < FAILURE_RATE[family]
                        else "succeeded",
                        duration_ms=_duration_ms(rng, tool),
                        occurred_at=start + timedelta(seconds=rng.randint(5, span)),
                    )
                )

        session.add_all(rows)
        print(f"seeded {len(rows)} tool invocations across {len(pairs)} (session, persona) pairs")


if __name__ == "__main__":
    seed()
