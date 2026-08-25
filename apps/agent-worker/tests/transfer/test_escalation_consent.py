"""Une escalade sans consentement doit etre refusee, sauf abus/fraude."""
import asyncio
import types
from unittest.mock import MagicMock

from tools import escalation_tools


class _Session:
    def __init__(self):
        self.userdata = types.SimpleNamespace(
            language="fr", clarification_attempts=0, identity_attempts=1,
            should_offer_escalation=False, conversation_writer=None,
            current_persona_skill_tag="general", human_transfer_announced=False,
            offer_count=0, user_refused_manager=False, can_hardfail=True,
        )
        self.current_agent = MagicMock()
        self.current_agent.chat_ctx = MagicMock()


class _Ctx:
    def __init__(self):
        self.session = _Session()


class _FakeManager:
    def __init__(self, chat_ctx=None, language=None):
        self.chat_ctx = chat_ctx
        self.language = language


def _call(**kwargs):
    # Patch escalation_tools dependencies that need a real LiveKit session
    original_manager = escalation_tools.ManagerAgent
    escalation_tools.ManagerAgent = _FakeManager

    async def _fake_handoff(_ctx, _agent, _msg, **kwargs):
        return _agent

    original_handoff = escalation_tools.handoff_with_message
    escalation_tools.handoff_with_message = _fake_handoff

    tool = escalation_tools.escalate_to_manager
    fn = getattr(tool, "__wrapped__", None) or getattr(tool, "fn", tool)
    try:
        return asyncio.run(fn(_Ctx(), **kwargs))
    finally:
        escalation_tools.ManagerAgent = original_manager
        escalation_tools.handoff_with_message = original_handoff


def test_without_consent_returns_an_instruction_not_an_agent():
    result = _call(reason="cannot_help", caller_agreed=False)
    assert isinstance(result, str)
    assert "manager" in result.lower()


def test_identity_failure_alone_does_not_escalate():
    result = _call(reason="identity_fail", caller_agreed=False)
    assert isinstance(result, str)


def test_abuse_escalates_without_consent():
    result = _call(reason="abuse", caller_agreed=False)
    assert not isinstance(result, str)


def _escalation_count(trigger: str) -> float:
    """The escalation counter's current value for one trigger, straight from the registry."""
    from observability_kit.metrics import REGISTRY

    value = REGISTRY.get_sample_value(
        "telecom_escalations_total", {"trigger": trigger}
    )
    return float(value or 0)


def test_a_committed_escalation_is_counted():
    """Regression: the counter existed and nothing ever incremented it.

    `telecom_escalations_total` was declared, exported and permanently zero, so the dashboard
    panel could only read "No data" no matter how many callers were handed to a human.
    """
    before = _escalation_count("abuse")
    _call(reason="abuse", caller_agreed=False)
    assert _escalation_count("abuse") == before + 1


def test_an_escalation_that_was_only_OFFERED_is_not_counted():
    """The count must mean handoffs that HAPPENED.

    Without consent the tool returns an instruction to ask the caller first; counting that would
    inflate the series with escalations that never occurred, and the number an operator reads as
    "work handed to humans" would be wrong in the direction that hides nothing and invents work.
    """
    before = _escalation_count("cannot_help")
    result = _call(reason="cannot_help", caller_agreed=False)
    assert isinstance(result, str)  # deferred, not committed
    assert _escalation_count("cannot_help") == before


# --------------------------------------------------------------------------- #
# An EXPLICIT request is self-consenting
# --------------------------------------------------------------------------- #
#
# "Passez-moi un responsable" is not an escalation the assistant is proposing --
# it is one the caller is asking for. Routing it through the offer gate produced
# the exchange callers complained about: they asked for a manager and were asked
# back whether they would like a manager. Worse, user_refused_manager latched for
# the whole session, so a caller who declined the offer early could never obtain
# a human afterwards however plainly they asked.


def test_explicit_caller_request_transfers_immediately():
    result = _call(reason=escalation_tools.CALLER_REQUESTED, caller_agreed=False)
    assert not isinstance(result, str), "an explicit request must not be answered with a question"


def test_explicit_request_overrides_an_earlier_refusal():
    original_manager = escalation_tools.ManagerAgent
    escalation_tools.ManagerAgent = _FakeManager

    async def _fake_handoff(_ctx, _agent, _msg, **kwargs):
        return _agent

    original_handoff = escalation_tools.handoff_with_message
    escalation_tools.handoff_with_message = _fake_handoff

    ctx = _Ctx()
    ctx.session.userdata.user_refused_manager = True  # they said no earlier in the call
    tool = escalation_tools.escalate_to_manager
    fn = getattr(tool, "__wrapped__", None) or getattr(tool, "fn", tool)
    try:
        result = asyncio.run(fn(ctx, reason=escalation_tools.CALLER_REQUESTED))
    finally:
        escalation_tools.ManagerAgent = original_manager
        escalation_tools.handoff_with_message = original_handoff

    assert not isinstance(result, str)
    assert ctx.session.userdata.user_refused_manager is False


def test_explicit_request_is_counted_under_its_own_trigger():
    """Not "unspecified": decide() cannot see an explicit request, so it must be named here."""
    before = _escalation_count(escalation_tools.CALLER_REQUESTED)
    _call(reason=escalation_tools.CALLER_REQUESTED)
    assert _escalation_count(escalation_tools.CALLER_REQUESTED) == before + 1


def test_a_bare_call_with_no_reason_still_asks_first():
    """The default reason must never read as consent, or every stray call transfers."""
    result = _call()
    assert isinstance(result, str)
