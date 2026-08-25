"""Derive persona instructions from the tools a persona actually owns.

The routing mandate used to be a frozen block injected into every persona, so it
could order BillingAgent to call route_to_billing -- a tool BillingAgent does not
have. Here the mandate is a PROJECTION of the registered tool set: an instruction
citing an unavailable tool is not merely discouraged, it is unrepresentable.

Everything in this module is pure (no session, no network, no SDK state), so the
whole instruction layer is unit-testable without a LiveKit room or a TTS key.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Sequence

from agents.domains import DOMAINS

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Tool names with cross-persona meaning
# --------------------------------------------------------------------------- #

CLARIFICATION_TOOL = "request_clarification"
ESCALATION_TOOL = "escalate_to_manager"
KNOWLEDGE_TOOL = "knowledge_search"
HUMAN_TRANSFER_TOOL = "transfer_to_human"
END_CALL_TOOL = "end_conversation"
LANGUAGE_SWITCH_TOOL = "switch_spoken_language"

# Every tool name the validator knows how to look for. Kept as an explicit
# catalog rather than introspected at import time, so this module stays free of
# import cycles and of side effects. scripts/persona_contract_checks.py asserts
# that the catalog covers every @function_tool in the tree, which turns a
# forgotten entry into a CI failure instead of a silent validation gap.
KNOWN_TOOL_VOCABULARY: frozenset[str] = frozenset(
    {
        # routing / flow
        "route_to_billing",
        "route_to_account_services",
        "route_to_technical",
        "request_clarification",
        "escalate_to_manager",
        "caller_refused_manager",
        "transfer_to_human",
        "end_conversation",
        "switch_spoken_language",
        "knowledge_search",
        # billing
        "get_invoice_summary",
        "get_balance_summary",
        "make_payment",
        "request_payment_deferral",
        "explain_invoice_increase",
        "check_duplicate_billing",
        "get_payment_history",
        "get_installment_plan",
        "open_billing_dispute",
        "check_dispute_status",
        "confirm_payment",
        "decline_callback",
        # account services
        "get_plan_details",
        "change_plan",
        "top_up",
        "toggle_roaming",
        "record_callback",
        "record_consent",
        # callback scheduling (AgentTask-scoped: only live while the task holds the floor)
        "accept_slot",
        "request_other_time",
        "record_sim_replacement_details",
        # technical
        "unblock_sim",
        "cancel_sim_replacement",
        "replace_sim",
        "diagnose_data_issue",
        "diagnose_sim_issue",
        "check_network_status",
        "check_activation_status",
        "activate_line",
        "get_recharge_history",
        # identity
        "verify_with_known_element",
        # ticketing
        "create_support_ticket",
        "check_customer_tickets",
        "get_ticket_state",
        "mark_ticket_resolved",
        "update_support_ticket",
        "delete_support_ticket",
    }
)


def tool_names(tools: Sequence | None, extra: Iterable[str] = ()) -> frozenset[str]:
    """Names of the given tools, plus explicitly declared remote capabilities.

    A @function_tool keeps its ``__name__``; some SDK wrappers expose ``name`` or
    ``info.name`` instead, so all three are tried in order. An object with no
    resolvable name -- typically an MCP toolset, whose tool list only exists once
    the server has been reached -- is skipped and must be declared through
    ``extra``. A name that fails to resolve can only make a mandate line absent;
    it can never raise.
    """
    names: set[str] = {name for name in extra if isinstance(name, str) and name}
    for tool in tools or ():
        candidate: str | None = None
        for attribute in ("name", "__name__"):
            value = getattr(tool, attribute, None)
            if isinstance(value, str) and value:
                candidate = value
                break
        if candidate is None:
            value = getattr(getattr(tool, "info", None), "name", None)
            if isinstance(value, str) and value:
                candidate = value
        if candidate is not None:
            names.add(candidate)
    return frozenset(names)


# --------------------------------------------------------------------------- #
# Shared instruction layers (moved VERBATIM from base_agent.py)
# --------------------------------------------------------------------------- #

# Shared closing protocol appended to every persona's instructions so ending a
# call behaves identically no matter which specialist is active.
CLOSING_PROTOCOL = (
    "\n\nEnding the call: when the caller's need is fully handled -- information "
    "delivered, a ticket created, an issue escalated, a callback scheduled, or "
    "the caller signals they are finished -- first ask, in the caller's language, "
    "whether there is anything else you can help with. If they need more, "
    "continue normally. Only once the caller clearly has nothing else, or clearly "
    "wants to leave or says goodbye, call end_conversation to close the call. "
    "Judge this from the caller's intent, not from a fixed list of keywords. "
    "Never call end_conversation while the caller still needs help, and never end "
    "without first confirming there is nothing else. When you call "
    "end_conversation, do not also speak a goodbye yourself -- the tool delivers "
    "the farewell."
)

# Resolves the contradiction between the per-persona "Never switch to another
# language" lock and the auto-injected switch_spoken_language tool: the lock
# still prevents self-initiated drift, but an EXPLICIT caller request is allowed.
LANGUAGE_SWITCH_POLICY = (
    "\n\nLanguage: keep speaking your fixed language and never drift on your own. "
    "The only exception overriding any 'never switch language' rule above: if the "
    "caller EXPLICITLY asks to continue in French, Arabic, or English, call "
    "switch_spoken_language with that language code, then continue in it."
)

# Phase 8.1: knowledge-answer abstention rule. Now appended AUTOMATICALLY to the
# personas that declare the knowledge_search capability, instead of being
# concatenated by hand in each persona (which was one more place to forget).
KNOWLEDGE_ABSTENTION_RULE = (
    "When you use the knowledge_search tool, GROUND your answer strictly in the returned passages: "
    "never guess or add facts they do not contain, and if they do not directly answer the question, "
    # NOT "reply in French". This rule is appended to personas locked to Arabic and
    # to English as well, where it instructed them to answer in a language they had
    # just been forbidden to use. Two contradictory language instructions in one
    # prompt is the most reliable way to make a model choose a third one.
    "say plainly, IN THE LANGUAGE YOU ARE SPEAKING, that you do not have that "
    "information.\n"
    "But you are TALKING on a phone call, not reading a document. Never read a passage aloud "
    "verbatim, and never use numbered or bulleted lists (no \"1- 2- 3-\"), headings, or long "
    "paragraphs. Instead, answer the way a real advisor speaks out loud: ONE or two short, natural "
    "sentences carrying only the essential point the caller needs, in their language. Do not say "
    "source codes, file names, or URLs aloud. Then, in the same breath, briefly offer more if they "
    "want it (e.g. whether they'd like the exact steps or more detail). ONLY if the caller asks for "
    "more do you give further detail or the concrete steps -- and even then keep it spoken: short, "
    "one point at a time, conversational, never a read-out list or a wall of text."
)

TTS_LANGUAGE_REMINDER = (
    "\n\nIMPORTANT: You MUST speak ONLY in the language already specified above. Never switch."
)

# A turn that promises and does not deliver is the worst failure mode on a phone
# call. This text deliberately cites NO tool name, so instruction_violations()
# can never flag it against KNOWN_TOOL_VOCABULARY.
TOOL_TIMING_POLICY = (
    "\n\nTool timing: do not announce that you are about to check, look up, or "
    "verify something. Run the tool first, then speak once with the actual "
    "answer. Never end a turn on a promise such as 'let me check that' or 'one "
    "moment'. If a result is unavailable, say so plainly in the same turn and "
    "give the next step."
)


# The anti-invention rule, on EVERY persona.
#
# KNOWLEDGE_ABSTENTION_RULE below covers only what knowledge_search returns, and it
# is appended only to personas that declare the knowledge capability -- so
# ManagerAgent, the terminal persona talking to an already-frustrated caller, was
# the one with no general grounding rule at all. Nothing in its prompt forbade
# inventing a balance, a date or an advisor's name.
#
# The last clause matters as much as the first: on a phone line the caller's own
# words arrive through a speech recogniser, so a number they "said" may be a
# number the recogniser guessed. Repeating it back as though it were verified is
# how a mis-transcription becomes a confirmed fact in the caller's mind and, one
# turn later, in an action.
GROUNDING_RULE = (
    "\n\nFacts about this caller: every specific detail you state about their "
    "account -- an amount, a date, a reference, a status, a plan name, a phone "
    "number, an advisor's name -- must come from a tool result in THIS "
    "conversation. If no tool gave it to you, say plainly that you do not have it "
    "and offer to check. Never guess, never reconstruct from memory, and never "
    "present a general fact as if it were specific to them. If a tool answered "
    "'unavailable' or 'refused', say so honestly and never fill the gap yourself. "
    "And treat what you heard as heard, not as verified: when a caller gives a "
    "number, a reference or a name, confirm it back as something to check rather "
    "than as something already established."
)


# --------------------------------------------------------------------------- #
# Derived ticketing protocol
# --------------------------------------------------------------------------- #


def ticketing_protocol(available: frozenset[str]) -> str:
    """How to drive the ticket tools this persona owns. Empty when it owns none.

    MECHANICS ONLY, never policy. Whether ticketing is mandatory (TechnicalAgent),
    optional after a transfer (ManagerAgent) or a fallback for an unresolved
    request (Billing, AccountServices) is a judgement each persona states in its
    own core. What every persona needs identically is what the OUTCOMES mean --
    that 'duplicate_candidate' forbids creating, that 'needs_selection' means ask
    which, that 'refused' means say nothing about the ticket at all.

    Deriving it is what makes adding a ticket tool to a persona safe: the guidance
    arrives with the tool instead of being copied by hand into one more core and
    slowly drifting. Before this, TechnicalAgent carried the entire block as prose
    and BillingAgent had no ticket tools precisely because nobody wanted to copy it
    again -- so a caller with an unresolved billing problem could not be given a
    ticket without first being routed to the technical department for no reason.
    """
    lines: list[str] = []

    if "check_customer_tickets" in available:
        lines.append(
            "- To see the caller's tickets, call check_customer_tickets. It is scoped to "
            "THIS caller: it can only ever return their own.\n"
        )
    if "get_ticket_state" in available:
        lines.append(
            "- When the caller gives a reference, call get_ticket_state with it.\n"
        )
    if "create_support_ticket" in available:
        lines.append(
            "- Open a ticket only for a problem that cannot be solved on this call. If "
            "create_support_ticket answers 'duplicate_candidate', do NOT create anything: "
            "give the existing reference and ask whether they want a separate ticket, and "
            "only if they say yes call it again with confirm_new true.\n"
        )
    if "mark_ticket_resolved" in available:
        lines.append(
            "- When the caller says a problem is SOLVED, or asks to close a ticket, call "
            "mark_ticket_resolved with resolution filled and ticket_id LEFT EMPTY - the tool "
            "finds their open ticket itself. On 'needs_selection', read the subjects and ask "
            "which one. On 'nothing_to_resolve', simply say they have no open ticket.\n"
        )
    if "update_support_ticket" in available:
        lines.append("- To correct a ticket's details, call update_support_ticket.\n")
    if "delete_support_ticket" in available:
        lines.append(
            "- To withdraw a ticket opened by mistake, call delete_support_ticket. If it "
            "answers 'refused' because the ticket is already resolved or closed, explain it "
            "stays in their history.\n"
        )

    if not lines:
        return ""

    return (
        "\n\nTicket tools:\n"
        + "".join(lines)
        + "- Never invent a ticket, a reference or a status. If a ticket tool answers "
        "'unavailable', say honestly you cannot reach the ticketing system right now. If it "
        "answers 'refused', never argue and never reveal anything about the ticket: ask the "
        "caller to confirm their own reference."
    )


# --------------------------------------------------------------------------- #
# Derived routing mandate
# --------------------------------------------------------------------------- #


def routing_mandate(available: frozenset[str]) -> str:
    """Routing mandate citing ONLY tools present in ``available``.

    A persona that cannot route a domain away necessarily owns it, so the very
    absence that used to produce a phantom tool call now produces an explicit
    ownership statement. A persona without escalate_to_manager is the terminal
    escalation point (the manager): it claims no domain and is pointed at
    transfer_to_human instead.
    """
    terminal = ESCALATION_TOOL not in available
    parts: list[str] = ["\n\nRouting mandate (you MUST follow this):\n"]

    for domain in DOMAINS:
        if domain.route_tool in available:
            parts.append(
                f"- If {domain.route_condition}, "
                f"call {domain.route_tool} immediately.\n"
            )
        elif not terminal:
            parts.append(
                f"- {domain.own_topics} are YOUR OWN responsibility: handle them with "
                "your own tools. Never route them away and never tell the caller you "
                "are transferring them for this.\n"
            )

    if CLARIFICATION_TOOL in available:
        parts.append(f"- If the request is ambiguous, call {CLARIFICATION_TOOL}.\n")
    else:
        parts.append(
            "- If the request is ambiguous, ask the caller ONE short question yourself, "
            "then continue.\n"
        )

    if terminal:
        parts.append(
            "- You are the FINAL escalation point: never send the caller to another "
            f"department or another number yourself. Use {HUMAN_TRANSFER_TOOL}, or the "
            "callback it schedules, or track the issue with a ticket."
        )
    else:
        parts.append(
            "- NEVER tell the caller to call a different department or number yourself. "
            "Use the route_* tool.\n"
            # Routing on the caller's CURRENT need, rather than on where they have
            # already been, is what stops "wrong department" from collapsing into
            # "escalate": a caller who reports a network fault after a billing
            # question belongs with technical, first visit or second.
            "- Route on what the caller needs RIGHT NOW. A caller may raise a second, "
            "different concern later in the call, and a concern that belongs to another "
            "department is routed there even if they have already spoken to it earlier: "
            "having visited a department once is not a reason to keep them away from it.\n"
            "- What you must NOT do is bounce them straight back to the department they "
            "have just arrived from. Work on their request first. If a routing tool "
            "answers TRANSFER REFUSED, that is final: do not announce a transfer, do not "
            "mention the refusal, and handle the request yourself as the tool instructs.\n"
            f"- A manager is the LAST resort, never the answer to \"this is not my "
            "department\". Before you even mention one you must have tried your own tools "
            "first, and then the right specialist through a route_* tool. When you "
            "genuinely cannot help, say plainly and warmly, in one short sentence, what "
            "you cannot do and why, offer what you CAN still do, and only then ask whether "
            f"they would like you to pass them to a manager. Call {ESCALATION_TOOL} with "
            "caller_agreed=true ONLY after they clearly say yes.\n"
            "- If the caller EXPLICITLY asks for a manager, a supervisor, a human or a "
            f"real person, that request IS their agreement: call {ESCALATION_TOOL} straight "
            "away with caller_agreed=true and reason=\"caller_asked_for_human\". Never ask "
            "them to confirm the thing they just asked for, and never refuse it.\n"
            "- A failed or refused identity check is NEVER by itself a reason to escalate: "
            "keep helping with everything that does not require verification, and let the "
            "identity step finish on its own.\n"
            f"- Call {ESCALATION_TOOL} immediately, without asking, ONLY if the caller is "
            "insulting, threatening, or the request looks fraudulent: pass "
            "reason=\"abuse\", reason=\"threat\" or reason=\"fraud\".\n"
            "- The route_* tools transfer the caller to the right specialist; after a "
            "SUCCESSFUL one you will NOT speak again, so do not also say goodbye yourself."
        )

    return "".join(parts)


def build_persona_instructions(
    core: str,
    available: frozenset[str],
    *,
    tts_provided: bool = True,
) -> str:
    """Assemble the full instruction block for a persona.

    Layer order reproduces the pre-refactor layout exactly
    (core [+ knowledge rule] + mandate + closing + language [+ TTS lock]), so a
    persona whose mandate was already correct receives an identical prompt.
    """
    head = core
    if KNOWLEDGE_TOOL in available:
        head = core + "\n\n" + KNOWLEDGE_ABSTENTION_RULE
    parts: list[str] = [
        head,
        ticketing_protocol(available),
        routing_mandate(available),
        GROUNDING_RULE,
        CLOSING_PROTOCOL,
        LANGUAGE_SWITCH_POLICY,
        TOOL_TIMING_POLICY,
    ]
    if tts_provided:
        parts.append(TTS_LANGUAGE_REMINDER)
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# Invariant enforcement
# --------------------------------------------------------------------------- #

STRICT_ENV_VAR = "STRICT_PERSONA_CONTRACT"


def instruction_violations(instructions: str, available: frozenset[str]) -> list[str]:
    """Known tool names cited by the instructions but not registered on the persona.

    Catches the generated layers AND the hand-written persona core, which is the
    other place where a stale tool name can hide.
    """
    return sorted(
        name
        for name in KNOWN_TOOL_VOCABULARY
        if name not in available and name in instructions
    )


def enforce_contract(persona: str, instructions: str, available: frozenset[str]) -> None:
    """Raise in CI, log loudly in production. A live call is never sacrificed."""
    violations = instruction_violations(instructions, available)
    if not violations:
        return
    detail = f"{persona} is instructed to use unavailable tools: {violations}"
    if os.getenv(STRICT_ENV_VAR) == "1":
        raise RuntimeError(detail)
    logger.error("persona contract violation - %s", detail)
