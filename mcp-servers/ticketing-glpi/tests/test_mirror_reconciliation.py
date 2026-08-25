"""A ticket changed in GLPI must reach the agent and the portal on its own.

THE FAILURE THIS PINS
lookup_tickets reconciled from GLPI only when the mirror was EMPTY. Every other
read served whatever the mirror held, forever - so a ticket a technician resolved
directly in the GLPI console stayed "open" to the agent and to the portal
indefinitely, and the assistant told the caller their problem was still being
worked on. The one case that needed refreshing (rows that exist, status moved
upstream) was the one case that never got it.

`last_synced_at` had been written on every mirror update since the table existed
and nothing had ever read it to decide anything. Now it decides this.
"""
from __future__ import annotations

import asyncio
import types

import pytest
from ticketing_glpi.tools import glpi_ticket_ops as ops


class _Ticket:
    def __init__(self, ticket_id: str, status: str, subject: str = "panne reseau") -> None:
        self.ticket_id = ticket_id
        self.status = status
        self.subject = subject


class _Glpi:
    """Stands in for GLPI. Counts searches so the TTL can be observed, not assumed."""

    def __init__(self, tickets, fail: bool = False) -> None:
        self.tickets = tickets
        self.fail = fail
        self.searches = 0

    def list_for(self, _requester):
        self.searches += 1
        if self.fail:
            raise ConnectionError("GLPI unreachable")
        return self.tickets


class _Mirror:
    """In-memory stand-in for the Postgres mirror, with a controllable clock."""

    def __init__(self, rows=None, stale: bool = False) -> None:
        self.rows = list(rows or [])
        self.stale = stale
        self.upserts: list[tuple[str, str]] = []
        self.touched = 0

    def read_for_customer(self, _customer_id):
        return list(self.rows)

    def is_stale_for_customer(self, _customer_id, _ttl):
        return self.stale

    def read_glpi_user_id(self, _customer_id):
        return 5

    def upsert_from_glpi(self, ticket_id, _customer_id, subject, status, *a, **k):
        self.upserts.append((ticket_id, status))
        for row in self.rows:
            if row["ticket_id"] == ticket_id:
                row["status"] = status
                if subject:
                    row["subject"] = subject
                break
        else:
            self.rows.append({"ticket_id": ticket_id, "status": status, "subject": subject})
        self.stale = False

    def touch_customer(self, _customer_id):
        self.touched += 1
        self.stale = False


@pytest.fixture
def wire(monkeypatch):
    def _wire(mirror: _Mirror, glpi: _Glpi):
        monkeypatch.setattr(ops, "mirror", types.SimpleNamespace(**{
            name: getattr(mirror, name) for name in
            ("read_for_customer", "is_stale_for_customer", "read_glpi_user_id",
             "upsert_from_glpi", "touch_customer")
        }))
        monkeypatch.setattr(ops, "_glpi", lambda: glpi)
    return _wire


def test_a_fresh_mirror_costs_no_glpi_round_trip(wire):
    """A caller on the phone must not pay for a search the mirror can answer."""
    mirror = _Mirror([{"ticket_id": "GLPI-1", "status": "open", "subject": "panne"}], stale=False)
    glpi = _Glpi([])
    wire(mirror, glpi)

    result = asyncio.run(ops.lookup_tickets("cust-1"))

    assert result[0]["status"] == "open"
    assert glpi.searches == 0


def test_a_stale_mirror_picks_up_a_status_changed_in_glpi(wire):
    """The whole point: a technician resolved it upstream, nobody told us."""
    mirror = _Mirror([{"ticket_id": "GLPI-1", "status": "open", "subject": "panne"}], stale=True)
    glpi = _Glpi([_Ticket("GLPI-1", "resolved")])
    wire(mirror, glpi)

    result = asyncio.run(ops.lookup_tickets("cust-1"))

    assert glpi.searches == 1
    assert result[0]["status"] == "resolved", (
        "a mirror that has rows but stale ones is exactly the case that used to be skipped"
    )


def test_an_empty_mirror_still_reconciles(wire):
    """First contact: history opened outside this platform must still be found."""
    mirror = _Mirror([], stale=False)
    glpi = _Glpi([_Ticket("GLPI-9", "in_progress")])
    wire(mirror, glpi)

    result = asyncio.run(ops.lookup_tickets("cust-1"))

    assert glpi.searches == 1
    assert result[0]["ticket_id"] == "GLPI-9"


def test_a_reconcile_that_changed_nothing_still_refreshes_the_clock(wire):
    """Otherwise a customer whose tickets are simply not moving stays permanently
    stale and pays a GLPI round trip on every single lookup, because
    upsert_from_glpi only bumps last_synced_at on rows it actually wrote."""
    mirror = _Mirror([{"ticket_id": "GLPI-1", "status": "open", "subject": "panne"}], stale=True)
    glpi = _Glpi([_Ticket("GLPI-1", "open")])
    wire(mirror, glpi)

    asyncio.run(ops.lookup_tickets("cust-1"))

    assert mirror.touched == 1
    assert mirror.stale is False


def test_glpi_being_down_serves_the_mirror_instead_of_failing(wire):
    """Slightly stale history is worth having. No history at all is not, and the
    caller's other tools still work."""
    mirror = _Mirror([{"ticket_id": "GLPI-1", "status": "open", "subject": "panne"}], stale=True)
    glpi = _Glpi([], fail=True)
    wire(mirror, glpi)

    result = asyncio.run(ops.lookup_tickets("cust-1"))

    assert result[0]["ticket_id"] == "GLPI-1"
    assert glpi.searches == 1


def test_the_ttl_is_configurable_and_survives_a_bad_value(monkeypatch):
    monkeypatch.setenv("TICKET_MIRROR_TTL_S", "45")
    assert ops._mirror_ttl_s() == 45.0

    monkeypatch.setenv("TICKET_MIRROR_TTL_S", "0")
    assert ops._mirror_ttl_s() == 0.0, "0 must mean 'reconcile every time', not 'use the default'"

    monkeypatch.setenv("TICKET_MIRROR_TTL_S", "soon")
    assert ops._mirror_ttl_s() == ops._DEFAULT_MIRROR_TTL_S

    monkeypatch.delenv("TICKET_MIRROR_TTL_S")
    assert ops._mirror_ttl_s() == ops._DEFAULT_MIRROR_TTL_S
