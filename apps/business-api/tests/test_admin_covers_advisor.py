"""The administrator is never locked out of the advisor's work.

WHY THIS EXISTS
---------------
The dashboard has "worker" surfaces -- the callback queue, customer 360, service
actions -- gated at ``conseiller``. Rank makes an administrator a superset of an
advisor, but that is a property of one comparison operator: change the ``>=`` in
require_role to ``==``, or gate a new route to exactly ``conseiller``, and an
administrator silently loses the ability to do the job they are meant to
supervise. Nothing else in the suite would notice.

The gated routes are read OUT OF THE APP rather than listed here, so a route
added tomorrow is covered by this test today.
"""
from __future__ import annotations

import pytest
from business_api.security import _ROLE_RANK, require_role, role_rank

ADMIN = "administrateur"


def _minimum_rank(dependency) -> int | None:
    """The rank a require_role() dependency demands, read from its closure.

    require_role builds a closure over ``minimum_rank``; nothing else in the app
    does, which is what makes this a reliable way to recognise a role gate.
    """
    call = getattr(dependency, "call", dependency)
    closure = getattr(call, "__closure__", None) or ()
    names = getattr(getattr(call, "__code__", None), "co_freevars", ()) or ()
    for name, cell in zip(names, closure, strict=False):
        if name == "minimum_rank":
            return cell.cell_contents
    return None


def _gated_routes():
    """(method, path, minimum_rank) for every role-gated route in the app."""
    from business_api.main import app

    found = []
    for route in app.routes:
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        for sub in dependant.dependencies:
            rank = _minimum_rank(sub)
            if rank is not None:
                methods = sorted(getattr(route, "methods", {"GET"}))
                found.append((",".join(methods), route.path, rank))
    return found


def test_the_recogniser_actually_recognises_a_gate():
    """Guards the test itself: if require_role stopped using that closure name,
    _gated_routes would silently return nothing and every assertion below would
    pass vacuously."""
    assert _minimum_rank(require_role("superviseur")) == _ROLE_RANK["superviseur"]
    assert _minimum_rank(lambda: None) is None


def test_the_app_has_role_gated_routes_to_check():
    assert len(_gated_routes()) > 10, "no gates found - the recogniser has drifted"


@pytest.mark.parametrize("minimum", sorted(_ROLE_RANK))
def test_an_administrator_outranks_every_role(minimum):
    assert role_rank(ADMIN) >= _ROLE_RANK[minimum]


def test_no_route_is_out_of_reach_for_an_administrator():
    """Every gate in the app, including advisor-level ones."""
    locked_out = [
        (method, path, rank)
        for method, path, rank in _gated_routes()
        if role_rank(ADMIN) < rank
    ]
    assert not locked_out, f"administrator cannot reach: {locked_out}"


def test_the_advisor_surfaces_are_reachable_by_an_administrator():
    """Named explicitly, because these are the ones the dashboard calls "worker".

    The generic test above would still pass if these routes lost their gate
    entirely; this one fails if they stop existing at all.
    """
    wanted = {
        "/api/v1/callbacks",
        "/api/v1/callbacks/claim",
        "/api/v1/callbacks/{callback_id}/complete",
        "/api/v1/callbacks/{callback_id}/cancel",
        "/api/v1/callbacks/reserve",
        "/api/v1/customers/{customer_id}/360",
        "/api/v1/customers/{customer_id}/ledger",
    }
    gated = {path: rank for _, path, rank in _gated_routes()}
    missing = wanted - set(gated)
    assert not missing, f"advisor surfaces missing from the app: {sorted(missing)}"
    for path in wanted:
        assert role_rank(ADMIN) >= gated[path], f"{path} is out of reach for an administrator"
