"""One place for the MCP client timeout policy of every toolset.

WHY THIS EXISTS
---------------
``MCPServerHTTP`` defaults ``client_session_timeout_seconds`` to 5, and that
number is enforced: the MCP SDK wraps every request in ``anyio.fail_after`` and
raises ``McpError(REQUEST_TIMEOUT)`` when it expires. A toolset that does not
pass a value therefore inherits a 5-second ceiling regardless of how long the
server behind it can legitimately take.

That is not a cosmetic mismatch. When the ceiling is lower than the server's own
budget, the agent gives up on a request the server is still executing - so a
``create_ticket`` that GLPI is in the middle of accepting comes back to the
caller as a failure, and the retry files a SECOND ticket for the same problem.
A timeout that is too short does not make a slow system fast, it makes a correct
system lie.

The rule for every entry below: the client ceiling must EXCEED the worst case
the server can spend, so the only thing that ever trips it is an outage.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def mcp_timeout_s(env_var: str, default: float) -> float:
    """Read a timeout from ``env_var``; an unusable value falls back to ``default``.

    A malformed override must not take the phone line down, and it must not be
    silent either - a worker started with ``TICKETING_MCP_TIMEOUT_S=hi`` is
    misconfigured and someone needs to see that in the logs.
    """
    raw = os.environ.get(env_var)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning("%s=%r is not a number; using %.1fs", env_var, raw, default)
        return default
    if value <= 0:
        logger.warning("%s=%r must be positive; using %.1fs", env_var, raw, default)
        return default
    return value


# --------------------------------------------------------------------------- #
# The ticketing ceiling, and the arithmetic behind it
# --------------------------------------------------------------------------- #
#
# One ticketing tool call is not one HTTP request. create_ticket spends, worst
# case: openSession + POST /Ticket + killSession against GLPI, each bounded by
# GLPI_HTTP_TIMEOUT_S (8s by default, see mcp-servers/ticketing-glpi/src/
# ticketing_glpi/adapters/glpi_client.py), plus a 5s post to notification-service
# for the written confirmation. Roughly 29s of budget the server is entitled to
# spend before anything is actually wrong.
#
# tools.ticket_tools._mcp_call used to pass NO ceiling at all: ClientSession
# defaults read_timeout_seconds to None, which means anyio.fail_after(None) --
# no bound whatsoever. A ticketing call that never came back never came back,
# the LiveKit turn sat in `await gather(*tool_tasks)` forever, and the caller
# heard nothing until they spoke again and interrupted into a fresh turn. That
# is the "the agent freezes and only wakes up when I talk" failure.
#
# 30s is an OUTAGE guard, not a working budget: GLPI answers in well under a
# second when healthy, a dead endpoint refuses the connection immediately, and
# every layer underneath already has its own tighter timeout. Lower it (together
# with GLPI_HTTP_TIMEOUT_S, keeping this one above 3x that plus 5s) if you would
# rather fail fast on a sick-but-reachable GLPI than wait it out.
TICKETING_TIMEOUT_ENV = "TICKETING_MCP_TIMEOUT_S"
DEFAULT_TICKETING_TIMEOUT_S = 30.0


def ticketing_timeout_s() -> float:
    """Ceiling for one complete ticketing MCP exchange: connect, initialize, call."""
    return mcp_timeout_s(TICKETING_TIMEOUT_ENV, DEFAULT_TICKETING_TIMEOUT_S)
