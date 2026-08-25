"""The MCP client ceiling must always sit ABOVE the server budget it wraps.

MCPServerHTTP defaults client_session_timeout_seconds to 5 and the MCP SDK
enforces it with anyio.fail_after. A toolset that passes nothing inherits that
5s ceiling however long its server may legitimately take -- and the ticketing
toolset passed nothing.

One create_ticket call spends, worst case, three GLPI round trips (openSession,
POST /Ticket, killSession) at 8s each plus a 5s notification call. Under a 5s
ceiling the agent abandoned a request GLPI was still accepting, reported failure
to the caller, and the retry filed a second ticket for the same problem. That is
the failure these tests exist to prevent: a ceiling below the budget does not
make a slow system fast, it makes a correct system lie.
"""
from __future__ import annotations

import mcp_clients.knowledge_toolset as kt
from mcp_clients._timeouts import (
    DEFAULT_TICKETING_TIMEOUT_S,
    mcp_timeout_s,
    ticketing_timeout_s,
)

# Worst-case server-side budget for one ticketing tool call, in seconds:
# 3 GLPI round trips at GLPI's 8s per-request timeout + a 5s notification post.
_GLPI_WORST_CASE_S = 3 * 8.0 + 5.0


def test_ticketing_ceiling_exceeds_the_glpi_worst_case() -> None:
    assert ticketing_timeout_s() >= _GLPI_WORST_CASE_S


def test_knowledge_ceiling_exceeds_the_search_budget() -> None:
    # The knowledge MCP server bounds its own /search call at 5s.
    assert kt._mcp_timeout_s() > 5.0


def test_both_ceilings_are_configurable(monkeypatch) -> None:
    monkeypatch.setenv("KNOWLEDGE_MCP_TIMEOUT_S", "12.5")
    monkeypatch.setenv("TICKETING_MCP_TIMEOUT_S", "45")
    assert kt._mcp_timeout_s() == 12.5
    assert ticketing_timeout_s() == 45.0


def test_an_unusable_override_falls_back_instead_of_taking_the_line_down(monkeypatch) -> None:
    monkeypatch.setenv("KNOWLEDGE_MCP_TIMEOUT_S", "not-a-number")
    assert kt._mcp_timeout_s() == 9.0

    monkeypatch.setenv("TICKETING_MCP_TIMEOUT_S", "0")
    assert ticketing_timeout_s() == DEFAULT_TICKETING_TIMEOUT_S

    monkeypatch.setenv("TICKETING_MCP_TIMEOUT_S", "-3")
    assert ticketing_timeout_s() == DEFAULT_TICKETING_TIMEOUT_S


def test_an_absent_variable_uses_the_default() -> None:
    assert mcp_timeout_s("A_VARIABLE_NOBODY_SETS", 7.0) == 7.0
