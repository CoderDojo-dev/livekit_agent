"""ai-knowledge-rag MCP server (streamable HTTP) exposing knowledge_search only (review note 1).

Run: python -m ai_knowledge_rag.server  (serves streamable HTTP at http://HOST:PORT/mcp)
GLPI ticketing lives in the separate ticketing-glpi server (Phase 9).
"""
from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from ai_knowledge_rag.tools.knowledge_search import knowledge_search

mcp = FastMCP(
    "ai-knowledge-rag",
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8201")),
)

mcp.tool()(knowledge_search)


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    """Liveness probe. Same shape as ticketing-glpi, and for the same reason.

    An /mcp-only server answers 404 to everything else, so nothing could tell
    whether this process was alive: scripts/health_check.py fell back to a bare
    TCP connect (a listening socket is not a working service), and the platform
    health registry had to declare it probe_kind "none" while still marking it
    required -- which is what pinned the admin dashboard to "degraded" no matter
    how healthy everything actually was.

    Reports whether the knowledge-service it proxies is CONFIGURED, without
    calling it: a liveness probe that depends on a downstream service fails when
    that service hiccups, which is the opposite of what a liveness probe is for.
    """
    return JSONResponse({
        "status": "ok",
        "service": "ai-knowledge-rag",
        "knowledge_service_url": os.getenv("KNOWLEDGE_SERVICE_URL", ""),
    })


def main() -> None:
    """Serve the MCP server over streamable HTTP (endpoint path: /mcp)."""
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()