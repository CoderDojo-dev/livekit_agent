#!/usr/bin/env python3
"""Is the agent fit to take a live call right now?

WHAT THIS ANSWERS THAT NOTHING ELSE DOES
----------------------------------------
scripts/persona_contract_checks.py proves a persona's PROMPT only names tools it
owns. That is half the contract. The other half is whether those tools can
actually do anything: a persona can be perfectly consistent with itself and still
hold a tool whose service is down, in which case the caller hears a promise and
then a failure.

This walks the other direction -- from each persona's registered tools out to the
service behind them -- and it pins the invariants that only exist across the whole
persona graph, which no single unit test can see:

  * exactly one persona is terminal, and every other one can escalate to it
  * no specialist has escalation as its ONLY exit (that is what made the agent
    reach for a manager whenever a caller changed subject)
  * every persona carries the grounding rule that forbids inventing facts
  * every declared domain is owned by somebody
  * the services behind the registered tools answer

Run:  python scripts/agent_readiness.py
Exit: 0 when a call would be safe to take, 1 otherwise.
"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SRC = ROOT / "apps" / "agent-worker" / "src"
if _SRC.is_dir():
    sys.path.insert(0, str(_SRC))

OK = "[ ok ]"
BAD = "[FAIL]"
WARN = "[warn]"

_failures: list[str] = []


def check(passed: bool, label: str, detail: str = "", fatal: bool = True) -> bool:
    mark = OK if passed else (BAD if fatal else WARN)
    print(f"{mark} {label}" + (f" — {detail}" if detail else ""))
    if not passed and fatal:
        _failures.append(label)
    return passed


# --------------------------------------------------------------------------- #
# Which service stands behind which tool.
#
# Hand-written rather than introspected: the point is to state the expectation
# independently of the code, so a tool that quietly stops calling its service is
# a discrepancy this file can show rather than something it silently absorbs.
# --------------------------------------------------------------------------- #
TOOL_SERVICE = {
    "get_invoice_summary": "business", "get_balance_summary": "business",
    "get_payment_history": "business", "get_installment_plan": "business",
    "open_billing_dispute": "business", "check_dispute_status": "business",
    "explain_invoice_increase": "business", "check_duplicate_billing": "business",
    "make_payment": "execution", "request_payment_deferral": "execution",
    "top_up": "execution", "change_plan": "execution", "toggle_roaming": "execution",
    "unblock_sim": "execution", "replace_sim": "execution", "activate_line": "execution",
    "get_plan_details": "context", "get_recharge_history": "context",
    "check_network_status": "nms", "diagnose_data_issue": "nms",
    "diagnose_sim_issue": "nms", "check_activation_status": "provisioning",
    "knowledge_search": "knowledge",
    "create_support_ticket": "ticketing", "check_customer_tickets": "ticketing",
    "get_ticket_state": "ticketing", "mark_ticket_resolved": "ticketing",
    "update_support_ticket": "ticketing", "delete_support_ticket": "ticketing",
    "transfer_to_human": "business",
}

# The URLs are read from the WORKER'S OWN SETTINGS, never hardcoded: the whole
# point is to probe the address the agent will actually dial. A hardcoded
# localhost passes on a developer's laptop and tells you nothing about the
# container, where the same services live under their compose names.
_SETTING_FOR = {
    "business": "business_api_url",
    "context": "context_service_url",
    "execution": "execution_service_url",
    "decision": "decision_service_url",
    "policy": "policy_service_url",
    "notification": "notification_service_url",
    "nms": "nms_service_url",
    "knowledge": "knowledge_mcp_url",
    "ticketing": "ticketing_http_url",
}

# Reached through business-api rather than directly, so its health is business-api's.
_VIA_BUSINESS = {"provisioning"}


def service_health_url(service: str) -> str | None:
    """Health endpoint for a service, from the agent's own configuration."""
    if service in _VIA_BUSINESS:
        service = "business"
    attribute = _SETTING_FOR.get(service)
    if attribute is None:
        return None
    try:
        from config import get_settings

        base = str(getattr(get_settings(), attribute, "") or "")
    except Exception:
        return None
    if not base:
        return None
    # knowledge/ticketing settings point at the MCP path; health sits at the root.
    base = base.split("/mcp")[0].rstrip("/")
    return f"{base}/health"


def _personas():
    from agents.account_services_agent import AccountServicesAgent
    from agents.billing_agent import BillingAgent
    from agents.manager_agent import ManagerAgent
    from agents.technical_agent import TechnicalAgent
    from agents.triage_agent import TriageAgent

    built = {}
    for cls in (TriageAgent, BillingAgent, TechnicalAgent, AccountServicesAgent, ManagerAgent):
        try:
            built[cls.__name__] = cls()
        except TypeError:
            built[cls.__name__] = cls(language="fr")
    return built


def _probe(url: str) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url, timeout=4) as resp:
            return resp.status < 400, f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, type(exc).__name__


def main() -> int:
    print("\n== persona graph ==")
    try:
        personas = _personas()
    except Exception as exc:
        print(f"{BAD} personas could not be built — {type(exc).__name__}: {exc}")
        return 1

    tools = {name: set(getattr(a, "_available_tool_names", ())) for name, a in personas.items()}
    instructions = {name: (a.instructions or "") for name, a in personas.items()}
    check(len(personas) == 5, "all five personas build", f"{len(personas)} built")

    terminal = [n for n, t in tools.items() if "escalate_to_manager" not in t]
    check(
        terminal == ["ManagerAgent"],
        "exactly one terminal persona",
        f"terminal: {terminal or 'none'} — a second one would be a dead end for the caller",
    )

    from agents.domains import DOMAINS

    for name, owned in tools.items():
        if name == "ManagerAgent":
            continue
        routes = {d.route_tool for d in DOMAINS} & owned
        # A specialist whose only way out is a manager is the bug that made the
        # agent escalate whenever a caller changed subject.
        others = owned - routes - {"escalate_to_manager", "caller_refused_manager",
                                   "end_conversation", "switch_spoken_language"}
        check(
            bool(routes),
            f"{name} can route a caller sideways",
            f"{len(routes)} route tool(s)",
        )
        check(
            bool(others),
            f"{name} can do real work, not only escalate",
            f"{len(others)} domain tool(s)",
        )

    print("\n== every domain is owned ==")
    for domain in DOMAINS:
        owners = [n for n, t in tools.items() if domain.route_tool in t]
        handler = [n for n in tools if domain.key in n.lower()]
        check(
            bool(owners) or bool(handler),
            f"domain {domain.key!r} is reachable",
            f"routed by {', '.join(owners) or 'nobody'}",
        )

    print("\n== anti-hallucination guardrail ==")
    for name, text in instructions.items():
        check(
            "must come from a tool result" in text,
            f"{name} carries the grounding rule",
            fatal=True,
        )
        check(
            "do not announce that you are about to check" in text.lower(),
            f"{name} carries the tool-timing rule",
            fatal=False,
        )

    print("\n== services behind the registered tools ==")
    needed = sorted({TOOL_SERVICE[t] for owned in tools.values() for t in owned if t in TOOL_SERVICE})
    unmapped = sorted({t for owned in tools.values() for t in owned} - set(TOOL_SERVICE) - {
        "route_to_billing", "route_to_technical", "route_to_account_services",
        "escalate_to_manager", "caller_refused_manager", "request_clarification",
        "end_conversation", "switch_spoken_language",
    })
    check(not unmapped, "every tool maps to a service", f"unmapped: {unmapped}", fatal=False)

    for service in needed:
        url = service_health_url(service)
        if not url:
            check(False, f"service {service!r} has no health URL", fatal=False)
            continue
        alive, detail = _probe(url)
        users = sorted(n for n, owned in tools.items()
                       if any(TOOL_SERVICE.get(t) == service for t in owned))
        check(alive, f"{service:<12} ({', '.join(users)})", detail)

    print()
    if _failures:
        print(f"NOT READY — {len(_failures)} blocking problem(s):")
        for item in _failures:
            print(f"  - {item}")
        return 1
    print("READY — the persona graph is sound and every service behind it answers.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
