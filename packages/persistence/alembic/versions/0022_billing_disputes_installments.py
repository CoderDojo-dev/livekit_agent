"""Reclamations de facturation et echeanciers: billing.disputes + billing.payment_plan_installments.

Two absent domains, not two missing columns.

**Disputes.** `billing.invoices.status` has accepted the literal `'disputed'` since 0001 and no
code path has ever set it, because there was nothing to set it *from*: contesting an invoice
raised a GLPI ticket with category `formal_complaint` and stopped there. A ticket carries a
title and a body; it cannot carry the contested amount, a coded reason, an SLA, or a link to the
invoice. "Suivi de reclamation" therefore degraded into "statut de ticket", which answers
"has someone touched the ticket", not "is my money being reviewed". `billing.disputes` is the
claim; the GLPI ticket stays the record of the work and is linked by `ticket_id`.

**Installments.** `payment_plans` stores `installment_count` and an evenly divided
`installment_amount`. That is enough to *grant* a plan and not enough to *service* one: a caller
asks "how many are left and when is the next one", and nothing in the schema knew. Each
installment is now a dated row.

Safety: purely additive. Two new tables, no column added to and no constraint changed on any
existing table, so every existing SELECT/INSERT/UPDATE and CheckConstraint is untouched. The
`payment_plan_id` FK is ON DELETE CASCADE so a cancelled plan takes its schedule with it;
`(payment_plan_id, sequence)` is unique so re-running the generator cannot duplicate a schedule.

Revision ID: 0022_billing_disputes_installments
Revises: 0021_ticket_updated_at
"""
from alembic import op

from persistence.base import Base
from persistence.models.billing import Dispute, PaymentPlanInstallment

revision = "0022_billing_disputes_installments"
down_revision = "0021_ticket_updated_at"
branch_labels = None
depends_on = None

_NEW = [PaymentPlanInstallment.__table__, Dispute.__table__]
_TRIGGERS = [("billing", "payment_plan_installments"), ("billing", "disputes")]


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=_NEW)
    for schema, table in _TRIGGERS:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated BEFORE UPDATE ON {schema}.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION set_updated_at();"
        )

    # The two reads that matter operationally: "my open disputes, newest first" (portal + agent)
    # and "what is due next on this plan" (the installment question). Both are composite because
    # both filter on owner and order on a second column.
    op.create_index(
        "ix_disputes_customer_created",
        "disputes",
        ["customer_id", "created_at"],
        schema="billing",
    )
    op.create_index(
        "ix_installments_plan_due",
        "payment_plan_installments",
        ["payment_plan_id", "due_date"],
        schema="billing",
    )


def downgrade() -> None:
    op.drop_index("ix_installments_plan_due", table_name="payment_plan_installments", schema="billing")
    op.drop_index("ix_disputes_customer_created", table_name="disputes", schema="billing")
    op.execute("DROP TABLE IF EXISTS billing.disputes CASCADE")
    op.execute("DROP TABLE IF EXISTS billing.payment_plan_installments CASCADE")
