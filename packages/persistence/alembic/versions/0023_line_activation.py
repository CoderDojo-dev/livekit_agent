"""Activation de ligne: rendre l'etat "en attente d'activation" representable.

`crm.subscriptions.status` allowed ACTIVE / SUSPENDED / BLOCKED / TERMINATED. Every one of those
describes a line that has already lived. A line that is provisioned but not yet carrying traffic
had nowhere to sit, so "ou en est mon activation ?" had no state to read and the activation
itself had no transition to make - the agent could only report the line as ACTIVE (untrue) or
SUSPENDED (untrue in a different way).

`PENDING_ACTIVATION` closes that. ACTIVATE_LINE then becomes an ordinary guarded transition
PENDING_ACTIVATION -> ACTIVE, validated by the provisioning system exactly like UNBLOCK_SIM
validates BLOCKED -> ACTIVE, and stamping `activation_date` on the way through.

Safety: this WIDENS a CheckConstraint. Every value that satisfied the old constraint satisfies
the new one, so no existing row can be invalidated and no existing write path can start failing.
`provisioning.provisioning_requests.action_type` is an unconstrained String(60), so carrying a
new action type there needs no schema change at all.

Revision ID: 0023_line_activation
Revises: 0022_billing_disputes_installments
"""
from alembic import op

revision = "0023_line_activation"
down_revision = "0022_billing_disputes_installments"
branch_labels = None
depends_on = None

_OLD = "status IN ('ACTIVE','SUSPENDED','BLOCKED','TERMINATED')"
_NEW = "status IN ('PENDING_ACTIVATION','ACTIVE','SUSPENDED','BLOCKED','TERMINATED')"


def upgrade() -> None:
    op.drop_constraint("status", "subscriptions", schema="crm", type_="check")
    op.create_check_constraint("status", "subscriptions", _NEW, schema="crm")


def downgrade() -> None:
    # A line actually waiting on activation has no honest home in the old vocabulary. Park it as
    # SUSPENDED rather than let the constraint fail: SUSPENDED is the state that also means
    # "not carrying traffic", which is the half of the meaning the old vocabulary could express.
    op.execute("UPDATE crm.subscriptions SET status = 'SUSPENDED' WHERE status = 'PENDING_ACTIVATION'")
    op.drop_constraint("status", "subscriptions", schema="crm", type_="check")
    op.create_check_constraint("status", "subscriptions", _OLD, schema="crm")
