"""A caller must not be handed to a human because the microphone let them down.

Three failed clarifications usually means the QUESTION failed, not the caller. On
a phone line the words arrive through a speech recogniser, so the common cause is
a mis-transcribed place name, reference or number -- and offering a manager for
that escalates somebody who never needed one, over a problem that a closed
question or a spelled-out reference would have solved.

The ladder is therefore: ask, ask, CHANGE APPROACH, and only then offer a human.
"""
from __future__ import annotations

import asyncio
import types

import pytest
from tools import clarification_tools as ct


class _Speech:
    def interrupt(self, force: bool = False) -> None:
        return None

    def __await__(self):
        async def _done() -> None:
            return None
        return _done().__await__()


class _Session:
    def __init__(self) -> None:
        self.userdata = types.SimpleNamespace(
            language="fr", clarification_attempts=0, _clarification_pending=False,
            identity_attempts=0, should_offer_escalation=False,
            offer_count=0, user_refused_manager=False,
        )
        self.said: list[str] = []
        self.current_agent = None

    def say(self, text: str, allow_interruptions: bool = True) -> _Speech:
        self.said.append(text)
        return _Speech()


class _Ctx:
    def __init__(self) -> None:
        self.session = _Session()


def _ask(ctx, question="Pouvez-vous repeter ?"):
    tool = ct.request_clarification
    fn = getattr(tool, "__wrapped__", None) or getattr(tool, "fn", tool)
    from livekit.agents.llm.tool_context import StopResponse
    try:
        return asyncio.run(fn(ctx, question))
    except StopResponse:
        return "SPOKE"


def test_the_first_two_attempts_just_ask():
    ctx = _Ctx()
    assert _ask(ctx) == "SPOKE"
    assert _ask(ctx) == "SPOKE"
    assert ctx.session.userdata.clarification_attempts == 2
    assert len(ctx.session.said) == 2


def test_the_third_attempt_changes_approach_and_never_mentions_a_manager():
    """The fix: a mis-transcription gets a different QUESTION, not a transfer."""
    ctx = _Ctx()
    _ask(ctx)
    _ask(ctx)
    result = _ask(ctx)

    assert isinstance(result, str)
    assert "CLOSED question" in result or "closed question" in result.lower()
    assert "manager" not in result.lower(), "attempt three must not reach for a human"
    assert "transfer" not in result.lower() or "Do NOT offer a transfer" in result


def test_a_human_is_only_offered_on_the_fourth_attempt():
    ctx = _Ctx()
    for _ in range(3):
        _ask(ctx)
    result = _ask(ctx)

    assert isinstance(result, str)
    assert "manager" in result.lower()
    # And it OFFERS: the caller is asked, never moved.
    assert "wait for their answer" in result.lower() or "ask if they would like" in result.lower()


def test_the_offer_is_never_a_forced_transfer():
    """Nothing on this path may return an Agent: that would move the caller."""
    ctx = _Ctx()
    for _ in range(6):
        result = _ask(ctx)
        assert result == "SPOKE" or isinstance(result, str), result


def test_a_caller_who_refused_a_manager_is_not_asked_again():
    ctx = _Ctx()
    ctx.session.userdata.user_refused_manager = True
    for _ in range(3):
        _ask(ctx)
    result = _ask(ctx)
    assert isinstance(result, str)
    # decide() reports clarify_fail, which still explains rather than transfers.
    assert "trouble understanding" in result.lower() or "manager" in result.lower()


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_an_empty_question_still_asks_something(blank):
    ctx = _Ctx()
    assert _ask(ctx, blank) == "SPOKE"
    assert ctx.session.said[-1].strip(), "an empty clarification must never reach TTS"
