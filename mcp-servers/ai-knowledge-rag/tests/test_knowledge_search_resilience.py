"""The first knowledge_search of a call must survive a transient transport failure.

WHAT THIS IS PROTECTING, from a real trace:

    09:00:51  the LLM asks for knowledge_search("offers available")
    09:01:01  the tool returns "knowledge-service unreachable"        ~9.8 s
    09:01:29  the caller asks the same question again -> status ok       0.8 s

The caller was told the assistant could not look up the offers, for a question the
knowledge base answers correctly thirty seconds later. The retry now does by itself
what the caller had to do by hand, and these tests pin the three decisions that make
that safe rather than merely hopeful: a transport error IS retried, an HTTP status
error is NOT, and neither path may overrun the total budget the agent is waiting on.
"""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from ai_knowledge_rag.tools import knowledge_search as ks


class _FakeClient:
    """Stands in for the pooled AsyncClient; records how many attempts were made."""

    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0
        self.is_closed = False

    async def post(self, *_args, **_kwargs):
        self.calls += 1
        outcome = self._outcomes.pop(0) if self._outcomes else self._outcomes
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


def _response(payload: dict) -> httpx.Response:
    request = httpx.Request("POST", "http://knowledge-service:8102/search")
    return httpx.Response(200, json=payload, request=request)


def _status_error(code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "http://knowledge-service:8102/search")
    response = httpx.Response(code, text="index empty", request=request)
    return httpx.HTTPStatusError("boom", request=request, response=response)


@pytest.fixture
def fake_client(monkeypatch):
    """Install a scripted client and hand the test a way to program its outcomes."""

    def install(outcomes):
        client = _FakeClient(outcomes)

        async def _get_client():
            return client

        monkeypatch.setattr(ks, "get_client", _get_client)
        return client

    return install


def test_transport_failure_is_retried_and_recovers(fake_client):
    """One ConnectTimeout then a good response: the caller gets their answer."""
    client = fake_client(
        [httpx.ConnectTimeout(""), _response({"passages": [{"text": "x", "source": "s"}]})]
    )

    result = asyncio.run(ks.knowledge_search("offers"))

    assert result["status"] == "ok"
    assert len(result["passages"]) == 1
    assert client.calls == 2, "the transient failure was not retried"


def test_http_status_error_is_not_retried(fake_client):
    """503 means a reachable service refused the request; asking twice cannot change it.

    Retrying here would spend the rest of a live caller's budget to be told the same
    thing, and would delay the honest "I cannot look this up" the agent needs to say.
    """
    client = fake_client([_status_error(503), _response({"passages": [{"text": "x"}]})])

    result = asyncio.run(ks.knowledge_search("offers"))

    assert result["status"] == "unavailable"
    assert "503" in result["detail"]
    assert client.calls == 1, "a considered refusal was retried"


def test_persistent_transport_failure_reports_within_budget(fake_client):
    """Both attempts fail: report honestly, and do not overrun the total budget.

    The budget is what the agent's own MCP ceiling is sized against, so an overrun is
    not a slow answer — it is the agent abandoning a request this server is still
    working on, which is the failure mode the retry exists to remove, not add.
    """
    client = fake_client([httpx.ConnectTimeout(""), httpx.ConnectTimeout("")])

    started = time.monotonic()
    result = asyncio.run(ks.knowledge_search("offers"))
    elapsed = time.monotonic() - started

    assert result["status"] == "unavailable"
    assert client.calls == ks._ATTEMPTS
    assert elapsed < ks._TOTAL_BUDGET_S, "the retry pushed the call past its total budget"


def test_empty_result_is_no_match_not_a_failure(fake_client):
    """Nothing relevant is an ANSWER. It must not be reported as an outage.

    The distinction is the difference between the agent saying "I do not have that
    information" and "I cannot look it up right now" — one is true and useful, the
    other sends the caller to a human for no reason.
    """
    client = fake_client([_response({"passages": []})])

    result = asyncio.run(ks.knowledge_search("something the corpus does not cover"))

    assert result["status"] == "no_match"
    assert result["passages"] == []
    assert client.calls == 1


def test_describe_never_returns_an_empty_message():
    """A timeout's str() is "", which is how the original bug reached the logs blank.

    "unreachable: " with nothing after the colon proves something went wrong and refuses
    to say what, which is what made this failure take a full call trace to diagnose.
    """
    assert ks._describe(httpx.ConnectTimeout("")) == "ConnectTimeout"
    assert ks._describe(httpx.ConnectError("Name or service not known")).startswith("ConnectError:")
