"""Conversation & agent-runtime schema (spec section 11): the durable record of every call.

Written by the agent-worker through a NON-BLOCKING async writer (never on the voice path).
Turns / sentiment_samples are append-only; the supervisor-dashboard (P4) reads these.
"""
from __future__ import annotations

import datetime
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from persistence.base import Base, UUIDPrimaryKey

_LANG = "detected_language IN ('fr','ar','en')"


class CallSession(UUIDPrimaryKey, Base):
    __tablename__ = "call_sessions"
    __table_args__ = (
        CheckConstraint("channel IN ('voice','chat')", name="channel"),
        CheckConstraint(
            "final_disposition IN ('resolved','escalated','dropped','abandoned')", name="disposition"
        ),
        {"schema": "conversation"},
    )

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.customers.id"), index=True
    )
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.subscriptions.id")
    )
    msisdn: Mapped[str | None] = mapped_column(String(20))  # raw caller id, pre-resolution only
    channel: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'voice'"))
    livekit_room: Mapped[str | None] = mapped_column(String(120))
    start_time: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    end_time: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    final_disposition: Mapped[str | None] = mapped_column(String(20))
    max_frustration_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False, server_default=text("0"))
    recording_consent: Mapped[bool | None] = mapped_column(Boolean)
    audio_record_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AgentUsageEvent(UUIDPrimaryKey, Base):
    """One provider-reported LLM usage metric, attributed at capture time."""

    __tablename__ = "agent_usage_events"
    __table_args__ = (
        CheckConstraint("input_tokens >= 0", name="input_tokens_non_negative"),
        CheckConstraint("output_tokens >= 0", name="output_tokens_non_negative"),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversation.call_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent: Mapped[str] = mapped_column(String(80), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(80))
    model: Mapped[str | None] = mapped_column(String(160))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    occurred_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class AgentToolInvocation(UUIDPrimaryKey, Base):
    """One function-tool call made by one persona, recorded when it finished.

    WHY THIS TABLE EXISTS
    ---------------------
    Nothing recorded tool use. execution.action_ledger holds WRITE actions only
    and carries no persona attribution, and the Prometheus `actions` counter is
    neither per-agent nor durable past its retention window. So "which tools does
    each agent actually reach for, and do they succeed" could not be answered at
    all -- not approximately, not at all.

    ATTRIBUTION IS EXACT HERE, unlike the call/duration rolls in
    SupervisionRepository.agent_activity, which are deliberately NON-EXCLUSIVE:
    every persona seen in a call receives that call's whole duration, because a
    call cannot be cut up between them honestly. A tool call is different -- one
    persona was holding the turn when it ran, and the worker knows which. Do not
    "improve" this later by spreading a tool call across the personas in a
    session; that would make the number wrong.
    """

    __tablename__ = "agent_tool_invocations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('succeeded','failed')", name="status"
        ),
        CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0", name="duration_non_negative"
        ),
        Index("ix_agent_tool_invocations_occurred_agent", "occurred_at", "agent"),
        Index("ix_agent_tool_invocations_tool", "tool_name"),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversation.call_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent: Mapped[str] = mapped_column(String(80), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    #: Wall time from the model asking for the tool to the tool answering. Null
    #: when the SDK did not report both timestamps -- absent, never guessed at.
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    occurred_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Turn(UUIDPrimaryKey, Base):
    __tablename__ = "turns"
    __table_args__ = (
        CheckConstraint("speaker IN ('caller','agent')", name="speaker"),
        CheckConstraint(_LANG, name="language"),
        UniqueConstraint("session_id", "turn_index", "speaker", name="session_turn_speaker"),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation.call_sessions.id"), nullable=False, index=True
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str] = mapped_column(String(10), nullable=False)
    active_agent: Mapped[str | None] = mapped_column(String(40))
    detected_language: Mapped[str | None] = mapped_column(String(10))
    transcript_masked: Mapped[str | None] = mapped_column(Text)  # PII-masked (pii-shield)
    detected_intent: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class SentimentSample(UUIDPrimaryKey, Base):
    __tablename__ = "sentiment_samples"
    __table_args__ = (
        CheckConstraint("label IN ('positive','neutral','negative','angry')", name="label"),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation.call_sessions.id"), nullable=False, index=True
    )
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    label: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class EscalationCase(UUIDPrimaryKey, Base):
    __tablename__ = "escalation_cases"
    __table_args__ = (
        CheckConstraint("target IN ('manager_agent','human_advisor')", name="target"),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ('transferred','queued','callback_scheduled','resolved')",
            name="resolution",
        ),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation.call_sessions.id"), nullable=False
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("crm.customers.id"))
    trigger: Mapped[str] = mapped_column(String(40), nullable=False)  # spec Appendix A
    target: Mapped[str] = mapped_column(String(20), nullable=False)
    dossier: Mapped[dict] = mapped_column(JSONB, nullable=False)
    resolution: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class CallbackSchedule(UUIDPrimaryKey, Base):
    __tablename__ = "callback_schedules"
    __table_args__ = (
        CheckConstraint("status IN ('pending','completed','cancelled')", name="status"),
        {"schema": "conversation"},
    )

    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation.call_sessions.id")
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("crm.customers.id"))
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm.subscriptions.id")
    )
    scheduled_time: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    priority_level: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"))
    # Lifecycle: who took it, what the caller actually asked for, and how it ended. Without these
    # a scheduled callback is a promise nobody can prove was kept.
    assigned_advisor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("routing.advisors.id", ondelete="SET NULL")
    )
    preferred_window: Mapped[str | None] = mapped_column(String(120))
    reason: Mapped[str | None] = mapped_column(String(60))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    outcome_note: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )