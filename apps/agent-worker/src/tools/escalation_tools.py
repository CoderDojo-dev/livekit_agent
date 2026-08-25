"""Deterministic, interruption-safe manager escalation."""

from __future__ import annotations

import logging

from agents.domains import skill_tag_for_persona
from agents.manager_agent import ManagerAgent
from config.language_policy import spoken_line
from livekit.agents import Agent, RunContext, function_tool

from observability_kit import incr_escalation
from tools.escalation_policy import EscalationPolicy, decide
from tools.voice_flow import current_chat_ctx, handoff_with_message

logger = logging.getLogger(__name__)

_POLICY = EscalationPolicy()
_MAX_OFFERS = 3

_OFFER_FIRST = {
    "fr": "Do not transfer yet. In ONE short French sentence, say plainly what you cannot "
          "do, then ask if they would like to speak with a manager. Wait for their answer.",
    "ar": "Do not transfer yet. In ONE short Arabic sentence, say plainly what you cannot "
          "do, then ask if they would like to speak with a manager. Wait for their answer.",
    "en": "Do not transfer yet. In ONE short English sentence, say plainly what you cannot "
          "do, then ask if they would like to speak with a manager. Wait for their answer.",
}

_KEEP_HELPING = {
    "fr": "Pas de problème. Je continue à vous aider. Dites-moi ce dont vous avez besoin.",
    "ar": "لا مشكلة. سأستمر في مساعدتك. أخبرني بما تحتاجه.",
    "en": "No problem. I will keep helping you. Tell me what you need.",
}


def _resolve_language(context: RunContext) -> str:
    user_data = getattr(context.session, "userdata", None)
    if user_data is not None:
        lang = getattr(user_data, "language", "fr")
        val = getattr(lang, "value", lang)
        if isinstance(val, str) and val.lower().strip()[:2] in {"fr", "ar", "en"}:
            return val.lower().strip()[:2]
    return "fr"


_MANAGER_LINES = {
    "fr": "Je comprends. Je vous transfère à un conseiller qui va poursuivre avec vous.",
    "ar": "أتفهم ذلك. سأحوّلك إلى مستشار سيتابع معك.",
    "en": "I understand. I'm transferring you to an advisor who will continue with you.",
}

# Advisor skill required for a human transfer, derived from the persona that escalates.
# session_state.current_persona_skill_tag defaults to "general" and was never assigned
# anywhere, so every escalation used to claim a generalist advisor whatever the domain.
# The mapping itself lives in agents.domains, next to the domains it mirrors, so the
# escalation path and the callback path cannot answer differently for one persona.


def _skill_tag_for(context: RunContext) -> str:
    """Skill tag of the persona currently escalating ("general" for triage/unknown)."""
    current = getattr(context.session, "current_agent", None)
    return skill_tag_for_persona(type(current).__name__)


_HARD_FAILURE = {
    "fr": "Je comprends. Malheureusement, je ne peux pas vous transférer pour le moment. "
          "Veuillez rappeler plus tard ou contacter notre service client par un autre canal.",
    "ar": "أتفهم ذلك. لسوء الحظ، لا يمكنني تحويلك في الوقت الحالي. "
          "يرجى الاتصال لاحقًا أو الاتصال بخدمة العملاء عبر قناة أخرى.",
    "en": "I understand. Unfortunately, I cannot transfer you right now. "
          "Please call back later or contact our customer service through another channel.",
}


# The caller said the words: "put me through to a manager", "I want to speak to a
# human", "passez-moi un responsable". Distinct from every other reason because it
# is the ONLY one that is self-consenting - the caller is not being offered a
# transfer, they are asking for one. Deliberately NOT the default value of
# ``reason``: a bare escalate_to_manager() call must never be read as consent.
CALLER_REQUESTED = "caller_asked_for_human"


@function_tool()
async def escalate_to_manager(
    context: RunContext,
    reason: str = "",
    caller_agreed: bool = False,
) -> Agent | str:
    """Hand the call over to a manager.

    Call this when:
      - the caller EXPLICITLY asked for a manager, a supervisor or a human:
        reason="caller_asked_for_human" (their request is itself the agreement,
        so this transfers immediately and is never refused);
      - you offered a manager and the caller said yes: caller_agreed=true;
      - the caller is abusive, threatening or the request looks fraudulent:
        reason="abuse" / "threat" / "fraud", caller_agreed may stay false.

    Otherwise the tool does NOT transfer: it returns an instruction to explain
    what you cannot do and to ask the caller first.
    """
    user_data = context.session.userdata
    trigger = decide(user_data, reason)

    # An explicit request outranks everything below it. It used to fall into the
    # offer gate, where a caller who had just said "put me through to a manager"
    # was asked whether they would like a manager - and a caller who had declined
    # one earlier in the call could never obtain one afterwards, because
    # user_refused_manager latched for the rest of the session.
    caller_requested = reason.strip().lower() == CALLER_REQUESTED
    if caller_requested:
        user_data.user_refused_manager = False
        logger.info("escalation on explicit caller request")

    if (
        not caller_agreed
        and not caller_requested
        and trigger not in {"abuse", "threat", "fraud", "legal"}
    ):
        language = _resolve_language(context)
        if getattr(user_data, "user_refused_manager", False):
            return spoken_line(_KEEP_HELPING, language)
        if getattr(user_data, "offer_count", 0) >= _MAX_OFFERS:
            logger.info("escalation hard-failure (reason=%s, offers exhausted)", trigger or "unspecified")
            return spoken_line(_HARD_FAILURE, language)
        user_data.offer_count += 1
        logger.info("escalation deferred (reason=%s, offer %d/%d)",
                     trigger or "unspecified", user_data.offer_count, _MAX_OFFERS)
        return _OFFER_FIRST.get(language, _OFFER_FIRST["fr"])

    # An explicit request is the strongest signal there is about WHY this call was
    # escalated, and decide() cannot see it - it only reads accumulated frustration
    # and failure counters. Without this the metric and the audit row would both
    # file "the caller asked for a human" under "unspecified".
    if caller_requested and not trigger:
        trigger = CALLER_REQUESTED

    user_data.current_persona_skill_tag = _skill_tag_for(context)
    user_data.human_transfer_announced = True

    # The escalation counter had no caller anywhere: the instrument was declared and never
    # incremented, so the dashboard panel could only ever read "No data". Counted HERE, at the
    # point the handoff is committed - after the consent gate and the offer budget, so an
    # escalation that was merely OFFERED is not counted as one that happened.
    incr_escalation(trigger or "unspecified")

    next_agent = ManagerAgent(chat_ctx=current_chat_ctx(context), language=_resolve_language(context))

    writer = getattr(user_data, "conversation_writer", None)
    if writer is not None:
        customer = getattr(user_data, "customer_context", None)
        try:
            writer.record_escalation(
                trigger=trigger,
                target="manager_agent",
                dossier={
                    "consecutive_negative_turns": getattr(user_data, "consecutive_negative_turns", 0),
                    "identity_verified": getattr(user_data, "identity_verified", False),
                    "clarification_attempts": getattr(user_data, "clarification_attempts", 0),
                },
                customer_id=customer.customer_id if customer else None,
            )
        except Exception as exc:
            logger.warning("escalation record skipped: %s", exc)

    return await handoff_with_message(
        context,
        next_agent,
        spoken_line(_MANAGER_LINES, _resolve_language(context)),
        language=_resolve_language(context),
        loop_guard=False,
    )


@function_tool()
async def caller_refused_manager(context: RunContext) -> str:
    """The caller does NOT want to speak with a manager. Acknowledge and continue helping."""
    user_data = context.session.userdata
    user_data.user_refused_manager = True
    user_data.can_hardfail = False
    user_data.should_offer_escalation = False
    language = _resolve_language(context)
    logger.info("caller refused manager; will not offer again")
    return spoken_line(_KEEP_HELPING, language)
