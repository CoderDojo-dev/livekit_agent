"""Resolving an accepted message to its real outcome, without a public URL.

Twilio's create call answers "queued" — acceptance, not delivery — and the real
outcome arrives seconds later. A status callback is the textbook way to receive
it and needs an address Twilio can reach; this deployment has none. Since the
message id is already stored, the outcome can be FETCHED instead. These tests pin
the behaviour of that pull.

Coroutines are driven with asyncio.run rather than @pytest.mark.asyncio: the
canonical runner (scripts/run_tests.py) sets PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 for
every suite except agent-worker, deliberately, to keep them hermetic. A test that
needs pytest-asyncio passes when run by hand and fails in the runner, which is
the worst combination available. Same approach as
mcp-servers/ticketing-glpi/tests/test_mirror_reconciliation.py.
"""
from __future__ import annotations

import asyncio

import httpx
from notification_service import reconcile


def _twilio(status: str, **extra) -> httpx.Response:
    return httpx.Response(200, json={"status": status, **extra})


def _fetch(monkeypatch, response_or_error):
    """Run one _fetch_status against a stubbed Twilio."""

    async def fake_get(self, url, **kwargs):
        if isinstance(response_or_error, Exception):
            raise response_or_error
        return response_or_error

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    async def _run():
        async with httpx.AsyncClient() as client:
            return await reconcile._fetch_status(client, "AC1", "tok", "SM1")

    return asyncio.run(_run())


def test_a_delivered_message_is_resolved_to_sent(monkeypatch):
    assert _fetch(monkeypatch, _twilio("delivered")) == ("sent", "")


def test_a_failed_message_carries_twilios_own_error(monkeypatch):
    """The error code is the whole value of asking: 63015 (not joined to the
    sandbox) and 21408 (region not enabled) need completely different fixes."""
    status, reason = _fetch(
        monkeypatch,
        _twilio("failed", error_code=63015, error_message="Recipient has not joined the sandbox"),
    )
    assert status == "failed"
    assert "63015" in reason
    assert "sandbox" in reason


def test_a_failure_without_a_message_still_names_the_code(monkeypatch):
    """Twilio frequently returns error_code with a null error_message. The code is
    the part that identifies the fix, so it must survive on its own."""
    status, reason = _fetch(monkeypatch, _twilio("failed", error_code=63015))
    assert status == "failed"
    assert "63015" in reason
    assert "failed:" not in reason, "the status is not an explanation"


def test_a_message_still_in_flight_stays_queued(monkeypatch):
    status, _ = _fetch(monkeypatch, _twilio("sending"))
    assert status == "queued", "an unfinished message must not be recorded as an outcome"


def test_an_unreachable_provider_is_not_an_outcome(monkeypatch):
    """An unanswered question is not an answer. The row must be left alone."""
    assert _fetch(monkeypatch, httpx.ConnectError("no route to twilio")) is None


def test_an_error_response_is_not_an_outcome(monkeypatch):
    response = httpx.Response(404, json={"code": 20404, "message": "not found"})
    assert _fetch(monkeypatch, response) is None


def test_it_does_nothing_without_credentials(monkeypatch):
    """No Twilio account configured means nothing to ask, not an error."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)
    assert asyncio.run(reconcile.reconcile_pending()) == {
        "checked": 0, "resolved": 0, "still_pending": 0, "gave_up": 0,
    }


def test_it_does_nothing_without_a_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    assert asyncio.run(reconcile.reconcile_pending())["checked"] == 0


def test_the_loop_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("NOTIFICATION_RECONCILE_INTERVAL_S", "0")
    assert reconcile.interval_seconds() == 0.0

    monkeypatch.setenv("NOTIFICATION_RECONCILE_INTERVAL_S", "not-a-number")
    assert reconcile.interval_seconds() == 30.0

    monkeypatch.delenv("NOTIFICATION_RECONCILE_INTERVAL_S")
    assert reconcile.interval_seconds() == 30.0


def test_bounds_fall_back_instead_of_taking_the_service_down(monkeypatch):
    monkeypatch.setenv("NOTIFICATION_RECONCILE_MAX_AGE_MINUTES", "-5")
    assert reconcile._max_age_minutes() == reconcile._DEFAULT_MAX_AGE_MINUTES

    monkeypatch.setenv("NOTIFICATION_RECONCILE_BATCH", "hello")
    assert reconcile._batch_size() == reconcile._DEFAULT_BATCH
