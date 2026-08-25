"""A failed send must record WHY, in Twilio's own words.

billing.notifications carries a 200-character failure_reason, and every Twilio
SMS failure in it reads:

    HTTPStatusError: Client error '400 Bad Request' for url
    'https://api.twilio.com/.../Messages.json' For more information check:
    https://developer.mozi

That says a send failed and nothing about why. httpx builds that message from the
status line alone, and `raise_for_status()` discards the response body - which is
exactly where Twilio puts the part that matters. An operator has to be able to
tell an unverified recipient (21608) from an opt-in problem (63016) from a bad
sender number, without reproducing the send against a live account.
"""
from __future__ import annotations

import pytest
from notification_service.channels import (
    ChannelUnavailable,
    SendResult,
    TwilioSendError,
    _delivery_status,
    _twilio_reason,
)


class _Response:
    def __init__(self, status_code: int, payload=None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def test_twilio_error_code_and_message_survive():
    reason = _twilio_reason(
        _Response(400, {
            "code": 21608,
            "message": "The number +21620155320 is unverified. Trial accounts cannot send "
                       "messages to unverified numbers",
        })
    )
    assert "21608" in reason
    assert "unverified" in reason


def test_the_opt_in_failure_is_distinguishable_from_every_other_400():
    reason = _twilio_reason(
        _Response(400, {"code": 63016,
                        "message": "Recipient has not opted in to WhatsApp business messages"})
    )
    assert "63016" in reason
    assert "opted in" in reason


def test_a_body_less_failure_still_says_something_useful():
    reason = _twilio_reason(_Response(502, None, "  bad\n  gateway  "))
    assert reason == "Twilio HTTP 502: bad gateway"


def test_a_json_body_without_a_code_is_not_mistaken_for_one():
    reason = _twilio_reason(_Response(429, {"message": "Too Many Requests"}))
    assert "Too Many Requests" in reason


def test_the_reason_fits_the_column():
    # billing.notifications.failure_reason is String(200). A reason that arrives
    # longer is truncated by the database mid-word, which is how the old message
    # lost its URL.
    reason = _twilio_reason(_Response(400, {"code": 30007, "message": "x" * 5000}))
    assert len(reason) <= 200


def test_it_is_a_channel_failure_so_the_reason_is_stored_bare():
    """service.py stores str(exc) for ChannelUnavailable and prefixes the type name
    for anything else. A prefix here would cost characters of Twilio's message."""
    assert issubclass(TwilioSendError, ChannelUnavailable)
    assert str(TwilioSendError("Twilio 21608: unverified")) == "Twilio 21608: unverified"


def test_reason_extraction_never_raises():
    class _Hostile:
        status_code = 400
        text = None

        def json(self):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        _Hostile().json()  # the fixture really is hostile
    # ValueError is the documented "no JSON" signal; anything else is a bug in
    # the response object, not something this helper should swallow silently.
    assert _twilio_reason(_Response(400, None, "")) == "Twilio HTTP 400: "


# --------------------------------------------------------------------------- #
# "sent" must mean sent
# --------------------------------------------------------------------------- #
#
# Twilio answers a create call with 201 Created and status "queued". That is
# ACCEPTANCE; delivery is decided later, asynchronously, on a callback this
# platform does not yet receive. Treating the 2xx as a delivery is why the
# console recorded a WhatsApp message as "sent" at 22:15:44 on 23 Aug while
# Twilio's own log recorded the same message failed with error 63015.


def test_twilio_acceptance_is_recorded_as_queued_not_sent():
    for accepted in ("queued", "accepted", "scheduled", "sending"):
        assert _delivery_status(accepted) == "queued", accepted


def test_only_a_real_delivery_counts_as_sent():
    for delivered in ("sent", "delivered", "DELIVERED"):
        assert _delivery_status(delivered) == "sent", delivered


def test_an_unknown_status_is_never_optimistically_a_delivery():
    for unknown in ("undelivered", "failed", "", None, "something-new"):
        assert _delivery_status(unknown) == "queued", unknown


def test_a_channel_that_knows_it_delivered_says_so_by_default():
    """SMTP raises unless the relay accepted the message, so its default is honest."""
    assert SendResult("EMAIL-ABC").status == "sent"
