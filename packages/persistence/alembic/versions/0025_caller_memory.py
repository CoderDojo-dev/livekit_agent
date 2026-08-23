"""Memoire conversationnelle inter-appels, sous le controle du client.

THE GAP
-------
`SessionUserData` is per-call. Nothing read a caller's previous `conversation.call_sessions` or
`turns` when a new call started, so a customer who rang yesterday about a disputed invoice began
again from zero today: same identity check, same explanation, same question about which invoice.
The rows to do better have existed since 0003; nothing looked at them.

WHY A WATERMARK AND NOT A DELETE
--------------------------------
The obvious design is a "forget me" button that deletes history. It cannot be built here, and
should not be: `audit.audit_ledger` is a hash chain, transcripts feed the retention/anonymisation
job on its own schedule, and a dispute under review is evidence. Deleting rows to satisfy a UI
toggle would break the chain that makes every other guarantee in this platform checkable.

`memory_cleared_at` is a watermark instead. The brief handed to the agent is derived ONLY from
calls after it, so pressing the button genuinely makes the agent start from nothing - which is
what the customer asked for - while the ledger, the transcripts and the retention schedule are
untouched. The two requirements stop being in conflict.

`memory_enabled` defaults to true because a returning caller not having to repeat themselves is
the expected behaviour, not a surprise; the customer can turn it off, and the portal exposes both
controls.

Safety: two additive columns on `crm.customers`, both with defaults, no constraint changed. Every
existing SELECT, INSERT and CheckConstraint is untouched, and nothing reads the columns unless it
asks for them.

Revision ID: 0025_caller_memory
Revises: 0024_backfill_installments
"""
from alembic import op
import sqlalchemy as sa

revision = "0025_caller_memory"
down_revision = "0024_backfill_installments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customers",
        sa.Column(
            "memory_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        schema="crm",
    )
    op.add_column(
        "customers",
        sa.Column("memory_cleared_at", sa.DateTime(timezone=True), nullable=True),
        schema="crm",
    )


def downgrade() -> None:
    op.drop_column("customers", "memory_cleared_at", schema="crm")
    op.drop_column("customers", "memory_enabled", schema="crm")
