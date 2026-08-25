"""messaging-gateway MCP server (streamable HTTP). Run: python -m messaging_gateway.server (/mcp)."""
from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from messaging_gateway.tools.messaging_ops import send_sms, send_whatsapp

mcp = FastMCP(
    "messaging-gateway",
    host=os.getenv("MCP_HOST", "0.0.0.0"),
    port=int(os.getenv("MCP_PORT", "8203")),
)

for _tool in (send_sms, send_whatsapp):
    mcp.tool()(_tool)


@mcp.custom_route("/health", methods=["GET"])
async def health(_request: Request) -> JSONResponse:
    """Liveness probe. See ai_knowledge_rag.server.health for the full reasoning.

    Reports whether Twilio credentials are present, without contacting Twilio:
    a liveness probe must not depend on a third party being reachable.
    """
    configured = bool(os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"))
    return JSONResponse({
        "status": "ok",
        "service": "messaging-gateway",
        "twilio": "configured" if configured else "unconfigured",
    })


def main() -> None:
    """Serve the MCP server over streamable HTTP (endpoint path: /mcp)."""
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()