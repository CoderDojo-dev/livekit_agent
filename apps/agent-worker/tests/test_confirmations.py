"""Offline tests for the written-confirmation dispatch (UC-FAC-10).

The properties that matter are negative ones: an action with nothing worth keeping sends nothing,
a missing customer sends nothing, and no failure in here can ever surface as a failed action.
"""
from __future__ import annotations

import re

import pytest
from tools import confirmations


def test_money_actions_all_have_a_confirmation() -> None:
    for action in ("EXECUTE_PAYMENT", "PAYMENT_DEFERRAL", "TOP_UP"):
        assert confirmations.confirmation_for(action) is not None


def test_actions_confirmed_verbally_send_nothing() -> None:
    # A SIM unblock produces no figure the customer needs to keep; an SMS would be noise.
    for action in ("UNBLOCK_SIM", "REACTIVATE_SIM", "REPLACE_SIM", "ACTIVATE_ROAMING"):
        assert confirmations.confirmation_for(action) is None


def test_unknown_action_sends_nothing() -> None:
    assert confirmations.confirmation_for("NOT_AN_ACTION") is None


def test_payment_params_are_formatted_for_speech_and_sms() -> None:
    _, build = confirmations.confirmation_for("EXECUTE_PAYMENT")
    params = build({"amount": 42.5}, {"reference": "PAY-ABC"})
    assert params == {"amount": "42.500", "currency": "TND", "reference": "PAY-ABC"}


def test_deferral_params_report_the_granted_duration() -> None:
    _, build = confirmations.confirmation_for("PAYMENT_DEFERRAL")
    assert build({"requested_days": 15}, {"reference": "DEF-1"}) == {
        "days": "15", "reference": "DEF-1",
    }


def test_line_activation_params_carry_the_msisdn() -> None:
    _, build = confirmations.confirmation_for("ACTIVATE_LINE")
    assert build({"msisdn": "+21620155320"}, {}) == {"msisdn": "+21620155320"}


def test_every_builder_supplies_exactly_what_its_template_needs() -> None:
    """The contract between this module and the notification-service catalog.

    A builder that omits a placeholder ships a literal `{brace}` to a customer, and `render`
    swallows the KeyError, so nothing would fail at runtime.
    """
    TEMPLATES = pytest.importorskip("notification_service.templates").TEMPLATES

    payload = {
        "amount": 1, "requested_days": 1, "plan_code": "FLEXI", "msisdn": "+216",
        "currency": "TND",
    }
    for action, (template, build) in confirmations._CONFIRMATIONS.items():
        needed = set(re.findall(r"{(\w+)}", TEMPLATES[template]["fr"]))
        supplied = set(build(payload, {"reference": "R"}))
        assert needed <= supplied, f"{action} -> {template} missing {needed - supplied}"


def test_scheduling_without_a_customer_is_a_no_op() -> None:
    confirmations.schedule_confirmation("EXECUTE_PAYMENT", None, "fr", {}, {})
    assert not confirmations._IN_FLIGHT


def test_scheduling_outside_an_event_loop_never_raises() -> None:
    # A session torn down mid-call has no running loop. The action still succeeded.
    confirmations.schedule_confirmation("EXECUTE_PAYMENT", "cid", "fr", {"amount": 1}, {})
    assert not confirmations._IN_FLIGHT


@pytest.mark.asyncio
async def test_a_scheduled_send_is_held_by_a_strong_reference() -> None:
    # asyncio holds only a weak reference to a running task; one nobody keeps can be collected
    # mid-flight and vanish silently.
    confirmations.schedule_confirmation("TOP_UP", "cid", "fr", {"amount": 5}, {"reference": "R"})
    assert len(confirmations._IN_FLIGHT) == 1
    for task in list(confirmations._IN_FLIGHT):
        task.cancel()
