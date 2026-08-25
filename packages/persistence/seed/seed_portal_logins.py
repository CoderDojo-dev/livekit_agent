"""A client-portal login for every seeded customer that lacks one — idempotent.

WHY
---
A customer row is only half a test subject. Half the behaviour worth checking --
the assistant tab, the request list, the billing screen, the per-account
preference store -- is only reachable by signing in AS that customer, and only
three of the eight seeded customers had a login.

Each login IS the customer's own email address, which is how a real portal works
and what a real signup will produce. The password is shared and obvious on
purpose: these are seed rows in a development database, and a per-customer secret
nobody can remember helps nobody.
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


def seed(reset_passwords: bool = False) -> None:
    """Create a login for every customer that lacks one.

    ``reset_passwords`` additionally sets EXISTING client accounts back to
    SEED_PASSWORD. Off by default and explicit on purpose: silently rewriting a
    password somebody chose is the kind of helpfulness that loses an afternoon.
    It exists because accounts seeded by earlier scripts carry passwords nobody
    recorded, which makes them unusable for testing without it.
    """
    passwords = _hasher()
    created: list[tuple[str, str]] = []
    reset: list[str] = []

    with session_scope() as session:
        for customer in session.scalars(select(Customer).order_by(Customer.created_at)):
            existing = session.scalar(
                select(PortalAccount).where(PortalAccount.customer_id == customer.id)
            )
            if existing is not None:
                if reset_passwords:
                    algorithm, params, encoded = passwords.hash_password(SEED_PASSWORD)
                    existing.password_hash = encoded
                    existing.password_algo = algorithm
                    existing.password_params = params
                    # A locked-out account is no more usable than an unknown password.
                    existing.failed_attempts = 0
                    existing.locked_until = None
                    existing.is_active = True
                    reset.append(existing.email)
                continue

            # The customer's OWN email is the login, because that is what a portal
            # login is in production: you sign in with the address the operator
            # already holds for you. The first version of this minted
            # firstname.lastname@portal.test, which is a fake domain nobody owns --
            # fine for a fixture, wrong for a system whose next step is real signups.
            login = (customer.email or "").strip().lower()
            if not login:
                print(f"  skipped {customer.first_name} {customer.last_name}: no email on file")
                continue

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

    if reset:
        print(f"reset {len(reset)} existing passwords to {SEED_PASSWORD}")
        for login in reset:
            print(f"  {login}")
    if created:
        print(f"created {len(created)} portal logins (password: {SEED_PASSWORD})")
        for name, login in created:
            print(f"  {name:<20} {login}")
    if not created and not reset:
        print("every customer already has a portal login - nothing to do")


if __name__ == "__main__":
    sys.exit(seed(reset_passwords="--reset-passwords" in sys.argv))
