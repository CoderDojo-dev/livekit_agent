"""Five more callers, so the platform can be exercised on more than three people — idempotent.

WHY MORE
--------
seed_pilot gives three customers, and three is not enough to see the behaviour that
only appears across a population: language routing (a French, an Arabic and an
English customer must each be written to in their own language), the duplicate
guard on tickets, callback contention for the same advisor slot, and a
notification log with more than one recipient in it.

CONTACT DETAILS ARE REAL ON PURPOSE
-----------------------------------
Every address and number below reaches the operator of this project, because a
seeded customer with a fake address proves nothing: the point of these rows is to
watch a real WhatsApp arrive on a real phone and a real email land in a real
inbox.

crm.customers.email carries a UNIQUE constraint and there are only five real
mailboxes, so the addresses that would otherwise collide use Gmail's
plus-addressing (``name+tag@gmail.com``). Gmail treats everything after ``+`` as a
label and delivers to the base mailbox, so each row is a distinct string to the
database and the same inbox to a human. contact_number has no such constraint, so
the two WhatsApp numbers are simply shared.

Run after `alembic upgrade head` and `seed_pilot`:
    DATABASE_URL=... python -m seed.seed_extra_customers
Then re-run seed_auth_credentials to give the new rows their CIN verifiers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select

from persistence.engine import session_scope
from persistence.models.billing import Account, Invoice
from persistence.models.crm import Customer, Subscription
from persistence.models.ocs import BalanceAccount

TODAY = date.today()

# The two phones that can actually receive WhatsApp from the Twilio sandbox.
PHONE_A = "+21626078277"
PHONE_B = "+21621479411"


@dataclass(frozen=True)
class Spec:
    """One caller, complete enough for the agent to have a real conversation."""

    national_id: str
    first_name: str
    last_name: str
    email: str
    phone: str
    language: str
    msisdn: str
    city: str
    region: str
    plan_type: str
    plan_code: str
    segment: str
    vip: bool = False
    # postpaid: an account and an invoice. prepaid: main + data balances.
    account_number: str = ""
    invoice_number: str = ""
    invoice_total: float = 0.0
    invoice_status: str = "issued"
    account_status: str = "active"
    balances: tuple[tuple[str, float, str], ...] = field(default_factory=tuple)


SPECS: tuple[Spec, ...] = (
    # A French prepaid caller with a nearly empty balance: the shape that asks
    # about recharges and about why data stopped working.
    Spec(
        national_id="20481137", first_name="Sarra", last_name="Mejri",
        email="shoaiebsaad1213@gmail.com", phone=PHONE_A, language="fr",
        msisdn="+21624118902", city="Sfax", region="Sfax",
        plan_type="PREPAID", plan_code="TRANKIL", segment="prepaid_trankil",
        balances=(("main", 1.850, "TND"), ("data", 120, "MB")),
    ),
    # An English postpaid caller in good standing: the control case, and the one
    # that proves a message is NOT sent in French just because French is default.
    Spec(
        national_id="31775402", first_name="Walid", last_name="Ben Amor",
        email="cabaane1999@gmail.com", phone=PHONE_B, language="en",
        msisdn="+21627340155", city="Bizerte", region="Bizerte",
        plan_type="POSTPAID", plan_code="FLEXI", segment="postpaid_flexi",
        account_number="BA-000112", invoice_number="INV-2026-08-100112",
        invoice_total=48.900,
    ),
    # An Arabic fibre customer, VIP, overdue: escalation and billing pressure.
    Spec(
        national_id="44902318", first_name="Ines", last_name="Khelifi",
        email="choiyebsaad2000+ines@gmail.com", phone=PHONE_B, language="ar",
        msisdn="+21622860741", city="Nabeul", region="Nabeul",
        plan_type="POSTPAID", plan_code="FIBER", segment="fiber_home", vip=True,
        account_number="BA-000113", invoice_number="INV-2026-07-100113",
        invoice_total=96.400, invoice_status="overdue", account_status="dunning",
    ),
    # A French postpaid caller with a modest bill: the ordinary case.
    Spec(
        national_id="57310684", first_name="Mehdi", last_name="Slimani",
        email="ws0461646+mehdi@gmail.com", phone=PHONE_A, language="fr",
        msisdn="+21629517263", city="Gabes", region="Gabes",
        plan_type="POSTPAID", plan_code="FLEXI", segment="postpaid_flexi",
        account_number="BA-000114", invoice_number="INV-2026-08-100114",
        invoice_total=31.200,
    ),
    # A subscriber who has NOT claimed a portal login yet. Deliberately left
    # without one by seed_portal_logins so the signup flow always has a subject:
    # signup does not create a customer, it claims the login for a line that
    # already exists, and that path needs an unclaimed line to be testable.
    Spec(
        national_id="70519823", first_name="Nour", last_name="Ayari",
        email="shoaiebsaad1213+nour@gmail.com", phone=PHONE_A, language="fr",
        msisdn="+21625604193", city="Ariana", region="Ariana",
        plan_type="PREPAID", plan_code="TRANKIL", segment="prepaid_trankil",
        balances=(("main", 12.400, "TND"), ("data", 2048, "MB")),
    ),
    # An Arabic prepaid caller with a healthy balance and roaming interest.
    Spec(
        national_id="68224951", first_name="Rania", last_name="Bouzid",
        email="chouaibsaad.contact+rania@gmail.com", phone=PHONE_B, language="ar",
        msisdn="+21621903478", city="Monastir", region="Monastir",
        plan_type="PREPAID", plan_code="TRANKIL", segment="prepaid_trankil",
        balances=(("main", 24.600, "TND"), ("data", 4096, "MB")),
    ),
)


def _build(spec: Spec) -> list:
    """Every row one caller needs, wired through ORM relationships (never raw UUIDs)."""
    customer = Customer(
        national_id=spec.national_id, first_name=spec.first_name, last_name=spec.last_name,
        email=spec.email, contact_number=spec.phone, preferred_language=spec.language,
        segment=spec.segment, vip_flag=spec.vip, fraud_suspected=False,
        city=spec.city, region=spec.region, status="active",
    )
    subscription = Subscription(
        customer=customer, msisdn=spec.msisdn, plan_type=spec.plan_type,
        plan_code=spec.plan_code, status="ACTIVE", roaming_enabled=False,
        activation_date=TODAY - timedelta(days=420),
    )
    rows: list = [customer, subscription]

    if spec.plan_type == "POSTPAID":
        account = Account(
            customer=customer, account_number=spec.account_number, account_type="postpaid",
            billing_cycle_day=15, payment_terms_days=15, currency_code="TND",
            status=spec.account_status,
        )
        issued = TODAY - timedelta(days=20)
        rows += [
            account,
            Invoice(
                account=account, customer=customer, invoice_number=spec.invoice_number,
                period_start=issued - timedelta(days=30), period_end=issued,
                issue_date=issued,
                due_date=issued + timedelta(days=15),
                subtotal=round(spec.invoice_total / 1.19, 3),
                tax_amount=round(spec.invoice_total - spec.invoice_total / 1.19, 3),
                total_amount=spec.invoice_total, outstanding_amount=spec.invoice_total,
                currency_code="TND", status=spec.invoice_status,
            ),
        ]
    for balance_type, value, unit in spec.balances:
        rows.append(
            BalanceAccount(
                subscription=subscription, customer=customer, balance_type=balance_type,
                balance_value=value, balance_unit=unit,
                expiry_date=TODAY + timedelta(days=60), status="active",
            )
        )
    return rows


def seed() -> None:
    """Insert any of the five that are not already present. Safe to run repeatedly."""
    added = 0
    with session_scope() as session:
        for spec in SPECS:
            exists = session.scalar(
                select(Customer).where(Customer.national_id == spec.national_id)
            )
            if exists is not None:
                continue
            session.add_all(_build(spec))
            added += 1
    if added:
        print(f"seeded {added} additional customers (of {len(SPECS)})")
    else:
        print("extra customers already seeded - nothing to do")


if __name__ == "__main__":
    seed()
