"""Store the provider's message id so a queued notification can be resolved later.

THE GAP
-------
`billing.notifications` recorded what this platform ASKED a provider to do and never what the
provider went on to do. Twilio answers a create call with 201 Created and status "queued": that
is acceptance, not delivery. The outcome is decided seconds later, asynchronously, and until now
nothing on this side could ever learn it. The consequence was measurable — at 22:15:44 on
23 Aug the log recorded a WhatsApp message as delivered while Twilio's own log recorded the same
message failed with error 63015, the recipient not being joined to the sandbox.

WHY A REFERENCE COLUMN AND NOT A WEBHOOK
----------------------------------------
The textbook answer is a Twilio status callback. A callback needs a URL Twilio can reach from the
public internet, which a laptop running docker compose does not have; the usual workaround is a
tunnel (ngrok and friends), which means a second moving part, a URL that changes on every
restart, and an inbound hole into a machine that is also holding customer data.

Storing the provider's own message id removes the need for any of that. The id is the handle
Twilio already gives us on the create call, and with it the outcome can simply be ASKED FOR on a
schedule — outbound, authenticated, no inbound exposure, nothing to keep alive between restarts.
Pull rather than push, because the deployment cannot receive a push.

The column is deliberately generic: `provider_reference`, not `twilio_sid`. SMTP already returns
a reference of its own shape, and a future provider will return a third.

Safety: one nullable additive column plus one partial index. No constraint changes, no
backfill — rows written before this simply have no reference and are never reconciled, which is
correct, because their outcome is no longer knowable.

Revision ID: 0026_notification_provider_reference
Revises: 0025_caller_memory
"""
from alembic import op
import sqlalchemy as sa

revision = "0026_notification_provider_reference"
down_revision = "0025_caller_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("provider_reference", sa.String(length=64), nullable=True),
        schema="billing",
    )
    # The reconciler asks one question and only one: "which accepted messages have not yet been
    # resolved?" A partial index answers it without scanning a log that only ever grows, and
    # stays small because a row leaves it as soon as it reaches a terminal status.
    op.create_index(
        "ix_notifications_pending_reconcile",
        "notifications",
        ["created_at"],
        schema="billing",
        postgresql_where=sa.text("status = 'queued' AND provider_reference IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notifications_pending_reconcile", table_name="notifications", schema="billing"
    )
    op.drop_column("notifications", "provider_reference", schema="billing")
