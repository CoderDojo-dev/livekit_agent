"""The callback chain must pass reason= and customer_context= to CallbackScheduleTask."""
import asyncio
import types
from unittest.mock import AsyncMock, MagicMock, patch


class _Session:
    def __init__(self):
        self.userdata = types.SimpleNamespace(
            language="fr", clarification_attempts=0, identity_attempts=1,
            should_offer_escalation=False, conversation_writer=None,
            current_persona_skill_tag="general", human_transfer_announced=False,
            customer_context=None,
        )
        self.current_agent = MagicMock()


class _Ctx:
    def __init__(self):
        self.session = _Session()


@patch("telephony.sip_transfer.CallbackScheduleTask", new_callable=AsyncMock)
@patch("telephony.sip_transfer._notify_on_call_advisors", new_callable=AsyncMock)
def test_offer_callback_passes_reason_and_customer_context(MockNotify, MockTask) -> None:
    from telephony.sip_transfer import _offer_callback

    MockTask.return_value = True
    MockNotify.return_value = 1
    ctx = _Ctx()
    result = asyncio.run(_offer_callback(ctx, reason="no_advisor_available"))
    assert result["outcome"] in ("callback_scheduled", "callback_declined")
    MockTask.assert_called_once()
    _, kwargs = MockTask.call_args
    assert "reason" in kwargs
    assert kwargs["reason"] == "no_advisor_available"
    assert "customer_context" in kwargs


@patch("telephony.sip_transfer.CallbackScheduleTask", new_callable=AsyncMock)
@patch("telephony.sip_transfer._notify_on_call_advisors", new_callable=AsyncMock)
def test_offer_callback_does_not_pass_tts(MockNotify, MockTask) -> None:
    from telephony.sip_transfer import _offer_callback

    MockTask.return_value = True
    MockNotify.return_value = 1
    ctx = _Ctx()
    asyncio.run(_offer_callback(ctx, reason="transfer_failed"))
    _, kwargs = MockTask.call_args
    assert "tts" not in kwargs


# --------------------------------------------------------------------------- #
# The caller's own copy of the escalation
# --------------------------------------------------------------------------- #
#
# Everyone else involved in an escalation ends up with a durable record: the
# advisor gets the dossier, the queue gets a row, the console shows both. The one
# person who got nothing was the caller who asked for a human -- everything they
# were told was spoken, on a call that was about to end.


def test_the_caller_is_confirmed_in_writing(monkeypatch):
    import asyncio

    from telephony import sip_transfer

    captured = {}

    class _Client:
        async def notify_all_available(self, customer_id, template, language, params):
            captured.update(
                customer_id=customer_id, template=template, language=language, params=params
            )
            return ["whatsapp", "email"]

    monkeypatch.setattr(
        "clients.notification_client.get_notification_client", lambda: _Client()
    )

    delivered = asyncio.run(
        sip_transfer._confirm_escalation_to_customer(
            {"customer_id": "cust-1", "language": "ar", "reason": "frustration"}
        )
    )

    assert delivered == ["whatsapp", "email"]
    assert captured["template"] == "escalation_acknowledged"
    assert captured["language"] == "ar", "the caller's own language, not a default"


def test_a_failed_confirmation_does_not_fail_the_escalation(monkeypatch):
    """The callback is booked and the advisor is notified either way, and the
    caller has already been told out loud."""
    import asyncio

    from telephony import sip_transfer

    class _Broken:
        async def notify_all_available(self, *a, **k):
            raise RuntimeError("notification-service is down")

    monkeypatch.setattr(
        "clients.notification_client.get_notification_client", lambda: _Broken()
    )

    assert asyncio.run(
        sip_transfer._confirm_escalation_to_customer({"customer_id": "cust-1"})
    ) == []


def test_a_session_with_no_customer_is_not_addressed_by_uuid(monkeypatch):
    import asyncio

    from telephony import sip_transfer

    assert asyncio.run(sip_transfer._confirm_escalation_to_customer({})) == []


def test_a_confirmed_booking_names_the_advisor_and_the_time(monkeypatch):
    """reserve() assigns a NAMED advisor and a real time, and both were discarded.

    The caller was told "an advisor will call you back" when the queue already knew
    it was Sonia Trabelsi at 14h30 -- a vaguer promise than the system could keep.
    """
    import asyncio

    from telephony import sip_transfer

    captured = {}

    class _Client:
        async def notify_all_available(self, customer_id, template, language, params):
            captured.update(template=template, params=params)
            return ["whatsapp"]

    monkeypatch.setattr(
        "clients.notification_client.get_notification_client", lambda: _Client()
    )

    asyncio.run(sip_transfer._confirm_escalation_to_customer({
        "customer_id": "cust-1", "language": "fr", "reason": "probleme reseau",
        "msisdn": "+21626078277", "advisor": "Sonia Trabelsi", "when": "mardi a 14h30",
    }))

    assert captured["template"] == "escalation_scheduled"
    assert captured["params"]["advisor"] == "Sonia Trabelsi"
    assert captured["params"]["when"] == "mardi a 14h30"


def test_an_unconfirmed_booking_promises_only_what_is_known(monkeypatch):
    """The vaguer template is the HONEST one when nothing was reserved -- promising
    a name and a time the queue never assigned would be worse than promising less."""
    import asyncio

    from telephony import sip_transfer

    captured = {}

    class _Client:
        async def notify_all_available(self, customer_id, template, language, params):
            captured.update(template=template, params=params)
            return ["email"]

    monkeypatch.setattr(
        "clients.notification_client.get_notification_client", lambda: _Client()
    )

    asyncio.run(sip_transfer._confirm_escalation_to_customer({
        "customer_id": "cust-1", "language": "fr", "advisor": "", "when": "",
    }))

    assert captured["template"] == "escalation_acknowledged"
    assert captured["params"] == {}
