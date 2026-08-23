"""Seed the billing history the new facturation use cases need to be demonstrable - idempotent.

WHY THIS EXISTS
---------------
`seed_pilot` gives each postpaid customer ONE invoice and no `billing.invoice_items` at all. Every
capability built for UC-FAC-02/03/05/06/07/08 reads rows that therefore did not exist:

  - **UC-FAC-02** compares the latest invoice with the previous one and explains the delta by
    charge type. With one invoice it can only answer "there is nothing to compare", and with no
    item rows it could not explain a delta even given two.
  - **UC-FAC-03** looks for duplicates. A dataset with one invoice per customer has none, so the
    detector could never be seen to work - nor seen to correctly REFUSE to flag an identical
    monthly bill, which is the harder and more important half.
  - **UC-FAC-05** reads a dated schedule. No plan existed.
  - **UC-FAC-06/07** read disputes. The table was created empty.

WHAT IT IS NOT
--------------
Not mock plumbing. Every row goes through the ORM into the same tables the execution-service
writes at runtime and is read back through the same projections. Open a real dispute on a call and
it appears alongside these; delete one here and the screen loses it. The only thing "seeded" is
that nobody had to spend four months being billed to produce a history.

THE STORY IT TELLS
------------------
Amine (postpaid) has four months of invoices. The middle two are steady at 51.170 TND; the last
jumps to 112.812 because of a roaming trip (+42.000) and a data overage (+9.800) - so
`explain_invoice_increase` has a real, ranked, truthful answer, and both new charge types are
genuinely new rather than merely larger.

Karim carries a genuine double billing: two invoices for the SAME period at the SAME amount, which
`find_duplicate_invoices` grades `certain`, plus two card payments minutes apart. Amine's steady
months are the control: same amount, one month apart, which the detector must NOT flag.

IDEMPOTENT, and never on a timestamp. Every guard is a stable natural key - `invoice_number`,
`payments.idempotency_key`, `disputes.reference` - so a second run inserts nothing.

    DATABASE_URL=... python -m seed.seed_billing_history
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from persistence.engine import session_scope
from persistence.models.billing import (
    Account,
    Dispute,
    Invoice,
    InvoiceItem,
    Payment,
    PaymentPlan,
    PaymentPlanInstallment,
)
from persistence.models.crm import Customer

# The pilot callers, by the stable identity seed_pilot gives them.
AMINE_CIN = "11224087"
KARIM_CIN = "55662256"

_TAX_RATE = 0.19


def _items(*rows: tuple[str, str, float]) -> list[dict]:
    """(charge_type, description, amount) -> item payloads."""
    return [
        {"charge_type": charge_type, "description": description, "amount": amount}
        for charge_type, description, amount in rows
    ]


# --- Amine: four steady-then-spiking months --------------------------------------------------
_STEADY = _items(
    ("subscription", "Forfait Flexi mensuel", 30.000),
    ("data", "Consommation data incluse", 8.000),
    ("voice", "Appels nationaux", 4.000),
    ("sms", "SMS nationaux", 1.000),
)

_SPIKE = _items(
    ("subscription", "Forfait Flexi mensuel", 30.000),
    ("data", "Consommation data incluse", 8.000),
    ("voice", "Appels nationaux", 4.000),
    ("sms", "SMS nationaux", 1.000),
    ("roaming", "Itinérance internationale — Italie", 42.000),
    ("data_overage", "Dépassement forfait data (2,4 Go)", 9.800),
)

AMINE_INVOICES = [
    {
        "number": "INV-2026-05-100021", "period": (date(2026, 5, 1), date(2026, 5, 31)),
        "issued": date(2026, 6, 1), "due": date(2026, 6, 15),
        "items": _STEADY, "total": 51.170, "outstanding": 0.0, "status": "paid",
    },
    {
        "number": "INV-2026-06-100021", "period": (date(2026, 6, 1), date(2026, 6, 30)),
        "issued": date(2026, 7, 1), "due": date(2026, 7, 15),
        "items": _STEADY, "total": 51.170, "outstanding": 0.0, "status": "paid",
    },
    {
        "number": "INV-2026-07-100021", "period": (date(2026, 7, 1), date(2026, 7, 31)),
        "issued": date(2026, 8, 1), "due": date(2026, 8, 15),
        "items": _SPIKE, "total": 112.812, "outstanding": 112.812, "status": "issued",
    },
]

# --- Karim: the genuine duplicate -------------------------------------------------------------
_KARIM_ITEMS = _items(
    ("subscription", "Forfait Business mensuel", 45.000),
    ("data", "Consommation data", 12.000),
    ("voice", "Appels nationaux et internationaux", 4.600),
)

KARIM_INVOICES = [
    {
        "number": "INV-2026-06-100078", "period": (date(2026, 6, 1), date(2026, 6, 30)),
        "issued": date(2026, 7, 1), "due": date(2026, 7, 15),
        "items": _KARIM_ITEMS, "total": 73.294, "outstanding": 0.0, "status": "paid",
    },
    {
        # The duplicate: same period, same total, issued four days later. This is the pair
        # find_duplicate_invoices grades `certain` - two invoices for one month cannot both be
        # legitimate.
        "number": "INV-2026-06-100079", "period": (date(2026, 6, 1), date(2026, 6, 30)),
        "issued": date(2026, 7, 5), "due": date(2026, 7, 20),
        "items": _KARIM_ITEMS, "total": 73.294, "outstanding": 73.294, "status": "issued",
    },
]


def _customer(session, national_id: str) -> Customer | None:
    return session.scalar(select(Customer).where(Customer.national_id == national_id))


def _account(session, customer: Customer) -> Account | None:
    return session.scalar(select(Account).where(Account.customer_id == customer.id))


def _add_invoice(session, customer: Customer, account: Account, spec: dict) -> Invoice | None:
    """Insert one invoice with its item lines; skip if the number already exists."""
    if session.scalar(select(Invoice).where(Invoice.invoice_number == spec["number"])):
        return None

    subtotal = round(sum(item["amount"] for item in spec["items"]), 3)
    invoice = Invoice(
        account=account, customer=customer, invoice_number=spec["number"],
        period_start=spec["period"][0], period_end=spec["period"][1],
        issue_date=spec["issued"], due_date=spec["due"],
        subtotal=subtotal, tax_amount=round(subtotal * _TAX_RATE, 3),
        total_amount=spec["total"], outstanding_amount=spec["outstanding"],
        currency_code="TND", status=spec["status"],
    )
    session.add(invoice)
    session.flush()
    for item in spec["items"]:
        session.add(InvoiceItem(
            invoice_id=invoice.id, description=item["description"],
            charge_type=item["charge_type"], quantity=1,
            unit_price=item["amount"], amount=item["amount"],
        ))
    return invoice


def _add_payment(session, customer: Customer, account: Account, invoice: Invoice | None,
                 amount: float, key: str, when: datetime, method: str = "card") -> bool:
    if session.scalar(select(Payment).where(Payment.idempotency_key == key)):
        return False
    session.add(Payment(
        account_id=account.id, invoice_id=invoice.id if invoice is not None else None,
        customer_id=customer.id, amount=amount, currency_code="TND", method=method,
        gateway_reference=f"SEED-{key[-8:].upper()}", idempotency_key=key,
        status="succeeded", paid_at=when,
    ))
    return True


def seed() -> None:
    """Insert the billing history the facturation use cases read; safe to re-run."""
    counts = {"invoices": 0, "items": 0, "payments": 0, "plans": 0, "installments": 0,
              "disputes": 0}

    with session_scope() as session:
        amine = _customer(session, AMINE_CIN)
        karim = _customer(session, KARIM_CIN)
        if amine is None and karim is None:
            print("pilot customers not found - run seed_pilot first")
            return

        # --- Amine: history + the spike ---
        if amine is not None:
            account = _account(session, amine)
            if account is None:
                print("Amine has no billing account - skipping")
            else:
                spike: Invoice | None = None
                for spec in AMINE_INVOICES:
                    invoice = _add_invoice(session, amine, account, spec)
                    if invoice is None:
                        continue
                    counts["invoices"] += 1
                    counts["items"] += len(spec["items"])
                    if spec["status"] == "paid":
                        if _add_payment(
                            session, amine, account, invoice, spec["total"],
                            f"seed-pay-{spec['number']}",
                            datetime.combine(spec["due"], datetime.min.time(), UTC),
                        ):
                            counts["payments"] += 1
                    else:
                        spike = invoice

                # An installment plan on the spike: three months, so UC-FAC-05 has a real
                # schedule to read back rather than a count and an average.
                if spike is not None and not session.scalar(
                    select(PaymentPlan).where(PaymentPlan.customer_id == amine.id)
                ):
                    plan = PaymentPlan(
                        account_id=account.id, customer_id=amine.id,
                        total_amount=spike.total_amount, installment_count=3,
                        installment_amount=37.604, deferral_until=date(2026, 9, 15),
                        status="active",
                    )
                    session.add(plan)
                    session.flush()
                    counts["plans"] += 1
                    # 112.812 over three: the remainder rides on the first, so the plan closes
                    # out exactly - the same rule build_installment_schedule applies at runtime.
                    schedule = [
                        (1, date(2026, 9, 15), 37.604),
                        (2, date(2026, 10, 15), 37.604),
                        (3, date(2026, 11, 14), 37.604),
                    ]
                    for sequence, due_date, amount in schedule:
                        session.add(PaymentPlanInstallment(
                            payment_plan_id=plan.id, customer_id=amine.id, sequence=sequence,
                            due_date=due_date, amount=amount, currency_code="TND",
                            status="pending",
                        ))
                        counts["installments"] += 1

                # A resolved dispute, so the Requests/Disputes surfaces have a closed row and not
                # only open ones - the same coverage gap seed_portal_activity fixed for tickets.
                if not session.scalar(
                    select(Dispute).where(Dispute.reference == "REC-2026-000041")
                ):
                    session.add(Dispute(
                        customer_id=amine.id, account_id=account.id,
                        reference="REC-2026-000041", reason_code="unrecognized_charge",
                        disputed_amount=9.800, currency_code="TND",
                        description="Frais de dépassement data non reconnus par le client.",
                        status="resolved_accepted",
                        sla_due_at=datetime(2026, 8, 6, 12, 0, tzinfo=UTC),
                        resolution_note="Geste commercial accordé, montant crédité.",
                        resolved_at=datetime(2026, 8, 5, 9, 30, tzinfo=UTC),
                        resolved_by="superviseur", opened_via="agent",
                    ))
                    counts["disputes"] += 1

        # --- Karim: the duplicate + the claim about it ---
        if karim is not None:
            account = _account(session, karim)
            if account is None:
                print("Karim has no billing account - skipping")
            else:
                paid_invoice: Invoice | None = None
                duplicate: Invoice | None = None
                for spec in KARIM_INVOICES:
                    invoice = _add_invoice(session, karim, account, spec)
                    if invoice is None:
                        continue
                    counts["invoices"] += 1
                    counts["items"] += len(spec["items"])
                    if spec["status"] == "paid":
                        paid_invoice = invoice
                    else:
                        duplicate = invoice

                # Two card payments four minutes apart: the payment-side duplicate, which the
                # detector grades `likely` and never `certain`.
                if paid_invoice is not None:
                    base = datetime(2026, 7, 10, 14, 0, tzinfo=UTC)
                    for index, offset in enumerate((0, 4)):
                        if _add_payment(
                            session, karim, account, paid_invoice, 73.294,
                            f"seed-pay-dup-{index}", base + timedelta(minutes=offset),
                        ):
                            counts["payments"] += 1

                if duplicate is not None and not session.scalar(
                    select(Dispute).where(Dispute.reference == "REC-2026-000078")
                ):
                    session.add(Dispute(
                        customer_id=karim.id, account_id=account.id, invoice_id=duplicate.id,
                        reference="REC-2026-000078", reason_code="double_billing",
                        disputed_amount=73.294, currency_code="TND",
                        description="Deux factures reçues pour le mois de juin.",
                        status="under_review",
                        sla_due_at=datetime.now(UTC) + timedelta(hours=72),
                        invoice_prior_status=duplicate.status, opened_via="agent",
                    ))
                    # Opening a dispute takes the invoice out of automatic FIFO settlement, the
                    # same effect the execution projection applies. Seeding the dispute without
                    # it would leave the two disagreeing.
                    duplicate.status = "disputed"
                    counts["disputes"] += 1

    summary = ", ".join(f"{value} {name}" for name, value in counts.items() if value)
    print(f"billing history seeded: {summary or 'nothing new (already seeded)'}")


if __name__ == "__main__":
    seed()
