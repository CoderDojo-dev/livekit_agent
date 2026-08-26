"""ai-knowledge-rag MCP server (streamable HTTP) exposing knowledge_search only (review note 1).

Run: python -m ai_knowledge_rag.server  (serves streamable HTTP at http://HOST:PORT/mcp)
GLPI ticketing lives in the separate ticketing-glpi server (Phase 9).
"""
from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from ai_knowledge_rag.tools.knowledge_search import (
    aclose_client,
    knowledge_search,
    warm_client,
)

# Same gap as knowledge-service: uvicorn configures its own loggers and leaves the root at
# WARNING with no handler, so this server's INFO lines never reached `docker logs`. The retry
# and warm-up in tools/knowledge_search.py are only worth having if an operator can see them
# working — a search that succeeded on its second attempt looks identical to one that succeeded
# on its first unless the attempt is logged. Guarded, so a real logging setup wins.
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_server: FastMCP) -> AsyncIterator[None]:
    """Open the connection to knowledge-service at boot, and release it at shutdown.

    The first knowledge_search of a process used to pay DNS plus TCP on a live
    caller's line, and on the one occasion it was measured that cost ~9.8 s and
    came back "unreachable" — see the version-3 note in tools/knowledge_search.py.
    Doing it here means the pool is already open before the first caller exists,
    and the only thing a search ever waits for is the search.

    Neither half can fail the server: warm_client swallows its own errors, and the
    close is best-effort by the same reasoning.
    """
    await warm_client()
    try:
        yield
    finally:
        await aclose_client()


mcp = FastMCP(
    "ai-knowledge-rag",
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8201")),
    lifespan=lifespan,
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