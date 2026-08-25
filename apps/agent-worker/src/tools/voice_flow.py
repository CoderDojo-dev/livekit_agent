"""Interruption-safe primitives for tool speech and agent handoffs.

Tool-only LLM turns can produce an empty text stream. Speaking explicitly avoids
passing that empty stream into TTS. Every explicit speech is also bounded so a
provider or playback failure cannot hold the session forever.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from livekit.agents import RunContext
from livekit.agents.llm.tool_context import StopResponse
from livekit.agents.types import NOT_GIVEN, NotGiven, NotGivenOr

logger = logging.getLogger(__name__)

DEFAULT_SPEECH_TIMEOUT_S = 20.0

MAX_HANDOFFS_PER_CALL = 4

# Caller turns a persona must actually SPEND with the caller before it is allowed
# to send them back to the persona they just arrived from. One turn is the reply
# to the transition line itself and carries no new information, so a bounce-back
# on it is always the ping-pong failure and never a real second concern.
MIN_TURNS_BEFORE_RETURN = 2

# A refused handoff is answered with an INSTRUCTION to the model, not with a
# canned sentence spoken at the caller.
#
# The previous behaviour spoke "you have been transferred several times, I must
# close this call" and then did not close anything - the tool returned None and
# the call carried on, so the one thing the caller had just been told was false.
# It also fired on a purely mechanical condition (two routing tool calls inside a
# single caller turn), where the caller had done nothing to deserve being told
# anything at all.
#
# These strings are returned as ordinary tool output, in the same style as the
# escalation offer gate: the model reads them, keeps the floor, and says
# something appropriate in the caller's language. Deterministic REFUSAL, natural
# RECOVERY - the mechanism is what must not be left to the model, not the words.
_REFUSAL_DIRECTIVES = {
    "bounce_back": (
        "TRANSFER REFUSED: the caller has just come from that department and you have not "
        "yet worked on their request. Do not announce a transfer and do not mention this "
        "refusal. Handle what they asked with your own tools. If it is genuinely outside "
        "what you can do, say in one short sentence what you cannot do, then offer what "
        "you CAN do."
    ),
    "same_turn": (
        "TRANSFER ALREADY IN PROGRESS on this turn: do not call another routing tool. "
        "Say nothing about transfers and continue the conversation normally."
    ),
    "budget": (
        "TRANSFER REFUSED: this caller has already been transferred "
        f"{MAX_HANDOFFS_PER_CALL} times and must not be transferred between departments "
        "again. Do not announce a transfer. Help them yourself with your own tools. Only "
        "if that is impossible, explain plainly in one sentence what you cannot do and ask "
        "whether they would like to be put through to a manager."
    ),
}


def _agent_name(agent: Any) -> str:
    """Class name of an agent instance, or an empty string when it has none."""
    return type(agent).__name__ if agent is not None else ""


def _handoff_refusal_reason(session_state: Any, target_name: str) -> str | None:
    """Return the key of the rule that forbids this handoff, or ``None`` to allow it.

    The rules are deliberately narrow. Routing a caller to a specialist they have
    already spoken to is NORMAL - a caller with a network fault and an invoice
    question belongs in two departments, and one of the two visits is necessarily
    a return. What is pathological is the immediate BOUNCE: arriving somewhere and
    being sent straight back without a word of work in between, which is the loop
    the caller experiences as "d'accord, je vous passe l'agent X" repeated at them.
    """
    caller_turn_index = getattr(session_state, "caller_turn_index", 0)

    if getattr(session_state, "handoff_count", 0) >= MAX_HANDOFFS_PER_CALL:
        return "budget"

    if getattr(session_state, "last_handoff_turn", -1) == caller_turn_index:
        return "same_turn"

    # trail[-1] is the persona speaking now; trail[-2] is the one it arrived from.
    trail = getattr(session_state, "agent_trail", None) or []
    previous = trail[-2] if len(trail) >= 2 else None
    if target_name and target_name == previous:
        entered_on = getattr(session_state, "turn_entered_current_agent", 0)
        if caller_turn_index - entered_on < MIN_TURNS_BEFORE_RETURN:
            return "bounce_back"

    return None


def _record_handoff(session_state: Any, from_agent: str, to_agent: str) -> None:
    """Record one handoff on the session state, ignoring callers that lack one."""
    if session_state is None:
        return
    session_state.handoff_count = getattr(session_state, "handoff_count", 0) + 1
    caller_turn_index = getattr(session_state, "caller_turn_index", 0)
    session_state.last_handoff_turn = caller_turn_index
    session_state.turn_entered_current_agent = caller_turn_index

    trail = getattr(session_state, "agent_trail", None)
    if trail is None:
        trail = []
        session_state.agent_trail = trail
    # Seed with the persona that is handing over, so the trail always begins at
    # the entry persona and trail[-2] is a real "came from" for every hop.
    if not trail and from_agent:
        trail.append(from_agent)
    trail.append(to_agent)

    # Keep the advisor skill in step with whoever is now speaking. Both human
    # paths read this field -- the escalation dossier ("who should take this
    # caller") and the callback negotiation ("whose availability do we offer") --
    # and it used to be written in exactly one place, escalate_to_manager. A
    # callback arranged without an escalation therefore always searched the
    # generalist pool, whatever the caller's problem was.
    from agents.domains import skill_tag_for_persona  # local: avoids an import cycle

    session_state.current_persona_skill_tag = skill_tag_for_persona(to_agent)


def current_chat_ctx(context: RunContext) -> Any | None:
    """Return the current agent chat context so handoffs preserve conversation history."""
    current_agent = getattr(context.session, "current_agent", None)
    return getattr(current_agent, "chat_ctx", None)


def _interrupt_speech(speech: Any) -> None:
    """Best-effort cleanup compatible with current and older SpeechHandle signatures."""
    interrupt = getattr(speech, "interrupt", None)
    if not callable(interrupt):
        return

    try:
        interrupt(force=True)
    except TypeError:
        interrupt()
    except Exception:
        pass


async def say_and_wait(
    session: Any,
    text: str,
    *,
    allow_interruptions: bool,
    timeout_s: float = DEFAULT_SPEECH_TIMEOUT_S,
) -> Any:
    """Speak, await completion/interruption, and bound the playback lifecycle."""
    message = (text or "").strip()
    if not message:
        raise ValueError("refusing to create an empty speech stream")

    speech = session.say(message, allow_interruptions=allow_interruptions)
    speech_task = asyncio.ensure_future(speech)

    try:
        await asyncio.wait_for(asyncio.shield(speech_task), timeout=timeout_s)
    except BaseException:
        _interrupt_speech(speech)
        await asyncio.gather(speech_task, return_exceptions=True)
        raise

    return speech


async def say_and_stop(
    context: RunContext,
    text: str,
    *,
    timeout_s: float = DEFAULT_SPEECH_TIMEOUT_S,
) -> None:
    """Speak a tool's complete response and prevent a redundant empty LLM/TTS turn."""
    await say_and_wait(
        context.session,
        text,
        allow_interruptions=True,
        timeout_s=timeout_s,
    )
    raise StopResponse()


async def handoff_with_message(
    context: RunContext,
    next_agent: Any,
    message: str,
    *,
    language: str = "fr",
    loop_guard: bool = True,
    timeout_s: float = DEFAULT_SPEECH_TIMEOUT_S,
) -> Any:
    """Play a short transition completely, then return the next Agent to LiveKit.

    With ``loop_guard`` on, a handoff that would restart the ping-pong loop is
    refused BEFORE the transition line is spoken, and the refusal is returned as
    tool output for the model to act on. Nothing is said to the caller about the
    refusal itself: from their side the assistant simply carries on helping,
    which is the only honest outcome given that the call is not going anywhere.

    ``language`` is unused by the refusal path on purpose - the directives are
    instructions to the model, which then speaks in the caller's own language
    like every other turn.
    """
    if loop_guard:
        session_state = getattr(context.session, "userdata", None)
        target_name = _agent_name(next_agent)
        reason = _handoff_refusal_reason(session_state, target_name)
        if reason is not None:
            logger.warning(
                "handoff refused (%s): target=%s count=%s caller_turn=%s trail=%s",
                reason,
                target_name,
                getattr(session_state, "handoff_count", 0),
                getattr(session_state, "caller_turn_index", 0),
                getattr(session_state, "agent_trail", None),
            )
            # The rejected persona was already constructed by the caller, and its
            # constructor built a TTS chain. Nothing will ever enter it, so
            # nothing would ever close it either.
            await release_persona_tts(next_agent)
            return _REFUSAL_DIRECTIVES[reason]

    await say_and_wait(
        context.session,
        message,
        allow_interruptions=False,
        timeout_s=timeout_s,
    )
    if loop_guard:
        _record_handoff(
            getattr(context.session, "userdata", None),
            _agent_name(getattr(context.session, "current_agent", None)),
            _agent_name(next_agent),
        )
    return next_agent


async def release_persona_tts(agent: Any) -> None:
    """Close the TTS chain a persona owns. Safe to call on any agent, never raises.

    Every persona builds its own chain in ``__init__`` (LiveKit's recommended way
    to give each one its own voice), and nothing ever closed them: a call routed
    Triage -> Billing -> Technical left three chains alive, each holding a
    provider connection pool and, after any synthesis failure, a FallbackAdapter
    recovery task still probing that provider. Closing the chain the moment its
    persona stops speaking keeps exactly one alive per call, which is the number
    that was always intended.
    """
    from providers.tts import release  # local import: providers pulls in the SDK plugins

    tts_chain = getattr(agent, "tts", None)
    if tts_chain is None or isinstance(tts_chain, NotGiven):
        return
    await release(tts_chain)


def persona_tts(tts: NotGivenOr[object] | None) -> object:
    """Normalise a persona TTS value so a bounded sub-flow can inherit it safely.

    Returns a real TTS when one is set, otherwise NOT_GIVEN. It must NEVER return
    ``None``: LiveKit resolves an activity's TTS as
    ``agent.tts if is_given(agent.tts) else session.tts`` and ``is_given(None)`` is
    True, so ``tts=None`` means "this agent has NO TTS" and raises
    "tts_node called but no TTS node is available". ``NOT_GIVEN`` is the sentinel
    meaning "unspecified -> use the session TTS". We test the ``NotGiven`` *class*
    (isinstance-safe); ``NotGivenOr`` is a Union alias and ``isinstance`` on it raises.
    """
    if tts is None or isinstance(tts, NotGiven):
        return NOT_GIVEN
    return tts


def active_persona_tts(context: RunContext | None) -> object:
    """Borrow the currently active persona's TTS for a bounded sub-flow.

    When the BillingAgent runs IdentityVerificationTask, for example, the CIN
    prompt is spoken in the *billing* voice, not the session default. Returns
    ``NOT_GIVEN`` (never ``None``) when no agent/context is available, so the
    sub-flow falls back to the session voice instead of being muted.
    """
    if context is None:
        return NOT_GIVEN
    current = getattr(context.session, "current_agent", None)
    return persona_tts(getattr(current, "tts", NOT_GIVEN))
