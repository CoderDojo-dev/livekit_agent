"""A client-portal login for every seeded customer that lacks one — idempotent.

WHY
---
A customer row is only half a test subject. Half the behaviour worth checking --
the assistant tab, the request list, the billing screen, the per-account
preference store -- is only reachable by signing in AS that customer, and only
three of the eight seeded customers had a login.

The password is shared and obvious on purpose: these are seed rows in a
development database, and a per-customer secret nobody can remember helps nobody.
It is written here rather than generated so the value is discoverable by reading
the file, and the hash is produced by the SAME hasher business-api verifies with
(business_api.infrastructure.auth.passwords), so a login created here is
indistinguishable from one created through signup.

Run after seed_pilot / seed_extra_customers:
    DATABASE_URL=... python -m seed.seed_portal_logins
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from persistence.engine import session_scope
from persistence.models.crm import Customer
from persistence.models.portal_identity import PortalAccount

# Development seed data. Never reuse this anywhere that matters.
SEED_PASSWORD = "client-secret-test-55"


def _hasher():
    """The real hasher, or a clear failure. Never a second implementation.

    A local scrypt call written here would drift from the one that verifies logins
    the first time its parameters changed, and every seeded account would stop
    working for a reason nobody would look for in a seed script.
    """
    try:
        from business_api.infrastructure.auth import passwords
    except ImportError as exc:  # pragma: no cover - depends on install layout
        raise SystemExit(
            "business-api is not importable, so passwords cannot be hashed the way "
            "the login path verifies them. Run this from an environment where "
            "business_api is installed (e.g. inside the business-api container)."
        ) from exc
    return passwords


def seed() -> None:
    passwords = _hasher()
    created: list[tuple[str, str]] = []

    with session_scope() as session:
        for customer in session.scalars(select(Customer).order_by(Customer.created_at)):
            existing = session.scalar(
                select(PortalAccount).where(PortalAccount.customer_id == customer.id)
            )
            if existing is not None:
                continue

            # A login address derived from the person, not from their real mailbox:
            # crm.customers.email is where NOTIFICATIONS go, and a seeded login
            # should never be mistaken for a real address somebody might write to.
            login = f"{customer.first_name}.{customer.last_name}".lower().replace(" ", "-")
            login = f"{login}@portal.test"

            algorithm, params, encoded = passwords.hash_password(SEED_PASSWORD)
            session.add(
                PortalAccount(
                    kind="client",
                    email=login,
                    password_hash=encoded,
                    password_algo=algorithm,
                    password_params=params,
                    role="client",
                    customer_id=customer.id,
                    is_active=True,
                )
            )
            created.append((f"{customer.first_name} {customer.last_name}", login))

    if not created:
        print("every customer already has a portal login - nothing to do")
        return
    print(f"created {len(created)} portal logins (password: {SEED_PASSWORD})")
    for name, login in created:
        print(f"  {name:<20} {login}")


if __name__ == "__main__":
    sys.exit(seed())
