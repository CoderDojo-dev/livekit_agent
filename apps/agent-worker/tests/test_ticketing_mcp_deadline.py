"""A ticketing MCP call must always come back, and the whole exchange is bounded.

THE FAILURE THIS PINS
---------------------
``ClientSession`` defaults ``read_timeout_seconds`` to None, which the MCP SDK
turns into ``anyio.fail_after(None)`` -- no bound at all -- and
``streamablehttp_client`` holds a stalled response stream open for its 300s
``sse_read_timeout``. tools.ticket_tools._mcp_call passed neither, so a ticketing
call that never returned never returned.

That matters because the call runs inside a LiveKit function tool, and LiveKit
waits on ``gather(*tool_tasks)`` with no timeout of its own (verified against
livekit-agents 1.6.5). A hung ticketing call therefore took the caller's whole
turn with it: the agent went silent and only came back when the caller spoke
again and interrupted into a fresh turn -- the "agent freezes and wakes up when I
talk" report.

A timeout here is not defensive padding. It is the difference between an honest
"I cannot reach ticketing right now" and dead air.
"""
from __future__ import annotations

import asyncio

import pytest
from mcp_clients import _timeouts
from tools import ticket_tools


@pytest.mark.asyncio
async def test_a_hanging_server_raises_instead_of_hanging_the_turn(monkeypatch) -> None:
    monkeypatch.setenv(_timeouts.TICKETING_TIMEOUT_ENV, "0.2")

    class _NeverAnswers:
        async def __aenter__(self):
            await asyncio.Event().wait()  # the stall: a server that accepts and never replies

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(
        "mcp.client.streamable_http.streamablehttp_client",
        lambda *args, **kwargs: _NeverAnswers(),
    )

    # The outer wait_for is a seatbelt, not the assertion: if the deadline were
    # broken the inner call would hang forever and take the whole suite with it.
    # Generous on purpose - a tight seatbelt turns machine load into a false
    # failure, and the thing under test is bounded by 0.2s anyway.
    with pytest.raises(ticket_tools.TicketingUnavailable) as caught:
        await asyncio.wait_for(ticket_tools._mcp_call("lookup_tickets", {}), timeout=30)

    assert "timed out" in str(caught.value)


@pytest.mark.asyncio
async def test_the_deadline_is_honoured_rather_than_merely_declared(monkeypatch) -> None:
    monkeypatch.setenv(_timeouts.TICKETING_TIMEOUT_ENV, "0.3")

    class _NeverAnswers:
        async def __aenter__(self):
            await asyncio.Event().wait()

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(
        "mcp.client.streamable_http.streamablehttp_client",
        lambda *args, **kwargs: _NeverAnswers(),
    )

    loop = asyncio.get_running_loop()
    started = loop.time()
    with pytest.raises(ticket_tools.TicketingUnavailable):
        await ticket_tools._mcp_call("lookup_tickets", {})
    elapsed = loop.time() - started

    # The LOWER bound is the real assertion: it proves the call actually waited on
    # the deadline rather than failing instantly for some unrelated reason.
    #
    # The upper bound is deliberately loose. What this test proves is "bounded at
    # all", and the alternative it rules out is the 300s sse_read_timeout an
    # unbounded ClientSession inherits - so anything in seconds already
    # distinguishes the two. Asserting < 3.0s instead measured the machine, not
    # the code, and flaked once under parallel load on a Windows runner.
    assert elapsed >= 0.2, f"gave up in {elapsed:.2f}s - the deadline was not what stopped it"
    assert elapsed < 20.0, f"waited {elapsed:.2f}s on a 0.3s deadline - it is not being honoured"


@pytest.mark.asyncio
async def test_a_refused_connection_is_still_reported_as_unavailable(monkeypatch) -> None:
    class _Refused:
        async def __aenter__(self):
            raise ConnectionRefusedError("nothing is listening")

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(
        "mcp.client.streamable_http.streamablehttp_client",
        lambda *args, **kwargs: _Refused(),
    )

    with pytest.raises(ticket_tools.TicketingUnavailable):
        await ticket_tools._mcp_call("lookup_tickets", {})
