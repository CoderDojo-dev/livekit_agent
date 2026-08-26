"""knowledge_search MCP tool (read-only; every persona may call it).

Proxies to the knowledge-service /search and returns a structured status.

Version 2 (patch v77): the return contract changes from ``list[dict]`` to ``dict``.
The old signature returned ``[]`` when nothing was relevant, and FastMCP's
``_convert_to_content`` chains an empty list into *zero content blocks*; livekit-agents
1.6.5's ``_default_tool_result_resolver`` then raises
``ToolError("Tool '...' completed without producing a result.")`` when
``len(ctx.result.content) == 0`` (LiveKit only reads ``result.content``, ignoring
``structuredContent``). The tool now returns a status-carrying dict:

- ``{"status": "ok", "passages": [...]}`` — relevant passages found.
- ``{"status": "no_match", "passages": [], "detail": ...}`` — nothing relevant
  (replaces the old empty list; the agent can say so instead of guessing).
- ``{"status": "unavailable", "passages": [], "detail": ...}`` — the knowledge
  service could not answer (503, timeout, network); never silently empty.

A knowledge-base problem must never take the caller's line down: an empty list used to
fail the whole tool call; a status dict always produces speakable content, and failures
stay loud in the logs, not on the call.

Version 3 — THE FIRST SEARCH OF A CALL USED TO FAIL
---------------------------------------------------
Measured on a real call, correlating the worker log, this server's log and the
knowledge-service access log across the same minute:

    09:00:51  the LLM asks for knowledge_search("offers available")
    09:01:01  the tool returns "knowledge-service unreachable"        ~9.8 s
              knowledge-service NEVER LOGGED A REQUEST for this one
    09:01:29  the caller asks the same question again -> status ok       0.8 s

So the first search did not time out waiting for a slow retrieval: it never reached
the service at all, and the caller was told the assistant could not look up the
offers — a question the knowledge base answers perfectly well thirty seconds later.
Two things in this file made that failure certain rather than survivable:

1. A NEW ``httpx.AsyncClient`` PER CALL. Every search paid a fresh DNS lookup and TCP
   connect, and nothing about the connection was ever reused between the searches of
   one conversation. A per-process client with a keep-alive pool takes that work off
   the voice path after the first search, and the lifespan warm-up below takes it off
   the first one too.

2. NO RETRY, AND ONE UNDIFFERENTIATED TIMEOUT. A transport failure on a read-only
   request is the textbook retryable error, and the proof that a retry would have
   worked is in the trace above: the caller retried it by hand and it took 0.8 s.
   The budget is now a DEADLINE shared by both attempts rather than a per-request
   ceiling, so retrying cannot double the time the caller waits.

Note the asymmetry in what gets retried. A transport error means we do not know
whether the service is healthy, so ask again. An HTTP status error means a reachable
service considered the request and refused it — 503 here means the index is unusable —
and asking a second time only spends the caller's remaining budget to be told the
same thing.
"""

import asyncio
import logging
import os
import time

import httpx

logger = logging.getLogger(__name__)

KNOWLEDGE_SERVICE_URL = os.getenv("KNOWLEDGE_SERVICE_URL", "http://localhost:8102")

_INTERNAL_API_KEY = os.getenv("INTERNAL_API_KEY", "")

# A voice caller is waiting: a slow answer is a failed answer. Retrieval is ~0.7 s warm
# (dense + BM25 is ~6 ms; the cross-encoder relevance gate is essentially all the rest),
# so this is an outage guard, not a working budget.
#
# THIS IS THE TOTAL FOR THE WHOLE TOOL CALL, both attempts included. It has to stay
# BELOW the ceiling the agent puts on the MCP request (KNOWLEDGE_MCP_TIMEOUT_S, 9 s) —
# see apps/agent-worker/src/mcp_clients/_timeouts.py for why that direction matters. If
# this budget ever exceeded that ceiling the agent would abandon a search this server
# was still running, and the retry below would never get the chance to help.
_TOTAL_BUDGET_S = float(os.getenv("KNOWLEDGE_SEARCH_TIMEOUT_S", "7.0"))

# Connecting is not searching. Bounding it separately is what makes a dead or
# unresolvable endpoint fail in two seconds with budget left for a second attempt,
# instead of consuming the whole budget in one silent stall — which is exactly the
# shape of the failure this version exists to fix.
_CONNECT_TIMEOUT_S = float(os.getenv("KNOWLEDGE_CONNECT_TIMEOUT_S", "2.0"))

_ATTEMPTS = 2

# What the first attempt may spend while a second is still possible, so a
# healthy-but-slow search is not cut off early to protect a retry it does not need.
_FIRST_ATTEMPT_SHARE = 0.6

# Below this there is no time left to learn anything, so stop rather than issue a
# request that is guaranteed to expire.
_MIN_USEFUL_S = 0.25

_client: httpx.AsyncClient | None = None
_client_lock = asyncio.Lock()


def _internal_headers() -> dict:
    return {"X-API-Key": _INTERNAL_API_KEY} if _INTERNAL_API_KEY else {}


async def get_client() -> httpx.AsyncClient:
    """The process-wide client to knowledge-service, connection pool included.

    ``keepalive_expiry`` is deliberately generous: the gap between two searches is a
    caller talking, and a pool that expired in that gap would put the connect back on
    the voice path for every question after the first.
    """
    global _client
    if _client is not None and not _client.is_closed:
        return _client
    async with _client_lock:
        if _client is None or _client.is_closed:
            _client = httpx.AsyncClient(
                base_url=KNOWLEDGE_SERVICE_URL,
                headers=_internal_headers(),
                limits=httpx.Limits(
                    max_keepalive_connections=4,
                    max_connections=8,
                    keepalive_expiry=300.0,
                ),
            )
    return _client


async def aclose_client() -> None:
    """Release the pool at shutdown. Never raises."""
    global _client
    client, _client = _client, None
    if client is None:
        return
    try:
        await client.aclose()
    except Exception as exc:  # a cleanup failure must not mask why we are shutting down
        logger.debug("knowledge client close skipped: %s", exc)


async def warm_client() -> None:
    """Open the connection before any caller needs it. Never raises.

    Called from the server lifespan. Without it the first search of a process pays DNS
    plus TCP on the voice path, which is precisely the work that took ~9.8 s and came
    back "unreachable" in the trace at the top of this file. A failure here is logged
    and forgotten: an unreachable knowledge-service at boot must not stop the MCP
    server from starting, because the search path already degrades honestly on its own.
    """
    try:
        client = await get_client()
        response = await client.get("/health", timeout=_CONNECT_TIMEOUT_S)
        logger.info(
            "knowledge-service connection warm (%s -> %s)",
            KNOWLEDGE_SERVICE_URL,
            response.status_code,
        )
    except Exception as exc:
        logger.warning(
            "knowledge-service warm-up failed (%s); the first search will pay the "
            "connect cost: %s",
            KNOWLEDGE_SERVICE_URL,
            _describe(exc),
        )


def _describe(exc: BaseException) -> str:
    """An error message that says something.

    ``str(httpx.ConnectTimeout())`` is the EMPTY STRING, which is how the original
    failure reached the logs as "http://knowledge-service:8102 unreachable: " with
    nothing after the colon — a line that proves something went wrong and refuses to
    say what. The class name always survives.
    """
    detail = str(exc).strip()
    return f"{type(exc).__name__}: {detail}" if detail else type(exc).__name__


def _ok(passages: list) -> dict:
    """Passages found; the LLM can cite their sources."""
    return {"status": "ok", "passages": passages}


def _no_match() -> dict:
    """Nothing relevant; the LLM must say it does not know."""
    return {
        "status": "no_match",
        "passages": [],
        "detail": "The knowledge base contains nothing relevant for this query.",
    }


def _unavailable(detail: str) -> dict:
    """Knowledge service could not answer; the LLM must not guess."""
    return {"status": "unavailable", "passages": [], "detail": detail}


async def knowledge_search(query: str, top_k: int = 4) -> dict:
    """Search the telecom knowledge base for offers, procedures and FAQs.

    Args:
        query: An English search query describing what the caller needs.
        top_k: Maximum number of passages to return.

    Returns:
        A dict with a ``status`` key:
          - "ok": ``passages`` holds the ranked passages; cite their ``source``.
          - "no_match": nothing relevant; tell the caller you do not have that
            information, rather than guessing.
          - "unavailable": the knowledge service could not answer (503, timeout,
            network); say you cannot look it up right now and continue.
    """
    client = await get_client()
    deadline = time.monotonic() + _TOTAL_BUDGET_S
    passages: list | None = None
    last_error = "no attempt was made"

    for attempt in range(1, _ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if remaining < _MIN_USEFUL_S:
            break

        # The last attempt gets everything left; earlier ones hold a share back so a
        # retry is still affordable when they fail.
        read_budget = (
            remaining
            if attempt == _ATTEMPTS
            else max(1.0, remaining * _FIRST_ATTEMPT_SHARE)
        )
        timeout = httpx.Timeout(
            read_budget,
            connect=min(_CONNECT_TIMEOUT_S, remaining),
            write=min(_CONNECT_TIMEOUT_S, remaining),
            pool=min(_CONNECT_TIMEOUT_S, remaining),
        )

        try:
            resp = await client.post(
                "/search",
                json={"query": query, "top_k": top_k},
                timeout=timeout,
            )
            resp.raise_for_status()
            passages = resp.json().get("passages", [])
            break
        except httpx.HTTPStatusError as exc:
            # A reachable service that considered the request and refused it. 503 means
            # the index is unusable (empty collection, embedder down) — a state a second
            # request cannot change, so do not spend the caller's budget asking twice.
            logger.error(
                "knowledge_search: %s returned %s: %s",
                KNOWLEDGE_SERVICE_URL, exc.response.status_code, exc.response.text[:200],
            )
            return _unavailable(f"knowledge-service returned {exc.response.status_code}")
        except httpx.HTTPError as exc:  # timeout, DNS, connection refused, protocol error
            last_error = _describe(exc)
            logger.warning(
                "knowledge_search attempt %d/%d to %s failed (%s)",
                attempt, _ATTEMPTS, KNOWLEDGE_SERVICE_URL, last_error,
            )

    if passages is None:
        logger.error(
            "knowledge_search: %s unreachable after %d attempt(s): %s",
            KNOWLEDGE_SERVICE_URL, _ATTEMPTS, last_error,
        )
        return _unavailable("knowledge-service unreachable")

    if not passages:
        logger.info("knowledge_search: no passage cleared the relevance gates for %r", query)
        return _no_match()

    return _ok(passages)
