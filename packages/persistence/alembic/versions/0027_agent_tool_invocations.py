"""Record which tool each persona called, and whether it worked.

THE GAP
-------
The console can say how many calls a persona handled and how many tokens it
spent, and nothing at all about what it DID during those calls. "Which tools does
the billing agent actually reach for?" and "is the ticketing tool failing?" had no
answer anywhere in the platform — not an approximate one, none.

The three places that looked like they might already hold it do not:

  * `execution.action_ledger` records WRITE actions only (six types), carries no
    persona column, and — measured on the current database — none of its 18 rows
    join to `conversation.call_sessions` at all. It cannot attribute anything.
  * The Prometheus `actions` counter has no agent label and expires with the
    scrape retention window, so it can answer "how many today" and never "which
    agent, over the last month".
  * `conversation.turns.detected_intent` is what the caller wanted, not what the
    agent ran.

So this is a new fact, captured at the one place that knows it: the worker's
`function_tools_executed` handler, which fires once per batch of tool calls and
can see both the tool outcome and the persona holding the turn.

ATTRIBUTION IS EXACT, AND DELIBERATELY UNLIKE THE CALL ROLLS
------------------------------------------------------------
`SupervisionRepository.agent_activity` attributes call duration NON-exclusively —
every persona observed in a call receives that call's whole duration — because a
call genuinely cannot be divided between them without inventing a boundary. A
tool call has no such problem: exactly one persona was holding the turn when it
ran, and the worker knows which one. Recording it per-persona is therefore honest
here in a way that splitting a call's duration never would be.

WHY duration_ms IS NULLABLE
---------------------------
It is derived from the two timestamps the SDK puts on the call and its output. A
tool that raises `StopResponse` produces no output row, so there is no second
timestamp and no duration. That is recorded as absent rather than as zero: zero
would say "instantaneous", which is a different and false claim.

Safety: one new table, no changes to existing ones, no backfill. Rows written
before this simply do not exist, and the console's windows show what is there.

Revision ID: 0027_agent_tool_invocations
Revises: 0026_notification_provider_reference
"""
from alembic import op
import sqlalchemy as sa

revision = "0027_agent_tool_invocations"
down_revision = "0026_notification_provider_reference"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_tool_invocations",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            server_default=sa.text("uuid_generate_v4()"),
            nullable=False,
        ),
        sa.Column("session_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent", sa.String(length=80), nullable=False),
        sa.Column("tool_name", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agent_tool_invocations"),
        # CASCADE: these rows describe a call. When the call is deleted for
        # retention, its tool history goes with it rather than becoming orphaned
        # counts that no longer belong to anything.
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["conversation.call_sessions.id"],
            name="fk_agent_tool_invocations_session_id_call_sessions",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('succeeded','failed')", name="ck_agent_tool_invocations_status"
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_agent_tool_invocations_duration_non_negative",
        ),
        schema="conversation",
    )
    # The console's only question is "in this window, per agent, which tools?",
    # so the window column leads and the agent follows it.
    op.create_index(
        "ix_agent_tool_invocations_occurred_agent",
        "agent_tool_invocations",
        ["occurred_at", "agent"],
        schema="conversation",
    )
    op.create_index(
        "ix_agent_tool_invocations_tool",
        "agent_tool_invocations",
        ["tool_name"],
        schema="conversation",
    )
    op.create_index(
        "ix_agent_tool_invocations_session_id",
        "agent_tool_invocations",
        ["session_id"],
        schema="conversation",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_tool_invocations_session_id",
        table_name="agent_tool_invocations",
        schema="conversation",
    )
    op.drop_index(
        "ix_agent_tool_invocations_tool",
        table_name="agent_tool_invocations",
        schema="conversation",
    )
    op.drop_index(
        "ix_agent_tool_invocations_occurred_agent",
        table_name="agent_tool_invocations",
        schema="conversation",
    )
    op.drop_table("agent_tool_invocations", schema="conversation")
