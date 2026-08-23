"""Offline tests for the returning-caller instruction block (pure; no LiveKit, no network).

The assertions that matter are about SILENCE: an empty brief for a first-time caller, for a
customer who switched memory off, and for a context-service that could not be reached. Those three
are different facts about the world and the same correct behaviour at the greeting.
"""
from __future__ import annotations

from agents.memory_brief import format_memory_brief


def _memory(**over) -> dict:
    base = {
        "enabled": True,
        "available": True,
        "previous_calls": 2,
        "last_disposition": "escalated",
        "open_items": [],
        "recent_actions": [],
    }
    base.update(over)
    return base


def test_nothing_to_say_produces_nothing() -> None:
    assert format_memory_brief(None) == ""
    assert format_memory_brief({}) == ""


def test_first_time_caller_produces_nothing() -> None:
    assert format_memory_brief(_memory(available=False)) == ""


def test_memory_switched_off_produces_nothing() -> None:
    # A customer's choice, not a gap: the block must be absent, not apologetic.
    assert format_memory_brief(_memory(enabled=False, reason="disabled_by_customer")) == ""


def test_available_but_empty_produces_nothing() -> None:
    # available=True with no calls, items or actions is a shape the service can return; an empty
    # header with no bullets would spend tokens saying nothing.
    assert format_memory_brief(_memory(previous_calls=0, last_disposition=None)) == ""


def test_previous_calls_and_disposition_are_stated() -> None:
    brief = format_memory_brief(_memory())
    assert "contacted us 2 time(s)" in brief
    assert "escalated to a human" in brief


def test_unknown_disposition_is_omitted_rather_than_guessed() -> None:
    brief = format_memory_brief(_memory(last_disposition="something_new"))
    assert "contacted us 2 time(s) before." in brief
    assert "on the last call" not in brief  # no invented phrasing for a value we do not know


def test_open_items_carry_their_reference() -> None:
    brief = format_memory_brief(_memory(open_items=[
        {"kind": "ticket", "reference": "PS-3001", "summary": "Box fibre hors service",
         "status": "open"},
    ]))
    assert "open technical request" in brief
    assert "PS-3001" in brief


def test_each_item_kind_gets_a_human_label() -> None:
    brief = format_memory_brief(_memory(open_items=[
        {"kind": "dispute", "reference": "REC-1", "summary": "double billing", "status": "open"},
        {"kind": "payment_plan", "reference": "p1", "summary": "3 installments", "status": "active"},
        {"kind": "callback", "reference": "c1", "summary": "booked 22/08", "status": "pending"},
    ]))
    assert "open billing claim" in brief
    assert "active payment plan" in brief
    assert "scheduled callback" in brief


def test_an_unknown_item_kind_still_renders() -> None:
    brief = format_memory_brief(_memory(open_items=[
        {"kind": "something_new", "reference": "X-1", "summary": "s", "status": "open"},
    ]))
    assert "an open item" in brief


def test_recent_actions_are_readable_not_screaming() -> None:
    brief = format_memory_brief(_memory(recent_actions=["EXECUTE_PAYMENT", "OPEN_DISPUTE"]))
    assert "execute payment, open dispute" in brief


def test_the_block_forbids_greeting_with_it() -> None:
    # The single most important line in the block: an assistant that opens with "I see you called
    # twice about your invoice" is unsettling, and pre-empts a caller ringing about something else.
    brief = format_memory_brief(_memory())
    assert "Do NOT mention any of this in your greeting" in brief


def test_the_block_marks_every_item_as_possibly_stale() -> None:
    brief = format_memory_brief(_memory(open_items=[
        {"kind": "ticket", "reference": "PS-1", "summary": "x", "status": "open"},
    ]))
    assert "possibly stale" in brief


def test_the_block_is_appendable_to_instructions() -> None:
    # It is concatenated onto core_instructions, so it must start with its own separation and
    # never rely on the caller adding any.
    assert format_memory_brief(_memory()).startswith("\n\n")
