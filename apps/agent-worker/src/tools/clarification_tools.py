"""Deterministic, interruption-safe clarification and escalation.

The first clarification is spoken directly, then StopResponse terminates the
tool-only turn without creating an empty LLM-to-TTS stream. A failed clarification
never FORCES a transfer: it offers one, and only after a different approach has
been tried.
"""
from __future__ import annotations

from config.language_policy import spoken_line
from livekit.agents import Agent, RunContext, function_tool

from tools.escalation_policy import decide
from tools.escalation_tools import _MAX_OFFERS, _OFFER_FIRST, _resolve_language, escalate_to_manager
from tools.voice_flow import say_and_stop

_OFFER_CLARIFY = {
    "fr": "Do not transfer yet. Tell the caller plainly you are having trouble understanding, "
          "then ask if they would like to speak with a manager. Wait for their answer.",
    "ar": "Do not transfer yet. Tell the caller plainly you are having trouble understanding, "
          "then ask if they would like to speak with a manager. Wait for their answer.",
    "en": "Do not transfer yet. Tell the caller plainly you are having trouble understanding, "
          "then ask if they would like to speak with a manager. Wait for their answer.",
}

# Attempt three changes STRATEGY, it does not reach for a human.
#
# Three failed clarifications usually means the QUESTION failed, not the caller.
# On a phone line the words arrive through a speech recogniser, so the common
# cause is a mis-transcribed place name, reference or number -- and offering a
# manager for that escalates a caller who never needed one, over a problem a
# closed question or a spelled-out reference would have solved. The human offer
# still comes, one attempt later, if the different approach also fails.
_TRY_DIFFERENTLY = (
    "Do NOT offer a transfer and do NOT repeat your previous question. Something in "
    "what you heard is probably mis-transcribed rather than unclear. Change "
    "approach: ask a CLOSED question they can answer with yes or no, or offer two "
    "concrete options to choose between, or ask them to spell the word or say the "
    "digits one by one. Stay warm and brief, and never suggest the problem is theirs."
)

# The attempt at which a different approach is tried, and the one at which a human
# is first offered. They are deliberately separate numbers.
_RETRY_DIFFERENTLY_AT = 3
_OFFER_HUMAN_AT = 4


@function_tool()
async def request_clarification(
    context: RunContext,
    question: str,
) -> Agent | str | None:
    """Ask one clarification, escalating the STRATEGY before escalating the call.

    attempts 1-2  ask the question as given
    attempt  3    change approach (closed question, options, spell it out)
    attempt  4+   only now offer a human, and only by asking first
    """
    user_data = context.session.userdata
    user_data.clarification_attempts += 1
    user_data._clarification_pending = True

    # A different question first; a human only if that fails too.
    if user_data.clarification_attempts == _RETRY_DIFFERENTLY_AT:
        return _TRY_DIFFERENTLY

    if user_data.clarification_attempts >= _OFFER_HUMAN_AT:
        language = _resolve_language(context)
        trigger = decide(user_data)
        if not trigger or trigger == "frustration":
            if not getattr(user_data, "user_refused_manager", False) and getattr(user_data, "offer_count", 0) < _MAX_OFFERS:
                user_data.offer_count += 1
                return _OFFER_FIRST.get(language, _OFFER_FIRST["fr"])
        if trigger == "clarify_fail":
            return spoken_line(_OFFER_CLARIFY, language)
        return await escalate_to_manager(context, reason=trigger, caller_agreed=False)

    normalized = (question or "").strip()
    if not normalized:
        normalized = "Pouvez-vous préciser votre demande, s'il vous plaît ?"

    await say_and_stop(context, normalized)

    return None
