"""The handoff guard: it must stop the ping-pong loop WITHOUT blocking legitimate routing.

Two failures are being guarded against, and they pull in opposite directions:

  - the LOOP - "d'accord, je vous passe l'agent X" traded back and forth between
    two personas with no work done in between;
  - the DEAD END - a caller with a second, different problem who cannot be sent
    to the department that owns it because they happened to pass through it
    earlier, leaving the persona with escalation as its only exit.

The old guard only knew how to count, so it prevented the first by causing the
second. These tests pin both halves.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from tools.voice_flow import (
    MAX_HANDOFFS_PER_CALL,
    MIN_TURNS_BEFORE_RETURN,
    handoff_with_message,
)


class _Speech:
    def interrupt(self, force: bool = False) -> None:
        return None

    def __await__(self):
        async def _done() -> None:
            return None

        return _done().__await__()


class _Session:
    def __init__(self, userdata) -> None:
        self.userdata = userdata
        self.said: list[str] = []
        self.current_agent = None

    def say(self, text: str, allow_interruptions: bool = True) -> _Speech:
        self.said.append(text)
        return _Speech()


class _Ctx:
    def __init__(self, session: _Session) -> None:
        self.session = session


class TriageAgent:
    pass


class BillingAgent:
    pass


class TechnicalAgent:
    pass


def _context(current=None) -> _Ctx:
    session = _Session(
        SimpleNamespace(
            caller_turn_index=1,
            handoff_count=0,
            last_handoff_turn=-1,
            agent_trail=[],
            turn_entered_current_agent=0,
        )
    )
    session.current_agent = current if current is not None else TriageAgent()
    return _Ctx(session)


def _speak(ctx: _Ctx, turns: int = 1) -> None:
    """Advance the caller's turn counter as real conversation would."""
    ctx.session.userdata.caller_turn_index += turns


@pytest.mark.asyncio
async def test_first_handoff_is_allowed_and_seeds_the_trail() -> None:
    ctx = _context(current=TriageAgent())
    target = BillingAgent()

    assert await handoff_with_message(ctx, target, "transition") is target
    assert ctx.session.userdata.handoff_count == 1
    assert ctx.session.userdata.last_handoff_turn == 1
    assert ctx.session.userdata.agent_trail == ["TriageAgent", "BillingAgent"]


@pytest.mark.asyncio
async def test_second_handoff_on_the_same_caller_turn_is_refused_silently() -> None:
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, BillingAgent(), "transition")

    spoken_before = len(ctx.session.said)
    result = await handoff_with_message(ctx, TechnicalAgent(), "transition")

    assert isinstance(result, str)
    assert "TRANSFER ALREADY IN PROGRESS" in result
    assert ctx.session.userdata.handoff_count == 1
    # Nothing is said AT the caller: a double tool call inside one turn is a
    # machine event and the caller must not hear a word about it.
    assert len(ctx.session.said) == spoken_before


@pytest.mark.asyncio
async def test_immediate_bounce_back_to_the_previous_persona_is_refused() -> None:
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, BillingAgent(), "transition")
    ctx.session.current_agent = BillingAgent()

    _speak(ctx)  # the caller answers the transition line - no new information yet
    result = await handoff_with_message(ctx, TriageAgent(), "transition")

    assert isinstance(result, str)
    assert "TRANSFER REFUSED" in result
    assert ctx.session.userdata.handoff_count == 1


@pytest.mark.asyncio
async def test_returning_to_a_previous_persona_is_allowed_once_work_has_happened() -> None:
    """The dead end the old guard created: a real second concern must get through."""
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, TechnicalAgent(), "transition")
    ctx.session.current_agent = TechnicalAgent()

    _speak(ctx, MIN_TURNS_BEFORE_RETURN)
    target = TriageAgent()

    assert await handoff_with_message(ctx, target, "transition") is target
    assert ctx.session.userdata.handoff_count == 2


@pytest.mark.asyncio
async def test_routing_onward_to_a_third_persona_is_never_a_bounce() -> None:
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, BillingAgent(), "transition")
    ctx.session.current_agent = BillingAgent()

    _speak(ctx)
    target = TechnicalAgent()

    # Only the department the caller JUST came from is off limits, and Technical
    # is not it. A billing caller who mentions a network fault gets there at once.
    assert await handoff_with_message(ctx, target, "transition") is target


@pytest.mark.asyncio
async def test_a_new_caller_turn_unlocks_the_next_handoff() -> None:
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, BillingAgent(), "transition")
    ctx.session.current_agent = BillingAgent()

    _speak(ctx)
    target = TechnicalAgent()

    assert await handoff_with_message(ctx, target, "transition") is target
    assert ctx.session.userdata.handoff_count == 2


@pytest.mark.asyncio
async def test_handoff_budget_is_capped_per_call() -> None:
    ctx = _context(current=TriageAgent())
    personas = [BillingAgent, TechnicalAgent]
    for index in range(MAX_HANDOFFS_PER_CALL):
        _speak(ctx, MIN_TURNS_BEFORE_RETURN)
        target = personas[index % 2]()
        assert await handoff_with_message(ctx, target, "transition") is target
        ctx.session.current_agent = target

    _speak(ctx, MIN_TURNS_BEFORE_RETURN)
    result = await handoff_with_message(ctx, BillingAgent(), "transition")

    assert isinstance(result, str)
    assert "TRANSFER REFUSED" in result
    # The budget message must never claim the call is ending - it is not.
    assert "end this call" not in result.lower()
    assert ctx.session.userdata.handoff_count == MAX_HANDOFFS_PER_CALL


@pytest.mark.asyncio
async def test_manager_escalation_is_never_refused() -> None:
    ctx = _context(current=TriageAgent())
    await handoff_with_message(ctx, BillingAgent(), "transition")

    target = TechnicalAgent()
    assert (
        await handoff_with_message(ctx, target, "transition", loop_guard=False) is target
    )
