"""GLPI ticket client: full CRUD over the real GLPI REST API.

GLPI is the source of truth for tickets; the Postgres mirror (mirror.py) is a durable, queryable
local projection of it (a cache). There is no mock: the ticketing subsystem only runs against a
real GLPI, so a failure is a real failure the agent must report honestly, never a silent fake.
The client exposes:

    create(customer_id, subject, description, category, priority, requester_glpi_id) -> Ticket
    get(ticket_id)                     -> Ticket | None
    update(ticket_id, **fields)        -> Ticket | None
    resolve(ticket_id, resolution)     -> Ticket | None
    close(ticket_id)                   -> Ticket | None
    delete(ticket_id)                  -> bool
    list_for(requester_glpi_id)        -> list[Ticket]

The live client speaks the documented GLPI REST API (apirest.php): initSession returns a
Session-Token used with the App-Token on every call; tickets are created/read/updated at
/Ticket, searched at /search/Ticket with numeric field ids (12=status, 4=requester,
2=id, 1=name/title), and the numeric status maps to our vocabulary.
"""
from __future__ import annotations

import logging
import os
from contextlib import suppress
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)

# GLPI numeric status codes -> our ticketing.tickets vocabulary.
# GLPI: 1 new, 2 assigned(processing), 3 planned, 4 waiting(pending), 5 solved, 6 closed.
_GLPI_STATUS_TO_LOCAL = {1: "open", 2: "in_progress", 3: "in_progress", 4: "pending",
                         5: "resolved", 6: "closed"}
_LOCAL_TO_GLPI_STATUS = {"open": 1, "in_progress": 2, "pending": 4, "resolved": 5, "closed": 6}

# Our priority vocabulary -> GLPI priority (1 very low .. 6 very high; we use the middle band).
_LOCAL_TO_GLPI_PRIORITY = {"low": 2, "medium": 3, "high": 4, "urgent": 5}

# GLPI search-engine field ids for itemtype Ticket (stable across GLPI 9.5/10.x).
# Per-request ceiling for a single GLPI REST call.
#
# One logical operation is THREE of these -- initSession, the operation itself,
# killSession -- so the worst case an operation can spend is 3x this value, and
# the agent-side ceiling in apps/agent-worker/src/mcp_clients/_timeouts.py
# (TICKETING_MCP_TIMEOUT_S) must stay above 3x this plus the 5s notification post.
# Lower BOTH together to fail faster on a GLPI that is reachable but sick; raising
# this one alone only moves the failure to the agent, where it looks like a
# ticket that was never created and invites a duplicate.
_HTTP_TIMEOUT_S = float(os.getenv("GLPI_HTTP_TIMEOUT_S", "8.0"))

_FIELD_ID = 2
_FIELD_STATUS = 12
_FIELD_REQUESTER = 4
# GLPI User search: field 1 = login name.
_USER_FIELD_NAME = 1


def local_status(glpi_status: int | str | None) -> str:
    """Map a GLPI numeric status to our vocabulary (unknown -> 'open')."""
    try:
        return _GLPI_STATUS_TO_LOCAL.get(int(glpi_status), "open")
    except (TypeError, ValueError):
        return "open"


@dataclass
class Ticket:
    """A GLPI ticket in our terms. ``status`` uses the local vocabulary."""

    ticket_id: str                 # our external id, e.g. "GLPI-42"
    customer_id: str               # our customer UUID (may be "" when read raw from GLPI)
    subject: str
    description: str
    status: str                    # open | in_progress | pending | resolved | closed
    resolution: str | None = None
    category: str = "other"
    priority: str | None = None


def _numeric(ticket_id: str) -> str:
    """The numeric GLPI id from our external 'GLPI-<n>' form."""
    return ticket_id.replace("GLPI-", "").strip()


class LiveGlpiClient:
    """Real GLPI REST client.

    Trace context is injected on every outbound call so a ticket operation stays on the same
    distributed trace as the voice turn that triggered it.
    """

    def __init__(self, base_url: str, app_token: str, user_token: str) -> None:
        self._base = base_url.rstrip("/")
        self._app = app_token
        self._user = user_token

    # -- session / headers -------------------------------------------------------------------
    def _trace_headers(self, headers: dict) -> dict:
        try:
            from observability_kit.telemetry import inject_trace_context
            return inject_trace_context(headers)
        except Exception:
            return headers

    def _open_session(self, client: httpx.Client) -> dict:
        resp = client.get("/initSession", headers=self._trace_headers({
            "App-Token": self._app,
            "Authorization": f"user_token {self._user}",
        }))
        resp.raise_for_status()
        return {"App-Token": self._app, "Session-Token": resp.json()["session_token"]}

    def _kill_session(self, client: httpx.Client, headers: dict) -> None:
        with suppress(Exception):
            client.get("/killSession", headers=headers)

    # -- CRUD --------------------------------------------------------------------------------
    def create(self, customer_id: str, subject: str, description: str,
               category: str = "other", priority: str | None = None,
               requester_glpi_id: int | None = None) -> Ticket:
        payload: dict = {"name": subject, "content": description, "status": 1}
        if priority in _LOCAL_TO_GLPI_PRIORITY:
            payload["priority"] = _LOCAL_TO_GLPI_PRIORITY[priority]
        if requester_glpi_id:
            payload["_users_id_requester"] = int(requester_glpi_id)
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                resp = client.post("/Ticket", headers=self._trace_headers(headers),
                                   json={"input": payload})
                resp.raise_for_status()
                tid = str(resp.json().get("id"))
            finally:
                self._kill_session(client, headers)
        return Ticket(f"GLPI-{tid}", customer_id, subject, description, status="open",
                      category=category, priority=priority)

    def get(self, ticket_id: str) -> Ticket | None:
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                resp = client.get(f"/Ticket/{_numeric(ticket_id)}",
                                  headers=self._trace_headers(headers))
                if resp.status_code == 404:
                    return None
                resp.raise_for_status()
                data = resp.json()
            finally:
                self._kill_session(client, headers)
        # Map the requester back to a caller identity when GLPI returns one.
        requester = data.get("users_id_recipient") or data.get("_users_id_requester") or ""
        return Ticket(
            ticket_id=ticket_id,
            customer_id=str(requester) if requester else "",
            subject=data.get("name", ""),
            description=data.get("content", ""),
            status=local_status(data.get("status", 1)),
        )

    def _put(self, ticket_id: str, fields: dict) -> bool:
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                resp = client.put(f"/Ticket/{_numeric(ticket_id)}",
                                  headers=self._trace_headers(headers),
                                  json={"input": fields})
                if resp.status_code == 404:
                    return False
                resp.raise_for_status()
                return True
            finally:
                self._kill_session(client, headers)

    def update(self, ticket_id: str, subject: str | None = None,
               description: str | None = None, priority: str | None = None,
               status: str | None = None) -> Ticket | None:
        fields: dict = {}
        if subject is not None:
            fields["name"] = subject
        if description is not None:
            fields["content"] = description
        if priority in _LOCAL_TO_GLPI_PRIORITY:
            fields["priority"] = _LOCAL_TO_GLPI_PRIORITY[priority]
        if status in _LOCAL_TO_GLPI_STATUS:
            fields["status"] = _LOCAL_TO_GLPI_STATUS[status]
        if not fields:
            return self.get(ticket_id)
        if not self._put(ticket_id, fields):
            return None
        return self.get(ticket_id)

    def resolve(self, ticket_id: str, resolution: str) -> Ticket | None:
        if not self._put(ticket_id, {"status": 5, "solution": resolution}):
            return None
        return Ticket(ticket_id, customer_id="", subject="", description="",
                      status="resolved", resolution=resolution)

    def close(self, ticket_id: str) -> Ticket | None:
        if not self._put(ticket_id, {"status": 6}):
            return None
        return Ticket(ticket_id, customer_id="", subject="", description="", status="closed")

    def delete(self, ticket_id: str) -> bool:
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                # force_purge deletes rather than moving the ticket to the trash bin.
                resp = client.delete(f"/Ticket/{_numeric(ticket_id)}",
                                     headers=self._trace_headers(headers),
                                     params={"force_purge": "true"})
                if resp.status_code == 404:
                    return False
                resp.raise_for_status()
                return True
            finally:
                self._kill_session(client, headers)

    def list_for(self, requester_glpi_id: int | str) -> list[Ticket]:
        """Search tickets whose requester is ``requester_glpi_id`` (GLPI search field 4)."""
        if not requester_glpi_id:
            return []
        params = {
            "criteria[0][field]": str(_FIELD_REQUESTER),
            "criteria[0][searchtype]": "equals",
            "criteria[0][value]": str(requester_glpi_id),
            "forcedisplay[0]": str(_FIELD_ID),
            "forcedisplay[1]": str(_FIELD_STATUS),
            "range": "0-200",
        }
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                resp = client.get("/search/Ticket", headers=self._trace_headers(headers),
                                  params=params)
                if resp.status_code in (404, 400):
                    return []
                resp.raise_for_status()
                body = resp.json()
            finally:
                self._kill_session(client, headers)
        rows = body.get("data", []) if isinstance(body, dict) else []
        tickets: list[Ticket] = []
        for row in rows:
            # Search rows are keyed by numeric field id (strings). 2=id, 1=title, 12=status.
            gid = row.get(str(_FIELD_ID)) or row.get(_FIELD_ID)
            if gid is None:
                continue
            tickets.append(Ticket(
                ticket_id=f"GLPI-{gid}",
                customer_id=str(requester_glpi_id),
                subject=str(row.get("1", "") or row.get(1, "")),
                description="",
                status=local_status(row.get(str(_FIELD_STATUS)) or row.get(_FIELD_STATUS)),
            ))
        return tickets

    def ensure_user(self, login: str, first_name: str = "", last_name: str = "",
                    email: str = "") -> int | None:
        """Return the GLPI user id for ``login``, creating the user if it does not exist.

        Idempotent: searches by login first (field 1), creates only on miss. This is how a
        telecom customer becomes a GLPI "requester" so their tickets are searchable by user.
        """
        if not login:
            return None
        with httpx.Client(base_url=self._base, timeout=_HTTP_TIMEOUT_S) as client:
            headers = self._open_session(client)
            try:
                found = client.get("/search/User", headers=self._trace_headers(headers), params={
                    "criteria[0][field]": str(_USER_FIELD_NAME),
                    "criteria[0][searchtype]": "equals",
                    "criteria[0][value]": login,
                    "forcedisplay[0]": str(_FIELD_ID),
                    "range": "0-1",
                })
                if found.status_code == 200:
                    body = found.json()
                    rows = body.get("data", []) if isinstance(body, dict) else []
                    if rows:
                        gid = rows[0].get(str(_FIELD_ID)) or rows[0].get(_FIELD_ID)
                        if gid is not None:
                            return int(gid)
                payload: dict = {"name": login}
                if first_name:
                    payload["firstname"] = first_name
                if last_name:
                    payload["realname"] = last_name
                if email:
                    payload["_useremails"] = [email]
                created = client.post("/User", headers=self._trace_headers(headers),
                                      json={"input": payload})
                created.raise_for_status()
                created_body = created.json()
                new_id = created_body.get("id") if isinstance(created_body, dict) else None
                return int(new_id) if new_id is not None else None
            finally:
                self._kill_session(client, headers)


class GlpiConfigError(RuntimeError):
    """The GLPI connection is not configured. Raised at startup rather than degrading to a fake.

    There is no mock ticketing backend: a ticketing system with no real GLPI behind it would
    accept tickets that vanish on restart while looking healthy. Fail loud instead.
    """


def get_glpi_client() -> LiveGlpiClient:
    """Return the live GLPI REST client. Raises GlpiConfigError if GLPI is not configured.

    The ticketing subsystem is live-only: it always talks to a real GLPI. There is no mock path
    and no fallback. If the three GLPI settings are not present, this raises at import time so the
    service refuses to start rather than pretending to store tickets.
    """
    base = os.getenv("GLPI_BASE_URL")
    app = os.getenv("GLPI_APP_TOKEN")
    user = os.getenv("GLPI_USER_TOKEN")
    missing = [name for name, value in
               (("GLPI_BASE_URL", base), ("GLPI_APP_TOKEN", app), ("GLPI_USER_TOKEN", user))
               if not value]
    if missing:
        raise GlpiConfigError(
            "GLPI is not configured; these settings are missing: " + ", ".join(missing)
            + ". The ticketing subsystem is live-only and will not start without a real GLPI."
        )
    logger.info("ticketing: using LiveGlpiClient at %s", base)
    return LiveGlpiClient(base, app, user)
