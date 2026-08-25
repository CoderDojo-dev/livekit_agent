"""When the API confirms the time the caller asked for, it must be booked - not re-offered.

This is the exact regression the v71 patch introduced: the anti-hallucination guard rejected the
very instant the business API had just validated.
"""
import types

import pytest
from tasks.callback_schedule_task import CallbackScheduleTask


class _FakeClient:
    """Records what was reserved so the test asserts on the effect, not on the calls."""

    def __init__(self, confirmed: str) -> None:
        self.confirmed = confirmed
        self.reserved_with = None
        self.checked_skill_tag = "<never called>"
        self.slots_skill_tag = "<never called>"

    async def check_time(self, requested: str, skill_tag: str | None = None) -> dict:
        self.checked_skill_tag = skill_tag
        return dict(available=True, reason="ok", slot_start=self.confirmed,
                    slot_minutes=30, remaining=2, local_day="2026-08-03",
                    local_time="14:00", alternatives=[])

    async def reserve(self, slot_start: str, **kwargs) -> dict:
        self.reserved_with = slot_start
        return dict(id="cb-1", scheduled_time=slot_start)

    async def free_slots(self, skill_tag: str | None = None, **kwargs) -> list:
        self.slots_skill_tag = skill_tag
        return []


class _FakeSession:
    """Minimal LiveKit session so the task reaches the booking guard without an agent."""

    def __init__(self, skill_tag: str = "general") -> None:
        self.userdata = types.SimpleNamespace(
            language="fr", current_persona_skill_tag=skill_tag
        )

    async def say(self, text: str, allow_interruptions: bool = True) -> None:
        pass


@pytest.mark.asyncio
async def test_confirmed_counter_proposal_is_booked(monkeypatch):
    confirmed = "2026-08-03T13:00:00+00:00"
    client = _FakeClient(confirmed)
    monkeypatch.setattr("tasks.callback_schedule_task.get_callback_client", lambda: client)

    task = CallbackScheduleTask()
    task._activity = types.SimpleNamespace(session=_FakeSession())
    # Two slots were offered earlier; the caller asks for a third, different time.
    task._slots = [dict(slot_start="2026-08-03T09:00:00+00:00"),
                   dict(slot_start="2026-08-03T09:30:00+00:00")]

    await task.request_other_time(None, "le 3 aout a 14h")

    assert client.reserved_with == confirmed, (
        "the confirmed instant must reach reserve(); if this is None the _match guard "
        "rejected it and the agent silently re-offered the old slots"
    )


@pytest.mark.asyncio
async def test_the_pool_searched_is_the_pool_that_will_serve_the_callback(monkeypatch):
    """/callbacks/check has always taken skill_tag; this task never sent one.

    So a caller escalated by the technical persona was offered GENERALIST
    availability, while the escalation dossier went out claiming skill_tag
    "technical" - a slot checked against one roster and promised against another.
    On the seeded advisors, filtering to technical really does change the answer:
    capacity per slot drops from 6 to 3.
    """
    client = _FakeClient("2026-08-03T13:00:00+00:00")
    monkeypatch.setattr("tasks.callback_schedule_task.get_callback_client", lambda: client)

    task = CallbackScheduleTask()
    task._activity = types.SimpleNamespace(session=_FakeSession(skill_tag="technical"))
    task._slots = [dict(slot_start="2026-08-03T09:00:00+00:00")]

    await task.request_other_time(None, "le 3 aout a 14h")

    assert client.checked_skill_tag == "technical"


@pytest.mark.asyncio
async def test_general_is_not_sent_as_a_filter(monkeypatch):
    """"general" means "no particular skill". As a FILTER it means the opposite:
    it would exclude every advisor who has not listed it."""
    client = _FakeClient("2026-08-03T13:00:00+00:00")
    monkeypatch.setattr("tasks.callback_schedule_task.get_callback_client", lambda: client)

    task = CallbackScheduleTask()
    task._activity = types.SimpleNamespace(session=_FakeSession(skill_tag="general"))
    task._slots = [dict(slot_start="2026-08-03T09:00:00+00:00")]

    await task.request_other_time(None, "le 3 aout a 14h")

    assert client.checked_skill_tag is None


def test_two_offers_are_actually_different_times():
    """Offering slots[0] and slots[1] offered two adjacent half-hours - the same
    answer twice, which is what made the negotiation sound scripted."""
    from tasks.callback_schedule_task import _spread

    same_day = [
        dict(slot_start="2026-08-03T13:00:00+00:00", local_day="2026-08-03", local_time="14:00"),
        dict(slot_start="2026-08-03T13:30:00+00:00", local_day="2026-08-03", local_time="14:30"),
        dict(slot_start="2026-08-03T16:00:00+00:00", local_day="2026-08-03", local_time="17:00"),
    ]
    head, alternate = _spread(same_day)
    assert head is same_day[0], "the soonest slot stays the first offer"
    assert alternate is same_day[2], "the second offer must be a different part of the day"

    across_days = [
        dict(slot_start="2026-08-03T13:00:00+00:00", local_day="2026-08-03", local_time="14:00"),
        dict(slot_start="2026-08-03T13:30:00+00:00", local_day="2026-08-03", local_time="14:30"),
        dict(slot_start="2026-08-04T08:00:00+00:00", local_day="2026-08-04", local_time="09:00"),
    ]
    head, alternate = _spread(across_days)
    assert alternate is across_days[2], "a different DAY is the better second offer"

    only_one = [dict(slot_start="2026-08-03T13:00:00+00:00", local_day="2026-08-03",
                     local_time="14:00")]
    head, alternate = _spread(only_one)
    assert alternate is None, "one slot must be offered as one slot, never duplicated"

    adjacent_only = [
        dict(slot_start="2026-08-03T13:00:00+00:00", local_day="2026-08-03", local_time="14:00"),
        dict(slot_start="2026-08-03T13:30:00+00:00", local_day="2026-08-03", local_time="14:30"),
    ]
    head, alternate = _spread(adjacent_only)
    assert alternate is adjacent_only[1], "when nothing else exists, adjacent is still a real slot"
