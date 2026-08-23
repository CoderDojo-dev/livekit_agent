"""Donner un echeancier aux plans accordes avant l'existence de la table.

0022 created `billing.payment_plan_installments` and the execution-service writes one row per
installment from that point on. Plans granted BEFORE it have no schedule at all, and there is a
real difference between "this plan has nothing left to pay" and "this plan's schedule was never
recorded". The read path now reports `schedule_available` so it can say the second honestly
instead of the first - but the better answer is for the schedule to exist.

This reconstructs it from what the plan row already knows: the total, the count, and the first due
date. `deferral_until` is the date the customer was actually promised, so it anchors the schedule;
a plan without one falls back to its creation date plus one cycle, which is what
`_write_installments` does at runtime for the same case.

The split matches `build_installment_schedule` exactly, including the rule that the remainder of
an uneven division rides on the FIRST installment - so a backfilled plan and a plan created after
0022 are indistinguishable, rather than differing by a millime on the last line.

Safety: INSERT only, and only for plans that have NO installment rows, so re-running is a no-op
and a plan whose schedule already exists is never touched. Only `proposed`/`active` plans are
backfilled: a completed or cancelled plan has nothing to pay and inventing due dates for it would
create obligations that do not exist.

Revision ID: 0024_backfill_installments
Revises: 0023_line_activation
"""
from alembic import op

revision = "0024_backfill_installments"
down_revision = "0023_line_activation"
branch_labels = None
depends_on = None

# One row per installment, generated in SQL rather than Python so the backfill is a single
# statement over the whole table instead of a read-modify-write loop per plan.
#
#   base      = total_millimes / count            (integer division, in centimes)
#   remainder = total_millimes % count            (rides on sequence 1)
#   due       = first_due + 30 days * (sequence - 1)
_BACKFILL = """
INSERT INTO billing.payment_plan_installments
    (payment_plan_id, customer_id, sequence, due_date, amount, currency_code, status)
SELECT
    p.id,
    p.customer_id,
    s.sequence,
    COALESCE(p.deferral_until, (p.created_at AT TIME ZONE 'UTC')::date + 30)
        + (30 * (s.sequence - 1)),
    (
        (ROUND(p.total_amount * 100)::bigint / p.installment_count)
        + CASE WHEN s.sequence = 1
               THEN (ROUND(p.total_amount * 100)::bigint % p.installment_count)
               ELSE 0 END
    )::numeric / 100,
    'TND',
    'pending'
FROM billing.payment_plans p
CROSS JOIN LATERAL generate_series(1, p.installment_count) AS s(sequence)
WHERE p.status IN ('proposed', 'active')
  AND p.installment_count >= 1
  AND NOT EXISTS (
      SELECT 1 FROM billing.payment_plan_installments i WHERE i.payment_plan_id = p.id
  )
"""


def upgrade() -> None:
    op.execute(_BACKFILL)


def downgrade() -> None:
    # There is no way to tell a backfilled row from one the execution-service wrote, and deleting
    # a real schedule would be far worse than leaving a reconstructed one in place. Reverting
    # 0022 drops the table outright, which is the honest way to undo this.
    pass
